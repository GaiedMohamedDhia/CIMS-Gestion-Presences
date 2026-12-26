"""Donnees fictives du mode demonstration. Aucune personne reelle ; jamais cree en production."""
import random
from datetime import date, datetime, time, timedelta

from ..extensions import db
from ..models import (Absence, Attendance, Authorization, Department, LeaveRequest, LeaveType, Notification,
                      WorkSchedule)
from ..utils.temps import aujourdhui, jours_entre, maintenant
from .comptes import creer_utilisateur
from .horaires import Calendrier
from .journal import journaliser
from .presences import recalculer
from .reglages import definir

MOT_DE_PASSE = "admin123"
JOURS_HISTORIQUE = 150
EQUIPE = [
    ("Fatima", "Zahra", "fatima@cims.tn", "Femme", "SI", "Ingénieure logiciel", True, .10),
    ("Mohamed", "Ali", "ali@cims.tn", "Homme", "INF", "Administrateur réseau", True, .18),
    ("Leila", "Khouni", "leila@cims.tn", "Femme", "SUP", "Technicienne support", True, .07),
    ("Sami", "Exemple", "sami.exemple@cims.tn", "Homme", "SI", "Développeur", False, .14),
    ("Nour", "Exemple", "nour.exemple@cims.tn", "Femme", "SEC", "Analyste sécurité", False, .05),
    ("Karim", "Exemple", "karim.exemple@cims.tn", "Homme", "INF", "Technicien systèmes", False, .25),
    ("Amel", "Exemple", "amel.exemple@cims.tn", "Femme", "RH", "Gestionnaire RH", False, .06),
    ("Youssef", "Exemple", "youssef.exemple@cims.tn", "Homme", "SUP", "Technicien support", False, .16),
    ("Ines", "Exemple", "ines.exemple@cims.tn", "Femme", "SI", "Cheffe de projet", False, .08),
    ("Hatem", "Exemple", "hatem.exemple@cims.tn", "Homme", "SEC", "Ingénieur sécurité", False, .12),
    ("Rania", "Exemple", "rania.exemple@cims.tn", "Femme", "RH", "Assistante administrative", False, .09),
]
DEPARTEMENTS = [("SI", "Systèmes d'information", "Conception et maintenance des applications de santé"),
                ("INF", "Infrastructure et réseaux", "Serveurs, réseaux et postes de travail"),
                ("SEC", "Sécurité informatique", "Protection des données et des accès"),
                ("SUP", "Support technique", "Assistance aux établissements"),
                ("RH", "Ressources humaines", "Gestion administrative du personnel")]


def creer_demonstration():
    alea = random.Random(2026)      # meme jeu de donnees a chaque installation
    ici = aujourdhui()
    departements = {}
    for code, nom, description in DEPARTEMENTS:
        departements[code] = Department(code=code, nom=nom, description=description)
        db.session.add(departements[code])
    db.session.add(WorkSchedule(nom="Horaire support (matin)", heure_debut=time(8, 0), heure_fin=time(16, 0),
                                pause_debut=time(12, 30), pause_minutes=45, tolerance_minutes=0))
    db.session.add(WorkSchedule(nom="Ramadan 2027 (dates à confirmer)", heure_debut=time(9, 0), heure_fin=time(15, 0),
                                tolerance_minutes=0, special=True, ramadan=True, date_debut=date(2027, 2, 8), date_fin=date(2027, 3, 9)))
    db.session.flush()
    departements["SUP"].schedule = WorkSchedule.query.filter_by(nom="Horaire support (matin)").one()

    admin = creer_utilisateur({"prenom": "Ahmed", "nom": "Ben Salem", "email": "admin@cims.tn", "genre": "Homme",
                               "telephone": "+216 71 000 000", "poste": "Responsable administratif",
                               "department_id": str(departements["RH"].id), "date_embauche": "2019-09-02"},
                              role="admin", mot_de_passe=MOT_DE_PASSE, demo=True)
    equipe = []
    for n, (prenom, nom, email, genre, code, poste, ouvert, retard) in enumerate(EQUIPE):
        u = creer_utilisateur({"prenom": prenom, "nom": nom, "email": email, "genre": genre, "poste": poste,
                               "telephone": f"+216 71 000 {n + 1:03d}", "department_id": str(departements[code].id),
                               "date_embauche": f"{2020 + n % 5}-0{1 + n % 9}-15"},
                              mot_de_passe=MOT_DE_PASSE if ouvert else None, demo=True)
        u.created_at = maintenant() - timedelta(days=JOURS_HISTORIQUE + 20)
        equipe.append((u, retard))
    db.session.flush()

    types = {t.nom: t for t in LeaveType.query}
    calendrier = Calendrier()

    def conge(u, nom, dans, longueur, statut, motif=""):
        debut = ici + timedelta(days=dans)
        while not calendrier.ouvrable(u, debut):
            debut += timedelta(days=1)
        fin = debut + timedelta(days=longueur - 1)
        db.session.add(LeaveRequest(
            user_id=u.id, type_id=types[nom].id, date_debut=debut, date_fin=fin, motif=motif, statut=statut,
            jours=len(calendrier.jours_ouvrables(u, debut, fin)), created_at=datetime.combine(debut, time(10)) - timedelta(days=12)
            if dans < 0 else maintenant() - timedelta(days=1),
            decide_par_id=admin.id if statut in ("acceptee", "refusee") else None,
            decide_le=datetime.combine(debut, time(11)) - timedelta(days=10) if statut in ("acceptee", "refusee") and dans < 0
            else maintenant() if statut in ("acceptee", "refusee") else None,
            commentaire_admin="Effectif insuffisant sur cette période." if statut == "refusee" else ""))
        return {j for j in jours_entre(debut, fin)} if statut == "acceptee" else set()

    absents = {u.id: set() for u, _ in equipe}
    membres = [u for u, _ in equipe]
    absents[membres[0].id] |= conge(membres[0], "Congé annuel", -48, 5, "acceptee", "Vacances en famille")
    conge(membres[0], "Congé annuel", 20, 4, "en_attente", "Déplacement familial")
    absents[membres[1].id] |= conge(membres[1], "Congé exceptionnel", -30, 2, "acceptee", "Événement familial")
    conge(membres[1], "Congé annuel", 32, 8, "en_attente", "Congé d'hiver")
    absents[membres[2].id] |= conge(membres[2], "Congé annuel", -90, 10, "acceptee", "Congé annuel")
    conge(membres[2], "Congé annuel", -20, 3, "refusee", "Voyage")
    absents[membres[4].id] |= conge(membres[4], "Congé annuel", -1, 6, "acceptee", "Repos")
    absents[membres[7].id] |= conge(membres[7], "Congé annuel", -70, 7, "acceptee")
    absents[membres[8].id] |= conge(membres[8], "Congé annuel", 9, 5, "acceptee")

    def autorisation(u, dans, debut, fin, motif, statut):
        jour = ici + timedelta(days=dans)
        while not calendrier.ouvrable(u, jour):
            jour += timedelta(days=1 if dans >= 0 else -1)
        if jour in absents[u.id]:
            return
        db.session.add(Authorization(
            user_id=u.id, date=jour, heure_debut=debut, heure_fin=fin, motif=motif, statut=statut,
            created_at=min(maintenant(), datetime.combine(jour, time(9)) - timedelta(days=2)),
            decide_par_id=admin.id if statut in ("acceptee", "refusee") else None,
            decide_le=min(maintenant(), datetime.combine(jour, time(15)) - timedelta(days=2))
            if statut in ("acceptee", "refusee") else None,
            commentaire_admin="Merci de reporter cette sortie." if statut == "refusee" else ""))

    autorisation(membres[0], -14, time(15, 0), time(17, 0), "Rendez-vous administratif", "acceptee")
    autorisation(membres[0], 3, time(10, 0), time(11, 30), "Démarche à la municipalité", "en_attente")
    autorisation(membres[1], -9, time(8, 30), time(10, 0), "Visite technique du véhicule", "acceptee")
    autorisation(membres[2], 4, time(14, 0), time(16, 0), "Réunion des parents d'élèves", "en_attente")
    autorisation(membres[2], -25, time(11, 0), time(12, 30), "Rendez-vous bancaire", "refusee")
    autorisation(membres[5], 6, time(9, 0), time(10, 30), "Démarche administrative", "en_attente")
    db.session.flush()

    instant = maintenant()
    for jour in jours_entre(ici - timedelta(days=JOURS_HISTORIQUE), ici):
        for u, frequence_retard in equipe:
            if not calendrier.ouvrable(u, jour) or jour in absents[u.id]:
                continue
            horaire = calendrier.horaire(u, jour)
            tirage = alea.random()
            if tirage < .035:
                if jour < ici:
                    justifiee = alea.random() < .6
                    db.session.add(Absence(user_id=u.id, date=jour, source="auto", motif="Aucun pointage constaté",
                                           statut="justifiee" if justifiee else "non_justifiee",
                                           explication="Empêchement signalé" if justifiee else "",
                                           decide_par_id=admin.id if justifiee else None, rappel_le=instant,
                                           decide_le=datetime.combine(jour, time(16)) if justifiee else None,
                                           created_at=datetime.combine(jour, time(10, 35))))
                continue
            en_retard = alea.random() < frequence_retard
            decalage = alea.randint(4, 65) if en_retard else alea.randint(-24, 0)
            arrivee = datetime.combine(jour, horaire.heure_debut) + timedelta(minutes=decalage)
            depart = datetime.combine(jour, horaire.heure_fin) + timedelta(
                minutes=alea.choice([-35, 0, 2, 3, 5, 8, 10, 15, 30, 55]))
            # Fatima n'est pas pointee aujourd'hui : son compte sert a montrer le pointage.
            if jour == ici and (arrivee > instant or u.email == "fatima@cims.tn"):
                continue
            presence = Attendance(user_id=u.id, date=jour, check_in=arrivee, check_out=depart if depart <= instant else None,
                                  teletravail=alea.random() < .07, pause_minutes=0, created_at=arrivee)
            presence.user = u
            db.session.add(presence)
            recalculer(presence, calendrier)
    a_justifier = Absence.query.filter_by(user_id=membres[2].id, statut="non_justifiee").order_by(Absence.date.desc()).first()
    if a_justifier:
        a_justifier.statut, a_justifier.explication = "en_attente", "Panne de transport ce matin-là, justificatif à remettre au bureau."
    db.session.add(Notification(user_id=admin.id, categorie="administratif", titre="Mode démonstration",
                                message="Les données affichées sont fictives.", lien="/admin/dashboard"))
    for u in membres[:3]:
        db.session.add(Notification(user_id=u.id, categorie="administratif", titre="Bienvenue dans votre espace",
                                    message="Pointez votre arrivée depuis le tableau de bord.", lien="/employee/dashboard"))
    definir("derniere_detection", (ici - timedelta(days=1)).isoformat())
    journaliser("compte_creation", f"Mode démonstration : {len(equipe) + 1} comptes fictifs créés")
    db.session.commit()
