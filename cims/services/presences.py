"""Pointage et calculs de temps. L'heure vient toujours du serveur."""
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from ..extensions import db
from ..models import Absence, Attendance, AttendanceCheck, Authorization, Break, EmployeeProfile, LeaveRequest, User
from ..utils.temps import aujourdhui, duree, lire_heure, maintenant
from ..utils.validation import Invalide
from .horaires import Calendrier
from .journal import journaliser
from .notifications import notifier
from .reglages import reglage

STATUTS_JOUR = {
    "present": "Présent", "en_retard": "En retard", "depart_anticipe": "Départ anticipé",
    "teletravail": "Télétravail", "autorise": "Autorisé", "conge": "En congé", "absent": "Absent",
    "absence_justifiee": "Absence justifiée", "absence_non_justifiee": "Absence non justifiée",
    "ferie": "Jour férié", "repos": "En repos", "attendu": "Attendu", "en_pause": "En pause",
}


def absence_ouverte(absence):
    """Absence constatee par l'application et encore sans reponse : un pointage peut la remplacer."""
    return absence.source == "auto" and absence.statut in ("a_justifier", "non_justifiee") and not absence.explication \
        and not absence.decide_le and not absence.confirmee_le


def notifier_retard(utilisateur, presence, calendrier=None):
    horaire = (calendrier or Calendrier()).horaire(utilisateur, presence.date)
    prevue = f"{horaire.heure_debut:%H:%M}" if horaire else "–"
    notifier(utilisateur, "presence", f"Retard du {presence.date:%d/%m/%Y}",
             f"Heure prévue : {prevue}. Arrivée : {presence.check_in:%H:%M}. Retard : {presence.retard_minutes} minute(s).",
             "/employee/presences", modele="retard" if reglage("email_retard") else None, presence=presence, prevue=prevue)


def _minutes(ecart):
    return int(ecart.total_seconds() // 60)


def recalculer(presence, calendrier=None):
    """Retard, depart anticipe, travail, heures supplementaires et statut d'une journee."""
    calendrier = calendrier or Calendrier()
    utilisateur = presence.user or db.session.get(User, presence.user_id)
    jour, horaire = presence.date, calendrier.horaire(utilisateur, presence.date)
    ouvrable = calendrier.ouvrable(utilisateur, jour)
    presence.retard_minutes = presence.anticipe_minutes = presence.travail_minutes = presence.supp_minutes = 0
    couvert = False

    if ouvrable:
        debut, fin = datetime.combine(jour, horaire.heure_debut), datetime.combine(jour, horaire.heure_fin)
        marge = timedelta(minutes=horaire.tolerance_minutes)
        # Une autorisation acceptee en debut ou fin de journee deplace l'heure attendue.
        for a in Authorization.query.filter_by(user_id=utilisateur.id, date=jour, statut="acceptee"):
            a_debut, a_fin = datetime.combine(jour, a.heure_debut), datetime.combine(jour, a.heure_fin)
            if a_debut <= debut + marge and a_fin > debut and presence.check_in > debut + marge:
                debut, couvert = a_fin, True
            if a_fin >= fin - marge and a_debut < fin and presence.check_out and presence.check_out < fin - marge:
                fin, couvert = a_debut, True
        if presence.check_in > debut + marge:
            presence.retard_minutes = _minutes(presence.check_in - debut)
        if presence.check_out and presence.check_out < fin - marge:
            presence.anticipe_minutes = _minutes(fin - presence.check_out)

    if presence.check_out:
        pause = presence.pause_minutes
        if not pause and horaire and horaire.pause_debut:
            # Sans pause pointee, on deduit la part de la pause prevue comprise dans la presence.
            p_debut = datetime.combine(jour, horaire.pause_debut)
            p_fin = p_debut + timedelta(minutes=horaire.pause_minutes)
            pause = max(0, _minutes(min(p_fin, presence.check_out) - max(p_debut, presence.check_in)))
        presence.travail_minutes = max(0, _minutes(presence.check_out - presence.check_in) - pause)
        attendu = horaire.minutes_attendues if ouvrable else 0
        presence.supp_minutes = max(0, presence.travail_minutes - attendu)

    if presence.retard_minutes:
        presence.statut = "en_retard"
    elif presence.anticipe_minutes:
        presence.statut = "depart_anticipe"
    elif couvert:
        presence.statut = "autorise"
    elif presence.teletravail:
        presence.statut = "teletravail"
    else:
        presence.statut = "present"
    return presence


def recalculer_jour(utilisateur_id, jour):
    presence = Attendance.query.filter_by(user_id=utilisateur_id, date=jour).first()
    if presence:
        recalculer(presence)


def conge_du(utilisateur_id, jour):
    return LeaveRequest.query.filter(LeaveRequest.user_id == utilisateur_id, LeaveRequest.statut == "acceptee",
                                     LeaveRequest.date_debut <= jour, LeaveRequest.date_fin >= jour).first()


def presence_du_jour(utilisateur):
    return Attendance.query.filter_by(user_id=utilisateur.id, date=aujourdhui()).first()


def pointer_arrivee(utilisateur, teletravail=False):
    from .verification import actualiser, noter_application
    instant = maintenant()
    presence = presence_du_jour(utilisateur)
    if presence is not None:
        controle = presence.source == "terminal" and AttendanceCheck.query.filter_by(user_id=utilisateur.id, date=presence.date).first()
        if not controle or controle.app_arrivee:
            raise Invalide("Votre arrivée est déjà enregistrée aujourd'hui.")
        # Le terminal a deja enregistre l'arrivee : ce pointage complete la meme presence.
        noter_application(utilisateur, instant, "arrivee")
        presence.teletravail = teletravail
        actualiser(utilisateur, presence.date)
        journaliser("pointage", f"Arrivée confirmée dans l'application à {instant:%H:%M}", acteur=utilisateur)
        return presence
    if conge_du(utilisateur.id, instant.date()):
        raise Invalide("Vous êtes en congé aujourd'hui. Contactez l'administrateur si c'est une erreur.")
    absence = Absence.query.filter_by(user_id=utilisateur.id, date=instant.date()).first()
    if absence is not None:
        if not absence_ouverte(absence):
            raise Invalide("Une absence est déjà enregistrée pour aujourd'hui. Contactez l'administrateur.")
        db.session.delete(absence)
        journaliser("absence", "Absence automatique du jour retirée après un pointage tardif", acteur=utilisateur)
    presence = Attendance(user_id=utilisateur.id, date=instant.date(), check_in=instant, teletravail=teletravail,
                          pause_minutes=0)
    presence.user = utilisateur
    db.session.add(presence)
    try:
        db.session.flush()      # la contrainte d'unicite tranche si deux clics arrivent ensemble
    except IntegrityError:
        db.session.rollback()
        raise Invalide("Votre arrivée est déjà enregistrée aujourd'hui.") from None
    recalculer(presence)
    noter_application(utilisateur, instant, "arrivee")
    actualiser(utilisateur, instant.date())
    journaliser("pointage", f"Arrivée à {instant:%H:%M}", acteur=utilisateur)
    if presence.retard_minutes:
        notifier_retard(utilisateur, presence)
    elif reglage("email_pointage"):
        notifier(utilisateur, "presence", "Arrivée confirmée", f"Pointage enregistré à {instant:%H:%M}.",
                 "/employee/presences", modele="pointage", presence=presence)
    return presence


def pointer_depart(utilisateur):
    presence, instant = presence_du_jour(utilisateur), maintenant()
    if presence is None:
        raise Invalide("Pointez d'abord votre arrivée.")
    if presence.check_out:
        raise Invalide("Votre départ est déjà enregistré aujourd'hui.")
    from .pauses import en_cours, fermer
    from .verification import actualiser, noter_application
    pause = en_cours(utilisateur.id)
    if pause is not None and pause.date == presence.date:
        fermer(pause, presence, instant)
        journaliser("pause", f"Pause terminée par le départ, durée {duree(pause.minutes)}", acteur=utilisateur)
    presence.check_out = max(instant, presence.check_in)
    recalculer(presence)
    noter_application(utilisateur, instant, "depart")
    actualiser(utilisateur, presence.date)
    journaliser("pointage", f"Départ à {instant:%H:%M}", acteur=utilisateur)
    if reglage("email_pointage"):
        notifier(utilisateur, "presence", "Départ confirmé",
                 f"Départ à {instant:%H:%M}. Temps de travail : {duree(presence.travail_minutes)}.",
                 "/employee/presences", modele="pointage", presence=presence)
    return presence


def saisir(utilisateur, jour, arrivee, depart=None, pause=0, teletravail=False, motif="", source="manuel",
           calendrier=None, remplacer=False, admin=None):
    """Saisie ou correction par l'administrateur. Le motif est controle par l'appelant."""
    if jour > aujourdhui():
        raise Invalide("Une présence ne peut pas être enregistrée dans le futur.")
    if depart and depart < arrivee:
        raise Invalide("L'heure de départ doit suivre l'heure d'arrivée.")
    presence = Attendance.query.filter_by(user_id=utilisateur.id, date=jour).first()
    if presence and not remplacer:
        raise Invalide("Une présence existe déjà pour cette date.")
    if conge_du(utilisateur.id, jour):
        raise Invalide("L'employé est en congé approuvé à cette date.")
    absence = Absence.query.filter_by(user_id=utilisateur.id, date=jour).first()
    if absence:
        if not absence_ouverte(absence):
            raise Invalide("Une absence est enregistrée à cette date. Annulez-la d'abord.")
        if not motif:
            raise Invalide("Une absence est déjà constatée : indiquez le motif de la correction.")
        db.session.delete(absence)
    avant = f"{presence.check_in:%H:%M} – {presence.check_out.strftime('%H:%M') if presence.check_out else '…'}" \
        if presence else "aucune"
    if presence is None:
        presence = Attendance(user_id=utilisateur.id, date=jour)
        db.session.add(presence)
    presence.user = utilisateur
    presence.check_in = datetime.combine(jour, arrivee)
    presence.check_out = datetime.combine(jour, depart) if depart else None
    if presence.check_out and pause > _minutes(presence.check_out - presence.check_in):
        raise Invalide("La pause est plus longue que la présence.")
    presence.pause_minutes, presence.pause_debut = pause, None
    presence.teletravail, presence.motif, presence.source = teletravail, motif, source
    db.session.flush()
    recalculer(presence, calendrier)
    from .pauses import abandonner
    from .verification import heures, valider_saisie
    abandonner(utilisateur.id, jour)
    valider_saisie(utilisateur, jour, admin, motif, avant, heures(presence))
    return presence, avant


def employes_actifs(departement_id=None):
    requete = User.query.options(joinedload(User.profile).joinedload(EmployeeProfile.department)) \
        .filter(User.role == "employee", User.status == "active")
    if departement_id:
        requete = requete.join(EmployeeProfile).filter(EmployeeProfile.department_id == departement_id)
    return requete.order_by(User.nom, User.prenom).all()


def limite_absence(calendrier, utilisateur, jour):
    """Heure a partir de laquelle une personne non pointee est consideree absente."""
    limite = datetime.combine(jour, lire_heure(reglage("heure_limite_absence")))
    horaire = calendrier.horaire(utilisateur, jour)
    if horaire:
        limite = max(limite, datetime.combine(jour, horaire.heure_debut) + timedelta(minutes=horaire.tolerance_minutes))
    return limite


def etat_journee(jour, utilisateurs, calendrier=None):
    """Statut de chaque personne pour un jour donne, en quelques requetes seulement."""
    calendrier = calendrier or Calendrier()
    numeros = [u.id for u in utilisateurs]
    presences = {p.user_id: p for p in Attendance.query.filter(Attendance.date == jour, Attendance.user_id.in_(numeros))}
    absences = {a.user_id: a for a in Absence.query.filter(Absence.date == jour, Absence.user_id.in_(numeros))}
    conges = {c.user_id for c in LeaveRequest.query.filter(
        LeaveRequest.statut == "acceptee", LeaveRequest.date_debut <= jour, LeaveRequest.date_fin >= jour)}
    pauses = {p.user_id: p for p in Break.query.filter_by(date=jour, statut="en_cours")} if jour == aujourdhui() else {}
    lignes, instant = [], maintenant()
    for u in utilisateurs:
        presence, absence = presences.get(u.id), absences.get(u.id)
        embauche = u.profile.date_embauche if u.profile else None
        if presence:
            statut = "en_pause" if u.id in pauses and not presence.check_out else presence.statut
        elif u.id in conges:
            statut = "conge"
        elif absence:
            statut = {"justifiee": "absence_justifiee", "non_justifiee": "absence_non_justifiee",
                      "refusee": "absence_non_justifiee"}.get(absence.statut, "absent")
        elif calendrier.ferie(jour):
            statut = "ferie"
        elif not calendrier.ouvrable(u, jour) or (embauche and embauche > jour):
            statut = "repos"
        elif instant >= limite_absence(calendrier, u, jour):
            statut = "absent"
        else:
            statut = "attendu"
        lignes.append({"user": u, "presence": presence, "absence": absence, "statut": statut, "pause": pauses.get(u.id),
                       "libelle": STATUTS_JOUR[statut]})
    return lignes
