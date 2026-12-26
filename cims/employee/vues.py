"""Espace employe : chaque requete est limitee au compte connecte."""
from flask import render_template, request, url_for
from flask_login import current_user

from . import bp
from ..extensions import db
from ..models import Absence, Attendance, AttendanceCheck, Authorization, Break, LeaveRequest, LeaveType, Notification, SignedDocument
from ..models.controle import TYPES_PAUSE
from ..models.temps import STATUTS_ABSENCE, STATUTS_DEMANDE, STATUTS_PRESENCE
from ..services import pauses
from ..services.demandes import annuler, demander_autorisation, demander_conge, solde
from ..services.documents import derniers
from ..services.horaires import Calendrier
from ..services.journal import journaliser
from ..services.notifications import notifier_admins
from ..services.presences import etat_journee, pointer_arrivee, pointer_depart
from ..services.statistiques import resume
from ..utils import validation as v
from ..utils.acces import employe_requis
from ..utils.fichiers import enregistrer_piece, supprimer
from ..utils.requetes import action, lister
from ..utils.temps import aujourdhui, bornes, duree, lire_date, maintenant


@bp.get("/dashboard")
@employe_requis
def dashboard():
    jour, moi = aujourdhui(), current_user._get_current_object()
    calendrier = Calendrier()
    debut, fin = bornes("annee")
    return render_template(
        "employee/dashboard.html", etat=etat_journee(jour, [moi], calendrier)[0], horaire=calendrier.horaire(moi, jour),
        ferie=calendrier.ferie(jour), ouvrable=calendrier.ouvrable(moi, jour), stats=resume(debut, fin, user_id=moi.id),
        solde=solde(moi), pause=pauses.en_cours(moi.id), genres=TYPES_PAUSE, remunerees=pauses.remunerees(),
        pauses_jour=Break.query.filter_by(user_id=moi.id, date=jour).order_by(Break.debut.desc()).all(), duree_pauses=pauses.duree_du_jour(moi.id, jour),
        controle=AttendanceCheck.query.filter_by(user_id=moi.id, date=jour).first(), ramadan=calendrier.en_ramadan(jour),
        a_justifier=Absence.query.filter_by(user_id=moi.id, statut="a_justifier").order_by(Absence.date).all(),
        documents=SignedDocument.query.filter_by(user_id=moi.id, remplace=False).order_by(SignedDocument.id.desc()).limit(4).all(),
        notifs=Notification.query.filter_by(user_id=moi.id).order_by(Notification.id.desc()).limit(4).all(),
        presences=Attendance.query.filter_by(user_id=moi.id).order_by(Attendance.date.desc()).limit(5).all(),
        absences=Absence.query.filter_by(user_id=moi.id).order_by(Absence.date.desc()).limit(4).all(),
        autorisations=Authorization.query.filter_by(user_id=moi.id).order_by(Authorization.id.desc()).limit(4).all())


@bp.post("/pointage/<geste>")
@employe_requis
@action("employee.dashboard")
def pointage(geste):
    moi = current_user._get_current_object()
    if geste == "arrivee":
        p = pointer_arrivee(moi, teletravail=request.form.get("teletravail") == "1")
        return f"Arrivée enregistrée à {p.check_in:%H:%M}."
    if geste == "depart":
        p = pointer_depart(moi)
        return f"Départ enregistré à {p.check_out:%H:%M}. Temps de travail : {duree(p.travail_minutes)}."
    if geste == "pause":
        pause = pauses.commencer(moi, request.form.get("genre"), request.form.get("motif"))
        return f"{pause.libelle_genre} commencée à {pause.debut:%H:%M}."
    if geste == "reprise":
        return f"Pause terminée. Durée : {duree(pauses.terminer(moi).minutes)}."
    raise v.Invalide("Pointage inconnu.")


@bp.get("/presences")
@employe_requis
def presences():
    debut, fin = lire_date(request.args.get("debut")), lire_date(request.args.get("fin"))
    requete = Attendance.query.filter_by(user_id=current_user.id)
    if debut:
        requete = requete.filter(Attendance.date >= debut)
    if fin:
        requete = requete.filter(Attendance.date <= fin)
    if request.args.get("statut") in STATUTS_PRESENCE:
        requete = requete.filter_by(statut=request.args["statut"])
    page = lister(requete, {"date": Attendance.date, "travail": Attendance.travail_minutes,
                            "retard": Attendance.retard_minutes}, "date", "desc")
    controles = {c.date: c for c in AttendanceCheck.query.filter(AttendanceCheck.user_id == current_user.id,
                                                                AttendanceCheck.date.in_([p.date for p in page.items]))}
    return render_template("employee/presences.html", page=page, statuts=STATUTS_PRESENCE, controles=controles)


@bp.get("/breaks")
@employe_requis
def mes_pauses():
    requete = Break.query.filter_by(user_id=current_user.id)
    if request.args.get("genre") in TYPES_PAUSE:
        requete = requete.filter_by(genre=request.args["genre"])
    return render_template("employee/pauses.html", page=lister(requete, {"date": Break.debut, "duree": Break.minutes}, "date", "desc"), genres=TYPES_PAUSE)


@bp.get("/documents")
@employe_requis
def documents():
    requete = SignedDocument.query.filter_by(user_id=current_user.id, remplace=False)
    return render_template("employee/documents.html", page=lister(requete, {"date": SignedDocument.id}, "date", "desc"))


@bp.get("/calendar")
@employe_requis
def calendrier():
    return render_template("employee/calendar.html")


@bp.get("/absences")
@employe_requis
def absences():
    requete = Absence.query.filter_by(user_id=current_user.id)
    if request.args.get("statut") in STATUTS_ABSENCE:
        requete = requete.filter_by(statut=request.args["statut"])
    debut, fin = bornes("annee")
    page = lister(requete, {"date": Absence.date}, "date", "desc")
    ouvrir = request.args.get("justifier", type=int)
    return render_template("employee/absences.html", page=page, documents=derniers("absence", [a.id for a in page.items]), ouvrir=Absence.query.filter_by(
                               id=ouvrir, user_id=current_user.id).first() if ouvrir else None,
                           statuts=STATUTS_ABSENCE, stats=resume(debut, fin, user_id=current_user.id))


@bp.post("/absences/<int:numero>/justifier")
@employe_requis
@action("employee.absences")
def justifier(numero):
    absence = Absence.query.filter_by(id=numero, user_id=current_user.id).first_or_404()
    if absence.statut == "justifiee":
        raise v.Invalide("Cette absence est déjà justifiée.")
    if not absence.justifiable(aujourdhui()):
        raise v.Invalide("Le délai est dépassé ou la décision est prise. Demandez à l'administrateur de rouvrir le dossier.")
    explication = v.texte(request.form.get("explication"), "Motif détaillé", 500, minimum=5)
    commentaire = v.texte(request.form.get("commentaire"), "Commentaire", 500, requis=False)
    fichier, origine = enregistrer_piece(request.files.get("fichier"), "absences")
    ancien = None
    if fichier:
        ancien, absence.fichier, absence.fichier_nom = absence.fichier, fichier, origine
    absence.explication, absence.commentaire_employe, absence.statut = explication, commentaire, "en_attente"
    absence.justifie_le = maintenant()
    absence.commentaire_admin, absence.decide_le, absence.decide_par_id = "", None, None
    # Le contenu de la justification reste hors du journal et des emails.
    journaliser("absence", f"Justification déposée pour l'absence du {absence.date:%d/%m/%Y}")
    notifier_admins("absence", "Justification à examiner",
                    f"{current_user.nom_complet} : absence du {absence.date:%d/%m/%Y}.", "/admin/absences?statut=en_attente")
    db.session.commit()
    supprimer("absences", ancien)
    return "Justification envoyée à l'administrateur."


def _avec_piece(dossier, fonction):
    """Range la piece jointe, puis l'efface si la demande est finalement refusee par les controles."""
    piece = enregistrer_piece(request.files.get("fichier"), dossier)
    try:
        return fonction(current_user._get_current_object(), request.form, piece)
    except v.Invalide:
        supprimer(dossier, piece[0])
        raise


@bp.get("/authorizations")
@employe_requis
def authorizations():
    requete = Authorization.query.filter_by(user_id=current_user.id)
    if request.args.get("statut") in STATUTS_DEMANDE:
        requete = requete.filter_by(statut=request.args["statut"])
    page = lister(requete, {"date": Authorization.date, "depot": Authorization.id}, "depot", "desc")
    return render_template("employee/authorizations.html", page=page, statuts=STATUTS_DEMANDE)


@bp.post("/authorizations/new")
@employe_requis
@action("employee.authorizations")
def autorisation_demander():
    _avec_piece("autorisations", demander_autorisation)
    return "Demande d'autorisation envoyée.", url_for("employee.authorizations")


@bp.post("/authorizations/<int:numero>/cancel")
@employe_requis
@action("employee.authorizations")
def autorisation_annuler(numero):
    annuler(Authorization.query.filter_by(id=numero, user_id=current_user.id).first_or_404())
    return "Demande annulée."


@bp.get("/leaves")
@employe_requis
def leaves():
    requete = LeaveRequest.query.filter_by(user_id=current_user.id)
    if request.args.get("statut") in STATUTS_DEMANDE:
        requete = requete.filter_by(statut=request.args["statut"])
    page = lister(requete, {"date": LeaveRequest.date_debut, "depot": LeaveRequest.id}, "depot", "desc")
    return render_template("employee/leaves.html", page=page, statuts=STATUTS_DEMANDE, documents=derniers("conge", [c.id for c in page.items]), solde=solde(current_user),
                           types=LeaveType.query.filter_by(archive=False).order_by(LeaveType.id).all())


@bp.post("/leaves/new")
@employe_requis
@action("employee.leaves")
def conge_demander():
    demande = _avec_piece("conges", demander_conge)
    return f"Demande envoyée : {demande.jours} jour(s) ouvrable(s).", url_for("employee.leaves")


@bp.post("/leaves/<int:numero>/cancel")
@employe_requis
@action("employee.leaves")
def conge_annuler(numero):
    annuler(LeaveRequest.query.filter_by(id=numero, user_id=current_user.id).first_or_404())
    return "Demande annulée."
