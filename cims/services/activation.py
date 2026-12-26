"""Demandes de compte : l'administrateur accepte ou refuse, la personne est prevenue, la decision est conservee."""
from flask_login import current_user
from sqlalchemy import or_

from ..extensions import db
from ..models import AccountDecision, User
from ..utils import validation as v
from .courriels import envoyer, smtp_actif
from .journal import journaliser
from .notifications import notifier, notifier_admins
from .reglages import reglage

ETATS = {"a_traiter": "À traiter", "non_verifiee": "Email non vérifié", "acceptee": "Acceptées", "refusee": "Refusées"}
TITRE = "Nouvelle demande d'activation"


def filtrer(etat):
    """Requete des comptes dans un etat donne ; tous les comptes issus d'une demande sinon."""
    derniere = db.session.query(AccountDecision.decision).filter(AccountDecision.user_id == User.id) \
        .order_by(AccountDecision.id.desc()).limit(1).correlate(User).scalar_subquery()
    conditions = {
        "a_traiter": (User.status == "pending", User.email_verified.is_(True)),
        "non_verifiee": (User.status == "pending", User.email_verified.is_(False)),
        "acceptee": (User.status != "pending", derniere == "acceptee"),
        "refusee": (User.status == "disabled", derniere == "refusee")}
    return User.query.filter(*conditions[etat]) if etat in conditions \
        else User.query.filter(or_(User.status == "pending", derniere.isnot(None)))


def nombre_a_traiter():
    return User.query.filter_by(status="pending", email_verified=True).count()


def sans_destinataire():
    """Vrai si l'envoi fonctionne mais qu'aucun administrateur ne peut recevoir l'email d'une demande."""
    return smtp_actif() and not reglage("email_activations") and \
        not any(a.accepte_email("administratif") for a in User.query.filter_by(role="admin", status="active", is_demo=False))


def signaler(utilisateur):
    """Previent les administrateurs : cloche, email et lien direct vers la demande."""
    message, lien = f"{utilisateur.nom_complet} a confirmé son adresse email.", f"/admin/activations?demande={utilisateur.id}"
    notifier_admins("administratif", TITRE, message, lien, modele="compte_nouveau", nouveau=utilisateur)
    adresse = reglage("email_activations")
    if adresse and not User.query.filter_by(role="admin", status="active", email=adresse).first():
        envoyer("compte_nouveau", adresse, TITRE, utilisateur={"prenom": "à vous"}, message=message, lien=lien, nouveau=utilisateur)


def decider(utilisateur, accepter, motif="", garant=False):
    """Accepte ou refuse une demande. Renvoie la ligne d'email adressee a la personne."""
    if utilisateur.status != "pending" and not (accepter and utilisateur.demande_refusee):
        raise v.Invalide("Cette demande a déjà été traitée.")
    if accepter and not utilisateur.email_verified and not garant:
        raise v.Invalide("Cette personne n'a pas encore confirmé son adresse email.")
    motif = "" if accepter else v.texte(motif, "Motif du refus", 250, minimum=5)
    utilisateur.status = "active" if accepter else "disabled"
    if accepter:
        utilisateur.email_verified = True
    utilisateur.decisions.insert(0, AccountDecision(decision="acceptee" if accepter else "refusee", motif=motif,
                                                    admin_id=current_user.id, admin_nom=current_user.nom_complet))
    journaliser("activation", f"Compte {'accepté' if accepter else 'refusé'} : {utilisateur.nom_complet} ({utilisateur.email})"
                + (f". Motif : {motif}" if motif else ""))
    if accepter:
        notifier(utilisateur, "administratif", "Bienvenue", "Votre compte a été activé par l'administrateur.", "/")
    # La decision est toujours envoyee, quelles que soient les preferences d'emails.
    return envoyer("compte_active" if accepter else "compte_refuse", utilisateur.email,
                   "Votre compte CIMS est activé" if accepter else "Votre demande de compte CIMS a été refusée",
                   utilisateur=utilisateur, motif=motif, lien="/login")


def suite_email(ligne):
    return "Un email l'en informe." if ligne.statut == "en_attente" else f"Email non envoyé. {ligne.erreur}"
