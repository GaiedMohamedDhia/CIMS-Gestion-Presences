"""Creation de la base au premier lancement et taches de fond."""
import logging
from logging.handlers import RotatingFileHandler
import threading
import time as horloge
from datetime import date, time, timedelta

from flask import current_app
from flask_migrate import upgrade

from ..extensions import db
from ..models import Department, EmailLog, Holiday, LeaveType, User, WorkSchedule
from ..utils.temps import aujourdhui, bornes
from .absences import cloturer_delais, detecter_absences, rappeler_justifications
from .journal import journaliser
from .notifications import notifier_admins
from .rapports import construire
from .pauses import abandonner
from .reglages import definir, reglage
from .terminaux import synchroniser_tous
from .verification import reprendre
from .signatures import precharger

FERIES = [((1, 1), "Nouvel An"), ((3, 20), "Fête de l'Indépendance"), ((4, 9), "Journée des Martyrs"),
          ((5, 1), "Fête du Travail"), ((7, 25), "Fête de la République"), ((8, 13), "Fête de la Femme"),
          ((10, 15), "Fête de l'Évacuation"), ((12, 17), "Fête de la Révolution")]
TYPES_CONGE = [("Congé annuel", True, False), ("Congé maladie", False, True),
               ("Congé exceptionnel", False, False), ("Congé sans solde", False, False)]


DEPARTEMENTS = [("ADM", "Administration"), ("RH", "Ressources humaines"), ("INFO", "Informatique"), ("INF", "Infrastructure et réseaux"),
                ("SEC", "Sécurité informatique"), ("DEV", "Développement logiciel"), ("SI", "Systèmes d'information"), ("SUP", "Support technique"),
                ("FIN", "Finance et comptabilité"), ("DG", "Direction générale")]


def passer_en_v3():
    """Une seule fois par base : regles d'horaire et departements demandes pour la V3. Aucune donnee n'est effacee.

    Un horaire deja personnalise n'est pas touche ; les journees deja calculees ne changent pas.
    """
    if reglage("version_donnees") >= 3:
        return
    faits = []
    for h in WorkSchedule.query.filter_by(archive=False):
        if h.nom in ("Horaire administratif", "Horaire support (matin)") and h.tolerance_minutes == 10:
            h.tolerance_minutes = 0
            faits.append(f"{h.nom} : tolérance 10 → 0 min")
        if h.special and h.nom.startswith("Ramadan") and not WorkSchedule.query.filter_by(ramadan=True).first():
            h.ramadan = True
            if h.heure_debut == time(8, 0) and h.tolerance_minutes == 15:
                h.heure_debut, h.tolerance_minutes = time(9, 0), 0
                faits.append(f"{h.nom} : arrivée à 09:00, sans tolérance")
    if current_app.config["MODE_DEMO"] and Department.query.count():
        ancien = Department.query.filter_by(code="SUP", nom="Support aux utilisateurs").first()
        if ancien:
            ancien.nom = "Support technique"
            faits.append("Département « Support aux utilisateurs » renommé « Support technique »")
        noms, codes = {d.nom.lower() for d in Department.query}, {d.code for d in Department.query}
        ajoutes = [(c, n) for c, n in DEPARTEMENTS if n.lower() not in noms and c not in codes]
        db.session.add_all(Department(code=c, nom=n) for c, n in ajoutes)
        if ajoutes:
            faits.append(f"{len(ajoutes)} départements ajoutés")
    definir("double_pointage_depuis", aujourdhui().isoformat())
    definir("version_donnees", 3)
    if faits:
        journaliser("organisation", "Passage à la V3. " + ". ".join(faits))
    db.session.commit()


def journal_fichier(app):
    """Garde les erreurs dans instance/journal/cims.log : une erreur 500 reste explicable apres coup."""
    dossier = app.config["DOSSIER_INSTANCE"] / "journal"
    dossier.mkdir(parents=True, exist_ok=True)
    sortie = RotatingFileHandler(dossier / "cims.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8", delay=True)
    sortie.setLevel(logging.WARNING)
    sortie.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    app.logger.addHandler(sortie)


def precharger_gabarits(app):
    """Lit toutes les pages au demarrage : une mise a jour des fichiers n'atteint pas un serveur deja lance.

    Sans cela, un ancien programme en memoire affichait les nouvelles pages et repondait par une erreur 500.
    """
    if not app.jinja_env.auto_reload:
        for nom in app.jinja_env.list_templates(extensions=["html", "svg"]):
            app.jinja_env.get_template(nom)


def initialiser_base():
    """Applique les migrations et ajoute les donnees de reference absentes. Ne supprime jamais rien."""
    upgrade()
    logging.disable(logging.NOTSET)
    if WorkSchedule.query.count() == 0:
        db.session.add(WorkSchedule(nom="Horaire administratif", heure_debut=time(8, 30), heure_fin=time(17, 0),
                                    pause_debut=time(13, 0), pause_minutes=60, tolerance_minutes=0, par_defaut=True))
    if LeaveType.query.count() == 0:
        db.session.add_all(LeaveType(nom=n, deductible=d, justificatif_requis=j) for n, d, j in TYPES_CONGE)
    if Holiday.query.count() == 0:
        db.session.add_all(Holiday(date=date(2025, m, j), nom=nom, annuel=True) for (m, j), nom in FERIES)
    # Un envoi interrompu par l'arret du serveur ne reste pas « en attente » pour toujours.
    EmailLog.query.filter_by(statut="en_attente").update({"statut": "echec", "erreur": "Envoi interrompu par l'arrêt du serveur."})
    db.session.commit()
    if User.query.count() == 0:
        if current_app.config["MODE_DEMO"]:
            from .demo import creer_demonstration
            creer_demonstration()
        elif not current_app.config["TESTING"]:
            print("Aucun compte : creez le premier administrateur avec  python app.py creer-admin")
    passer_en_v3()


def rapport_periodique():
    """Email de synthese aux administrateurs, une fois par semaine ou par mois ecoules."""
    rythme = reglage("rapport_periodique")
    if rythme not in ("semaine", "mois"):
        return False
    debut, _ = bornes(rythme)
    debut, fin = bornes(rythme, debut - timedelta(days=1))
    cle = f"{rythme}:{debut}"
    if reglage("dernier_rapport") == cle:
        return False
    rapport = construire("hebdomadaire" if rythme == "semaine" else "mensuel", debut, fin)
    notifier_admins("administratif", f"{rapport['titre']} – {rapport['periode']}", "La synthèse de la période est disponible.",
                    f"/admin/reports?type={rapport['genre']}&debut={debut}&fin={fin}", modele="rapport", rapport=rapport)
    definir("dernier_rapport", cle)
    db.session.commit()
    return True


def taches():
    synchroniser_tous()
    hier = aujourdhui() - timedelta(days=1)
    reprendre([hier, aujourdhui()])
    abandonner(None)
    db.session.commit()
    detecter_absences()
    cloturer_delais()
    rappeler_justifications()
    rapport_periodique()


def demarrer_planificateur(app, intervalle=300):
    def boucle():
        try:
            with app.app_context():
                precharger()
        except Exception:  # noqa: BLE001 - sans sceau, l'application reste utilisable
            app.logger.exception("Sceau numerique non precharge")
        while True:
            try:
                with app.app_context():
                    taches()
            except Exception:  # noqa: BLE001 - une tache en echec ne doit pas arreter les suivantes
                app.logger.exception("Tache planifiee en echec")
            horloge.sleep(intervalle)
    threading.Thread(target=boucle, daemon=True, name="planificateur").start()


__all__ = ["initialiser_base", "demarrer_planificateur", "taches", "rapport_periodique"]
