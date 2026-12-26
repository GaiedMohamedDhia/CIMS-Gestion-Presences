"""Pauses des employes : motif, chronometre, une seule a la fois."""
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from ..extensions import db
from ..models import Attendance, Break, EmployeeProfile, User
from ..models.controle import TYPES_PAUSE
from ..utils import validation as v
from ..utils.temps import aujourdhui, duree, maintenant
from .journal import journaliser
from .reglages import reglage


def _minutes(ecart):
    return max(0, int(ecart.total_seconds() // 60))


def remunerees():
    return {g for g in reglage("pauses_remunerees").split(",") if g in TYPES_PAUSE}


def en_cours(utilisateur_id):
    return Break.query.filter_by(user_id=utilisateur_id, statut="en_cours").first()


def commencer(utilisateur, genre, motif=""):
    genre = v.choix(genre, TYPES_PAUSE, "Motif de la pause")
    motif = v.texte(motif, "Précisez le motif", 200, requis=genre == "autre", minimum=3 if genre == "autre" else 0)
    presence = Attendance.query.filter_by(user_id=utilisateur.id, date=aujourdhui()).first()
    if presence is None or presence.check_out:
        raise v.Invalide("La pause est possible entre l'arrivée et le départ.")
    if en_cours(utilisateur.id):
        raise v.Invalide("Une pause est déjà en cours. Terminez-la d'abord.")
    pause = Break(user_id=utilisateur.id, date=presence.date, debut=max(maintenant(), presence.check_in), genre=genre, motif=motif,
                  remuneree=genre in remunerees())
    db.session.add(pause)
    try:
        db.session.flush()      # l'index unique tranche si deux clics arrivent ensemble
    except IntegrityError:
        db.session.rollback()
        raise v.Invalide("Une pause est déjà en cours. Terminez-la d'abord.") from None
    presence.pause_debut = pause.debut
    journaliser("pause", f"Début de pause à {pause.debut:%H:%M} ({pause.libelle_genre})", acteur=utilisateur)
    return pause


def terminer(utilisateur, instant=None):
    pause = en_cours(utilisateur.id)
    if pause is None:
        raise v.Invalide("Aucune pause n'est en cours.")
    presence = Attendance.query.filter_by(user_id=utilisateur.id, date=pause.date).first()
    fermer(pause, presence, instant or maintenant())
    journaliser("pause", f"Fin de pause à {pause.fin:%H:%M}, durée {duree(pause.minutes)} ({pause.libelle_genre})", acteur=utilisateur)
    return pause


def fermer(pause, presence, instant):
    pause.fin, pause.statut = max(instant, pause.debut), "terminee"
    pause.minutes = _minutes(pause.fin - pause.debut)
    if presence:
        presence.pause_debut = None
        if not pause.remuneree:
            presence.pause_minutes = (presence.pause_minutes or 0) + pause.minutes


def abandonner(utilisateur_id, jour=None):
    """Pause restee ouverte alors que la journee est close ou corrigee : sa duree n'est pas inventee."""
    requete = Break.query.filter(Break.statut == "en_cours")
    if utilisateur_id:
        requete = requete.filter(Break.user_id == utilisateur_id)
    requete = requete.filter(Break.date == jour) if jour else requete.filter(Break.date < aujourdhui())
    nb = 0
    for pause in requete.all():
        pause.statut = "interrompue"
        presence = Attendance.query.filter_by(user_id=pause.user_id, date=pause.date).first()
        if presence:
            presence.pause_debut = None
        nb += 1
    return nb


def duree_du_jour(utilisateur_id, jour, instant=None):
    """(minutes totales, minutes deduites) ; une pause ouverte compte jusqu'a maintenant."""
    instant, total, deduites = instant or maintenant(), 0, 0
    for p in Break.query.filter_by(user_id=utilisateur_id, date=jour):
        n = _minutes(instant - p.debut) if p.statut == "en_cours" else p.minutes
        total, deduites = total + n, deduites + (0 if p.remuneree else n)
    return total, deduites


def ouvertes(departement_id=None):
    requete = Break.query.options(joinedload(Break.user).joinedload(User.profile).joinedload(EmployeeProfile.department)) \
        .join(User, Break.user_id == User.id).filter(Break.statut == "en_cours", User.role == "employee")
    if departement_id:
        requete = requete.join(EmployeeProfile).filter(EmployeeProfile.department_id == departement_id)
    return requete.order_by(Break.debut).all()


def nombre_par_personne(jour):
    return dict(db.session.query(Break.user_id, db.func.count(Break.id)).filter(Break.date == jour).group_by(Break.user_id).all())


__all__ = ["commencer", "terminer", "fermer", "abandonner", "en_cours", "ouvertes", "duree_du_jour",
           "nombre_par_personne", "remunerees"]
