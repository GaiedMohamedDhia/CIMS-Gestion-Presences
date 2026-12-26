"""Liens temporaires a usage unique. La base ne contient que leur empreinte."""
import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import update

from ..extensions import db
from ..models import PasswordResetToken
from ..utils.temps import maintenant


def _empreinte(jeton):
    return hashlib.sha256(jeton.encode()).hexdigest()


def creer_jeton(utilisateur, usage, minutes):
    PasswordResetToken.query.filter_by(user_id=utilisateur.id, usage=usage, utilise_le=None).delete()
    jeton = secrets.token_urlsafe(32)
    db.session.add(PasswordResetToken(user_id=utilisateur.id, usage=usage, empreinte=_empreinte(jeton),
                                      expire_le=maintenant() + timedelta(minutes=minutes)))
    return jeton


def trouver_jeton(jeton, usage):
    ligne = PasswordResetToken.query.filter_by(empreinte=_empreinte(jeton), usage=usage, utilise_le=None).first()
    return ligne if ligne and ligne.expire_le > maintenant() else None


def consommer_jeton(ligne):
    """Vrai pour le premier appel seulement, meme si deux requetes arrivent ensemble."""
    resultat = db.session.execute(update(PasswordResetToken).where(
        PasswordResetToken.id == ligne.id, PasswordResetToken.utilise_le.is_(None)).values(utilise_le=maintenant()))
    return resultat.rowcount == 1
