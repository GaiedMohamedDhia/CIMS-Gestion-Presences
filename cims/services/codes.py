"""Codes a six chiffres envoyes par email : emission, envoi et verification.

Meme fonctionnement que PixelDesk : code a usage unique et de courte duree, essais et renvois limites,
empreinte seule en base. Un envoi en echec supprime le code et la cause est affichee.
"""
import secrets
from datetime import timedelta

from flask import current_app
from sqlalchemy import update
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import OtpCode
from ..utils.temps import maintenant
from .courriels import EnvoiError, envoyer, envoyer_code
from .journal import journaliser

VERIFICATION, CONNEXION, REINITIALISATION = "verification", "connexion", "reinitialisation"
MOTIFS = {VERIFICATION: "vérification de l'adresse", CONNEXION: "connexion", REINITIALISATION: "mot de passe"}


class CodeRefuse(Exception):
    """Code incorrect, expire, ou demande trop frequente. Le message est destine a l'utilisateur."""


def _tirer_code():
    return "".join(str(secrets.randbelow(10)) for _ in range(current_app.config["OTP_LONGUEUR"]))


def _dernier(utilisateur, motif):
    return OtpCode.query.filter_by(user_id=utilisateur.id, motif=motif).order_by(OtpCode.id.desc()).first()


def code_en_attente(utilisateur, motif):
    ligne = _dernier(utilisateur, motif)
    return bool(ligne and not ligne.invalide and ligne.consomme_le is None and ligne.expire_le > maintenant()
                and ligne.essais < current_app.config["OTP_ESSAIS_MAX"])


def secondes_avant_renvoi(utilisateur, motif):
    ligne = _dernier(utilisateur, motif)
    if ligne is None:
        return 0
    return max(0, int(current_app.config["OTP_DELAI_RENVOI"] - (maintenant() - ligne.created_at).total_seconds()))


def annuler_codes(utilisateur, motif=None):
    requete = OtpCode.query.filter_by(user_id=utilisateur.id, invalide=False, consomme_le=None)
    (requete.filter_by(motif=motif) if motif else requete).update({"invalide": True})


def demander(utilisateur, motif, en_arriere_plan=False):
    """Emet un code et l'envoie. Leve CodeRefuse (trop frequent) ou EnvoiError (email non parti)."""
    c = current_app.config
    reste = secondes_avant_renvoi(utilisateur, motif)
    if reste > 0:
        raise CodeRefuse(f"Un code vient d'être envoyé. Patientez {reste} seconde(s) avant d'en demander un nouveau.")
    if OtpCode.query.filter(OtpCode.user_id == utilisateur.id,
                            OtpCode.created_at >= maintenant() - timedelta(hours=1)).count() >= c["OTP_LIMITE_HORAIRE"]:
        journaliser("code", f"Trop de codes demandés ({MOTIFS[motif]})", succes=False, acteur=utilisateur)
        db.session.commit()
        raise CodeRefuse("Trop de codes demandés pour ce compte dans la dernière heure. Patientez avant de réessayer.")
    OtpCode.query.filter(OtpCode.created_at < maintenant() - timedelta(days=1)).delete()
    annuler_codes(utilisateur, motif)
    clair = _tirer_code()
    ligne = OtpCode(user_id=utilisateur.id, motif=motif, empreinte=generate_password_hash(clair), created_at=maintenant(),
                    expire_le=maintenant() + timedelta(seconds=c["OTP_VALIDITE"]))
    db.session.add(ligne)
    db.session.commit()
    try:
        # La recuperation part apres la reponse : sa duree ne doit pas reveler que le compte existe.
        if en_arriere_plan:
            envoyer_code(utilisateur, motif, clair, differe=True)
        else:
            envoyer_code(utilisateur, motif, clair)
    except EnvoiError:
        db.session.delete(ligne)
        journaliser("code", f"Code non envoyé ({MOTIFS[motif]})", succes=False, acteur=utilisateur)
        db.session.commit()
        raise
    journaliser("code", f"Code préparé ({MOTIFS[motif]})", acteur=utilisateur)
    db.session.commit()


def valider(utilisateur, motif, saisi):
    """Verifie un code et le consomme. Leve CodeRefuse sinon."""
    try:
        _verifier(utilisateur, motif, "".join((saisi or "").split()))
    except CodeRefuse:
        journaliser("code", f"Code refusé ({MOTIFS[motif]})", succes=False, acteur=utilisateur)
        db.session.commit()
        raise
    journaliser("code", f"Code validé ({MOTIFS[motif]})", acteur=utilisateur)
    db.session.commit()


def _verifier(utilisateur, motif, saisi):
    c = current_app.config
    ligne = OtpCode.query.filter_by(user_id=utilisateur.id, motif=motif, consomme_le=None, invalide=False)\
        .order_by(OtpCode.id.desc()).first()
    if ligne is None:
        raise CodeRefuse("Aucun code en attente. Demandez un nouvel envoi.")
    if ligne.expire_le <= maintenant():
        ligne.invalide = True
        raise CodeRefuse("Ce code a expiré. Demandez un nouvel envoi.")
    # L'essai est compte avant la comparaison, en une seule operation : des requetes simultanees ne contournent pas la limite.
    compte = db.session.execute(update(OtpCode).where(
        OtpCode.id == ligne.id, OtpCode.essais < c["OTP_ESSAIS_MAX"]).values(essais=OtpCode.essais + 1)).rowcount
    db.session.commit()
    if not compte:
        raise CodeRefuse("Trop d'essais sur ce code. Demandez un nouvel envoi.")
    restants = c["OTP_ESSAIS_MAX"] - ligne.essais
    if not (saisi.isascii() and saisi.isdigit() and len(saisi) == c["OTP_LONGUEUR"]
            and check_password_hash(ligne.empreinte, saisi)):
        if restants <= 0:
            ligne.invalide = True
            raise CodeRefuse("Code incorrect. Trop d'essais : demandez un nouvel envoi.")
        raise CodeRefuse(f"Code incorrect. Il vous reste {restants} essai(s).")
    if not db.session.execute(update(OtpCode).where(OtpCode.id == ligne.id, OtpCode.consomme_le.is_(None))
                              .values(consomme_le=maintenant())).rowcount:
        raise CodeRefuse("Ce code a déjà servi. Demandez un nouvel envoi.")


def adresse_masquee(utilisateur):
    """marie.dupont@exemple.tn devient ma********nt@exemple.tn."""
    local, _, domaine = utilisateur.email.partition("@")
    visible = local[:1] + "*" * max(1, len(local) - 1) if len(local) <= 4 else f"{local[:2]}{'*' * (len(local) - 4)}{local[-2:]}"
    return f"{visible}@{domaine}"


def alerter(utilisateur, evenement):
    """Previent le titulaire d'un changement sensible. Un echec est journalise sans bloquer l'action."""
    envoyer("alerte", utilisateur.email, "Alerte de sécurité", utilisateur=utilisateur, evenement=evenement)
