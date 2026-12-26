"""Autorisations de sortie et conges : depot, controles, decision, annulation."""
from datetime import date

from sqlalchemy import func

from ..extensions import db
from ..models import Absence, Attendance, Authorization, LeaveDecision, LeaveRequest, LeaveType
from ..utils import validation as v
from ..utils.temps import aujourdhui, duree, maintenant
from .horaires import Calendrier
from .journal import journaliser
from .notifications import notifier, notifier_admins
from .presences import conge_du, recalculer_jour


def demander_autorisation(utilisateur, donnees, piece=(None, None)):
    jour = v.date_requise(donnees.get("date"))
    debut, fin = v.heure_requise(donnees.get("heure_debut"), "Heure de début"), \
        v.heure_requise(donnees.get("heure_fin"), "Heure de fin")
    motif = v.texte(donnees.get("motif"), "Motif", 500, minimum=3)
    if jour < aujourdhui():
        raise v.Invalide("La date de sortie est déjà passée.")
    if fin <= debut:
        raise v.Invalide("L'heure de fin doit suivre l'heure de début.")
    if not Calendrier().ouvrable(utilisateur, jour):
        raise v.Invalide("Ce jour n'est pas travaillé : aucune autorisation n'est nécessaire.")
    if conge_du(utilisateur.id, jour):
        raise v.Invalide("Vous êtes en congé à cette date.")
    if Authorization.query.filter(Authorization.user_id == utilisateur.id, Authorization.date == jour,
                                  Authorization.statut.in_(["en_attente", "acceptee"]),
                                  Authorization.heure_debut < fin, Authorization.heure_fin > debut).first():
        raise v.Invalide("Une autre demande couvre déjà cette plage horaire.")
    demande = Authorization(user_id=utilisateur.id, date=jour, heure_debut=debut, heure_fin=fin, motif=motif,
                            fichier=piece[0], fichier_nom=piece[1])
    db.session.add(demande)
    db.session.flush()
    journaliser("autorisation", f"Demande n° {demande.id} déposée pour le {jour:%d/%m/%Y}")
    detail = f"{utilisateur.nom_complet} : {jour:%d/%m/%Y}, {debut:%H:%M} – {fin:%H:%M} ({duree(demande.duree_minutes)})."
    notifier_admins("autorisation", "Nouvelle demande d'autorisation", detail, "/admin/authorizations",
                    modele="autorisation_recue", demande=demande, demandeur=utilisateur)
    return demande


def solde(utilisateur, annee=None, sauf=None):
    """Droits annuels, jours pris et jours en attente. Un conge compte sur l'annee de son premier jour."""
    annee = annee or aujourdhui().year
    requete = db.session.query(LeaveRequest.statut, func.sum(LeaveRequest.jours)).join(LeaveType).filter(
        LeaveRequest.user_id == utilisateur.id, LeaveType.deductible.is_(True),
        LeaveRequest.statut.in_(["en_attente", "acceptee"]),
        LeaveRequest.date_debut >= date(annee, 1, 1), LeaveRequest.date_debut <= date(annee, 12, 31))
    if sauf:
        requete = requete.filter(LeaveRequest.id != sauf)
    sommes = dict(requete.group_by(LeaveRequest.statut).all())
    droits = utilisateur.profile.solde_annuel
    pris, attente = sommes.get("acceptee", 0) or 0, sommes.get("en_attente", 0) or 0
    return {"droits": droits, "pris": pris, "attente": attente, "restant": droits - pris,
            "disponible": droits - pris - attente}


def _chevauche(utilisateur_id, debut, fin, statuts, sauf=0):
    return LeaveRequest.query.filter(LeaveRequest.user_id == utilisateur_id, LeaveRequest.id != sauf,
                                     LeaveRequest.statut.in_(statuts), LeaveRequest.date_debut <= fin,
                                     LeaveRequest.date_fin >= debut).first()


def demander_conge(utilisateur, donnees, piece=(None, None)):
    type_id = donnees.get("type_id", "")
    genre = db.session.get(LeaveType, int(type_id)) if str(type_id).isdigit() else None
    if genre is None or genre.archive:
        raise v.Invalide("Choisissez un type de congé.")
    debut = v.date_requise(donnees.get("date_debut"), "Date de début")
    fin = v.date_requise(donnees.get("date_fin"), "Date de fin")
    motif = v.texte(donnees.get("motif"), "Motif", 500, requis=False)
    if fin < debut:
        raise v.Invalide("La date de fin doit suivre la date de début.")
    if (fin - debut).days > 365:
        raise v.Invalide("Une demande est limitée à un an.")
    if debut < aujourdhui() and genre.deductible:
        raise v.Invalide("Ce type de congé doit être demandé avant son début.")
    if (aujourdhui() - debut).days > 30:
        raise v.Invalide("Cette période est trop ancienne pour être demandée en ligne.")
    if genre.justificatif_requis and not piece[0]:
        raise v.Invalide(f"Un justificatif est obligatoire pour « {genre.nom} ».")
    if _chevauche(utilisateur.id, debut, fin, ["en_attente", "acceptee"]):
        raise v.Invalide("Cette période chevauche une autre demande de congé.")
    if Attendance.query.filter(Attendance.user_id == utilisateur.id, Attendance.date.between(debut, fin)).first():
        raise v.Invalide("Vous avez pointé pendant cette période.")
    jours = len(Calendrier().jours_ouvrables(utilisateur, debut, fin))
    if jours == 0:
        raise v.Invalide("Cette période ne contient aucun jour ouvrable.")
    if genre.deductible and jours > solde(utilisateur, debut.year)["disponible"]:
        raise v.Invalide(f"Solde insuffisant : {jours} jour(s) demandé(s), "
                         f"{solde(utilisateur, debut.year)['disponible']:g} disponible(s).")
    demande = LeaveRequest(user_id=utilisateur.id, type_id=genre.id, date_debut=debut, date_fin=fin, jours=jours,
                           motif=motif, fichier=piece[0], fichier_nom=piece[1])
    demande.type = genre
    db.session.add(demande)
    db.session.flush()
    journaliser("conge", f"Demande n° {demande.id} déposée : {jours} jour(s) à partir du {debut:%d/%m/%Y}")
    notifier_admins("conge", "Nouvelle demande de congé",
                    f"{utilisateur.nom_complet} : du {debut:%d/%m/%Y} au {fin:%d/%m/%Y}, {jours} jour(s).",
                    "/admin/leaves", modele="conge_recu", demande=demande, demandeur=utilisateur)
    return demande


def decider(demande, accepter, commentaire, admin):
    """Accepte ou refuse une autorisation ou un conge en attente."""
    est_conge = isinstance(demande, LeaveRequest)
    if demande.statut != "en_attente":
        raise v.Invalide("Cette demande a déjà été traitée.")
    commentaire = v.texte(commentaire, "Commentaire", 500, requis=not accepter)
    if accepter and est_conge:
        if _chevauche(demande.user_id, demande.date_debut, demande.date_fin, ["acceptee"], demande.id):
            raise v.Invalide("Un autre congé accepté couvre déjà cette période.")
        if Attendance.query.filter(Attendance.user_id == demande.user_id,
                                   Attendance.date.between(demande.date_debut, demande.date_fin)).first():
            raise v.Invalide("L'employé a pointé pendant cette période : la demande ne peut pas être acceptée.")
        if demande.type.deductible and demande.jours > solde(demande.user, demande.date_debut.year, demande.id)["restant"]:
            raise v.Invalide("Le solde de congés de l'employé est insuffisant.")
    demande.statut = "acceptee" if accepter else "refusee"
    demande.commentaire_admin, demande.decide_le, demande.decide_par_id = commentaire, maintenant(), admin.id
    mot = "acceptée" if accepter else "refusée"
    if est_conge:
        if accepter:
            for a in Absence.query.filter(Absence.user_id == demande.user_id, Absence.statut != "justifiee",
                                          Absence.date.between(demande.date_debut, demande.date_fin)):
                a.statut, a.commentaire_admin = "justifiee", f"Couverte par le congé n° {demande.id}"
        titre = f"Demande de congé {mot}"
        message = f"Du {demande.date_debut:%d/%m/%Y} au {demande.date_fin:%d/%m/%Y} ({demande.jours} jour(s))."
        from .documents import rapport_conge
        db.session.flush()
        document = rapport_conge(demande, admin)
        db.session.add(LeaveDecision(leave_id=demande.id, admin_id=admin.id, admin_nom=admin.nom_complet, decision=demande.statut,
                                     motif=commentaire, document_id=document.id))
        if not accepter:
            message += f" Motif : {commentaire}"
        notifier(demande.user, "conge", titre, message[:300], "/employee/leaves", modele="conge_decision", demande=demande,
                 admin_nom=admin.nom_complet, document=document)
        journaliser("conge", f"Congé {'accepté' if accepter else 'refusé'} : {demande.user.nom_complet}, demande n° {demande.id}"
                    + (f". Motif : {commentaire}" if not accepter else ""), rapport=document.reference)
    else:
        db.session.flush()
        recalculer_jour(demande.user_id, demande.date)
        titre = f"Demande d'autorisation {mot}"
        message = f"Le {demande.date:%d/%m/%Y}, de {demande.heure_debut:%H:%M} à {demande.heure_fin:%H:%M}."
        notifier(demande.user, "autorisation", titre, message, "/employee/authorizations",
                 modele="autorisation_decision", demande=demande)
        journaliser("autorisation", f"Demande n° {demande.id} {mot} ({demande.user.nom_complet})")


def annuler(demande):
    """Par l'employe : tant que la demande est en attente, ou acceptee mais pas encore commencee."""
    est_conge = isinstance(demande, LeaveRequest)
    debut = demande.date_debut if est_conge else demande.date
    if demande.statut == "acceptee" and debut <= aujourdhui():
        raise v.Invalide("Cette demande a déjà commencé : contactez l'administrateur.")
    if demande.statut not in ("en_attente", "acceptee"):
        raise v.Invalide("Cette demande ne peut plus être annulée.")
    demande.statut = "annulee"
    quoi, lien = ("conge", "/admin/leaves") if est_conge else ("autorisation", "/admin/authorizations")
    journaliser(quoi, f"Demande n° {demande.id} annulée par l'employé")
    notifier_admins(quoi, "Demande annulée", f"{demande.user.nom_complet} a annulé sa demande du {debut:%d/%m/%Y}.", lien)
