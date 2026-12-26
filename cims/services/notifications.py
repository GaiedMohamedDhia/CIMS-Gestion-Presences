from ..extensions import db
from ..models import Notification, User
from .courriels import envoyer


def notifier(utilisateur, categorie, titre, message="", lien="", modele=None, document=None, **contexte):
    """Notification dans l'application, et email si un modele est donne et accepte par la personne."""
    db.session.add(Notification(user_id=utilisateur.id, categorie=categorie, titre=titre[:120],
                                message=message[:300], lien=lien))
    if modele and utilisateur.accepte_email(categorie):
        envoyer(modele, utilisateur.email, titre, utilisateur=utilisateur, message=message, lien=lien, document=document, **contexte)


def notifier_admins(categorie, titre, message="", lien="", modele=None, sauf=None, **contexte):
    for admin in User.query.filter_by(role="admin", status="active"):
        if admin.id != sauf:
            notifier(admin, categorie, titre, message, lien, modele, **contexte)
