"""Verification des presences, pauses et terminaux biometriques."""
from datetime import datetime

from flask import abort, render_template, request, url_for
from flask_login import current_user
from sqlalchemy.orm import joinedload

from . import bp
from .employes import departements_actifs
from ..extensions import db, limiter
from ..models import (Absence, Attendance, AttendanceCheck, AttendanceCorrection, AttendanceEvent, BiometricCredential,
                      BiometricDevice, Break, EmployeeProfile, User)
from ..models.controle import GENRES_TERMINAL, STATUTS_CONTROLE, STATUTS_PAUSE, TYPES_PAUSE
from ..services import pauses as service_pauses
from ..services import terminaux as t
from ..services.absences import confirmer as confirmer_absence
from ..services.absences import demander_justification
from ..services.documents import derniers
from ..services.horaires import Calendrier
from ..services.journal import journaliser
from ..services.presences import employes_actifs, etat_journee
from ..services.reglages import reglage
from ..services.verification import confirmer, evenements, refuser
from ..utils import validation as v
from ..utils.acces import admin_requis
from ..utils.requetes import action, lister
from ..utils.temps import aujourdhui, lire_date

A_TRAITER = ("en_attente", "biometrique_seul", "anomalie")


def _ligne(personne, jour, presence, absence, controle, statut, libelle):
    if controle is not None:
        statut, libelle = controle.statut, controle.libelle
    elif absence is not None and absence.confirmee_le:
        statut, libelle = "absence_confirmee", STATUTS_CONTROLE["absence_confirmee"]
    return {"user": personne, "jour": jour, "presence": presence, "absence": absence, "controle": controle, "statut": statut, "libelle": libelle}


@bp.get("/verification")
@admin_requis
def verification():
    """Une journee complete, ou toutes les situations qui attendent une decision."""
    tout = request.args.get("vue") == "a_traiter"
    jour = min(lire_date(request.args.get("date"), aujourdhui()), aujourdhui())
    departement, q = request.args.get("departement", type=int), request.args.get("search", "").strip().lower()[:60]
    if tout:
        requete = AttendanceCheck.query.join(User, AttendanceCheck.user_id == User.id).join(EmployeeProfile).options(joinedload(AttendanceCheck.user)) \
            .filter(User.role == "employee", db.or_(AttendanceCheck.statut.in_(A_TRAITER), AttendanceCheck.a_revoir))
        if departement:
            requete = requete.filter(EmployeeProfile.department_id == departement)
        controles = requete.order_by(AttendanceCheck.date.desc(), User.nom).limit(200).all()
        lignes = [_ligne(c.user, c.date, Attendance.query.filter_by(user_id=c.user_id, date=c.date).first(),
                         Absence.query.filter_by(user_id=c.user_id, date=c.date).first(), c, c.statut, c.libelle) for c in controles]
    else:
        controles = {c.user_id: c for c in AttendanceCheck.query.filter_by(date=jour)}
        lignes = [_ligne(e["user"], jour, e["presence"], e["absence"], controles.get(e["user"].id), e["statut"], e["libelle"])
                  for e in etat_journee(jour, employes_actifs(departement))]
    compte = {}
    for ligne in lignes:
        compte[ligne["statut"]] = compte.get(ligne["statut"], 0) + 1
    statut = request.args.get("statut")
    libelles = {ligne["statut"]: ligne["libelle"] for ligne in lignes}
    lignes = [x for x in lignes if (not statut or x["statut"] == statut)
              and (not q or q in f"{x['user'].nom_complet} {x['user'].profile.matricule}".lower())]
    return render_template(
        "admin/verification.html", lignes=lignes, compte=compte, libelles=libelles, jour=jour, tout=tout, departements=departements_actifs(),
        documents=derniers("absence", [x["absence"].id for x in lignes if x["absence"]]), terminaux=t.suivis(), actif=reglage("double_pointage"),
        nb_a_traiter=AttendanceCheck.query.filter(db.or_(AttendanceCheck.statut.in_(A_TRAITER), AttendanceCheck.a_revoir)).count())


def _journee(numero, date):
    jour, personne = lire_date(date), User.query.filter_by(id=numero, role="employee").first_or_404()
    if jour is None or jour > aujourdhui():
        abort(404)
    return personne, jour


@bp.get("/verification/<int:numero>/<date>")
@admin_requis
def verification_detail(numero, date):
    personne, jour = _journee(numero, date)
    absence = Absence.query.filter_by(user_id=numero, date=jour).first()
    etat = etat_journee(jour, [personne])[0]
    controle = AttendanceCheck.query.filter_by(user_id=numero, date=jour).first()
    return render_template(
        "admin/verification_detail.html", x=_ligne(personne, jour, etat["presence"], absence, controle, etat["statut"], etat["libelle"]),
        evenements=evenements(numero, jour), horaire=Calendrier().horaire(personne, jour),
        corrections=AttendanceCorrection.query.filter_by(user_id=numero, date=jour).order_by(AttendanceCorrection.id).all(),
        pauses=Break.query.filter_by(user_id=numero, date=jour).order_by(Break.debut).all(),
        document=derniers("absence", [absence.id]).get(absence.id) if absence else None)


@bp.post("/verification/<int:numero>/<date>/<geste>")
@admin_requis
@action("admin.verification")
def verification_decider(numero, date, geste):
    personne, jour = _journee(numero, date)
    moi = current_user._get_current_object()
    if geste == "confirmer":
        confirmer(personne, jour, moi, request.form)
        return f"Présence de {personne.nom_complet} confirmée."
    if geste in ("refuser", "absence"):
        refuser(personne, jour, moi, request.form, geste == "absence")
        return f"Absence de {personne.nom_complet} confirmée. Son rapport est créé." if geste == "absence" else \
            f"Déclaration de {personne.nom_complet} refusée. Une justification lui est demandée."
    raise v.Invalide("Décision inconnue.")


@bp.post("/absences/<int:numero>/confirmer")
@admin_requis
@action("admin.absences")
def absence_confirmer(numero):
    absence = db.get_or_404(Absence, numero)
    document = confirmer_absence(absence, current_user._get_current_object(), v.texte(request.form.get("motif"), "Motif", 255, requis=False))
    return f"Absence confirmée. Rapport {document.reference} créé."


@bp.post("/absences/<int:numero>/relancer")
@admin_requis
@action("admin.absences")
def absence_relancer(numero):
    absence = db.get_or_404(Absence, numero)
    demander_justification(absence, current_user)
    return f"Justification demandée à {absence.user.nom_complet}, avant le {absence.limite_justification:%d/%m/%Y}."


@bp.get("/breaks")
@admin_requis
def pauses():
    requete = Break.query.join(User, Break.user_id == User.id).join(EmployeeProfile) \
        .options(joinedload(Break.user).joinedload(User.profile).joinedload(EmployeeProfile.department)).filter(User.role == "employee")
    debut, fin = lire_date(request.args.get("debut")), lire_date(request.args.get("fin"))
    if debut:
        requete = requete.filter(Break.date >= debut)
    if fin:
        requete = requete.filter(Break.date <= fin)
    if request.args.get("departement", type=int):
        requete = requete.filter(EmployeeProfile.department_id == request.args.get("departement", type=int))
    if request.args.get("genre") in TYPES_PAUSE:
        requete = requete.filter(Break.genre == request.args["genre"])
    if request.args.get("statut") in STATUTS_PAUSE:
        requete = requete.filter(Break.statut == request.args["statut"])
    q = request.args.get("search", "").strip()[:60]
    if q:
        requete = requete.filter((User.prenom + " " + User.nom).ilike(f"%{q}%"))
    ici = aujourdhui()
    return render_template("admin/pauses.html", page=lister(requete, {"date": Break.debut, "duree": Break.minutes, "nom": (User.nom, User.prenom)}, "date", "desc"),
                           ouvertes=service_pauses.ouvertes(), nombre=service_pauses.nombre_par_personne(ici), departements=departements_actifs(),
                           genres=TYPES_PAUSE, statuts=STATUTS_PAUSE, total=Break.query.filter_by(date=ici).count())


# --- Terminaux ------------------------------------------------------------------------------------------------------

@bp.get("/terminals")
@admin_requis
def terminaux():
    genres = {k: x for k, x in GENRES_TERMINAL.items() if k != "simulateur" or t.simulateur_permis()}
    return render_template("admin/terminaux.html", liste=BiometricDevice.query.order_by(BiometricDevice.actif.desc(), BiometricDevice.nom).all(),
                           genres=genres, actif=reglage("double_pointage"), passages=dict(
                               db.session.query(AttendanceEvent.device_id, db.func.count(AttendanceEvent.id)).group_by(AttendanceEvent.device_id).all()))


@bp.post("/terminals/save")
@admin_requis
@action("admin.terminaux")
def terminal_enregistrer():
    numero = request.form.get("id", type=int)
    d = db.get_or_404(BiometricDevice, numero) if numero else BiometricDevice()
    nom = v.texte(request.form.get("nom"), "Nom", 80, minimum=2)
    if BiometricDevice.query.filter(db.func.lower(BiometricDevice.nom) == nom.lower(), BiometricDevice.id != (d.id or 0)).first():
        raise v.Invalide("Un terminal porte déjà ce nom.")
    if not numero:
        d.genre = v.choix(request.form.get("genre"), GENRES_TERMINAL, "Type d'appareil")
        if d.genre == "simulateur" and not t.simulateur_permis():
            raise v.Invalide("Le simulateur est désactivé en production.")
    d.nom, d.emplacement = nom, v.texte(request.form.get("emplacement"), "Emplacement", 120, requis=False)
    if d.genre == "zkteco":
        d.adresse_ip = t.adresse_locale(request.form.get("adresse_ip"))
        d.port = v.nombre(request.form.get("port") or 4370, "Port", 1, 65535)
        if request.form.get("cle_communication"):
            d.cle_communication = v.nombre(request.form["cle_communication"], "Clé de communication", 0, 999999)
    d.synchro_auto = request.form.get("synchro_auto") == "1"
    db.session.add(d)
    journaliser("biometrie", f"Terminal {'modifié' if numero else 'ajouté'} : {nom}")
    db.session.flush()
    return f"Terminal « {nom} » enregistré.", url_for("admin.terminal_detail", numero=d.id)


@bp.get("/terminals/<int:numero>")
@admin_requis
def terminal_detail(numero):
    d = db.get_or_404(BiometricDevice, numero)
    requete = AttendanceEvent.query.options(joinedload(AttendanceEvent.user)).filter_by(device_id=d.id)
    return render_template("admin/terminal.html", d=d, page=lister(requete, {"date": AttendanceEvent.instant}, "date", "desc", 15),
                           associables=t.personnes_associables(d), orphelins=t.orphelins(d), panne=t.en_panne_simulee(d) if d.genre == "simulateur" else False,
                           simulateur=d.genre == "simulateur" and t.simulateur_permis())


@bp.post("/terminals/<int:numero>/<geste>")
@admin_requis
@limiter.limit("60 per minute")
@action("admin.terminaux")
def terminal_action(numero, geste):
    d = db.get_or_404(BiometricDevice, numero)
    if geste == "tester":
        ok = t.tester(d)
    elif geste == "synchroniser":
        bilan = t.synchroniser(d)
        ok = bilan is not None
        if ok:
            return f"{bilan['nouveaux']} nouveau(x) pointage(s), {bilan['doublons']} déjà connu(s), {bilan['inconnus']} sans employé associé."
    elif geste == "activer":
        d.actif = not d.actif
        journaliser("biometrie", f"Terminal {'activé' if d.actif else 'désactivé'} : {d.nom}")
        return f"Terminal {'activé' if d.actif else 'désactivé'}."
    elif geste == "panne":
        return "Panne simulée activée." if t.basculer_panne(d) else "Panne simulée terminée."
    else:
        raise v.Invalide("Action inconnue.")
    if not ok:
        db.session.commit()         # l'echec reste visible sur la fiche du terminal
        raise v.Invalide(d.derniere_erreur)
    return "Le terminal répond." if d.genre != "simulateur" else "Le simulateur répond (aucun appareil réel)."


@bp.post("/terminals/<int:numero>/associate")
@admin_requis
@action("admin.terminaux")
def terminal_associer(numero):
    d = db.get_or_404(BiometricDevice, numero)
    if request.form.get("consentement") != "1":
        raise v.Invalide("Confirmez que l'employé a été informé et a donné son accord.")
    personne = db.session.get(User, request.form.get("employee_id", type=int) or 0)
    recus = t.associer(d, personne, request.form.get("identifiant"))
    journaliser("biometrie", f"Identifiant associé à {personne.nom_complet} ({personne.profile.matricule}) sur {d.nom}")
    return f"Identifiant associé à {personne.nom_complet}." + (f" {recus} pointage(s) déjà reçu(s) rattaché(s)." if recus else "")


@bp.post("/terminals/credentials/<int:numero>/delete")
@admin_requis
@action("admin.terminaux")
def terminal_dissocier(numero):
    c = db.get_or_404(BiometricCredential, numero)
    journaliser("biometrie", f"Identifiant retiré : {c.user.nom_complet} sur {c.device.nom}")
    db.session.delete(c)
    return "Association supprimée. Les pointages déjà reçus sont conservés."


@bp.post("/terminals/<int:numero>/import")
@admin_requis
@action("admin.terminaux")
def terminal_importer(numero):
    d = db.get_or_404(BiometricDevice, numero)
    if d.genre == "simulateur":
        raise v.Invalide("Un simulateur ne reçoit pas de vrai fichier : ajoutez un terminal.")
    pointages, ignorees = t.analyser(request.files.get("fichier"))
    bilan = t.enregistrer(d, pointages, "fichier")
    journaliser("biometrie", f"Import : {d.nom}, {bilan['nouveaux']} nouveau(x) pointage(s)")
    return (f"{bilan['nouveaux']} pointage(s) importé(s), {bilan['doublons']} déjà connu(s), {bilan['inconnus']} sans employé associé, "
            f"{bilan['rejetes'] + ignorees} ligne(s) écartée(s).")


@bp.post("/terminals/<int:numero>/simulate")
@admin_requis
@action("admin.terminaux")
def terminal_simuler(numero):
    d = db.get_or_404(BiometricDevice, numero)
    jour = v.date_requise(request.form.get("date"))
    instant = datetime.combine(jour, v.heure_requise(request.form.get("heure")))
    t.simuler(d, request.form.get("identifiant") or "", instant, v.choix(request.form.get("sens"), ("arrivee", "depart", "inconnu"), "Sens"))
    journaliser("biometrie", f"Passage simulé préparé sur {d.nom}")
    return "Passage simulé préparé. Lancez la synchronisation pour le recevoir."

