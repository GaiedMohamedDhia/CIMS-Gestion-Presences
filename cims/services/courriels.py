"""Envoi des emails, repris de PixelDesk.

- Un code n'apparait que dans le message, jamais dans un journal.
- Un echec n'est jamais masque : sa cause est affichee ou enregistree dans le journal des emails.
- Sans serveur SMTP, un code n'est pas « envoye » : l'erreur est explicite. MAIL_MODE_APERCU=true est un mode de test.
- Rien ne part vers un compte de demonstration ou un domaine fictif.
"""
import re
import smtplib
import ssl
import threading
import time

from flask import current_app, render_template
from flask_mail import Message
from sqlalchemy import event
from sqlalchemy.orm import Session

from ..extensions import db, mail
from ..models import ActivityLog, EmailLog, SignedDocument, User
from ..utils.fichiers import lire_prive
from ..utils.temps import maintenant
from .reglages import reglage

STATUTS_EMAIL = {"envoye": "Envoyé", "en_attente": "En attente", "echec": "Échec", "apercu": "Aperçu (non envoyé)"}
MODELES_SECRETS = {"code", "verification", "reinitialisation", "bienvenue"}
SMTP_ABSENT = "L'envoi d'emails n'est pas configuré : lancez « python app.py configurer-email », puis redémarrez l'application."
MODE_TEST = "Mode de test des emails : rien n'est envoyé."
COMPTE_DEMO = "Compte de démonstration : aucun email réel ne lui est envoyé."
FICTIFS = (".test", ".example", ".invalid", ".localhost", ".local")
EXEMPLES = ("example.com", "example.org", "example.net", "localhost")

CODES = {
    "verification": ("Confirmez votre adresse email",
                     "Voici le code qui confirme votre adresse email et termine la création de votre compte."),
    "connexion": ("Votre code de connexion",
                  "Quelqu'un vient de saisir le bon mot de passe pour votre compte. Ce code termine la connexion."),
    "reinitialisation": ("Réinitialisation de votre mot de passe",
                         "Une réinitialisation de mot de passe a été demandée pour votre compte. Ce code vous permet d'en choisir un nouveau."),
}


class EnvoiError(Exception):
    """L'email n'est pas parti. Le message est destine a l'utilisateur."""


def smtp_actif():
    """Pret a envoyer. Gmail exige des identifiants ; un relais interne peut s'en passer."""
    c = current_app.config
    complet = c["MAIL_SERVER"] and (c["MAIL_USERNAME"] and c["MAIL_PASSWORD"] or c["MAIL_SERVER"] != "smtp.gmail.com")
    return bool(complet) and not c["MAIL_MODE_APERCU"]


def adresse_fictive(adresse):
    domaine = adresse.rpartition("@")[2].lower()
    return domaine.endswith(FICTIFS) or domaine in EXEMPLES


def _motif_sans_envoi(destinataire):
    """Raison de ne pas envoyer, ou une chaine vide si l'email doit vraiment partir."""
    if db.session.query(User.id).filter_by(email=destinataire, is_demo=True).first():
        return COMPTE_DEMO
    if current_app.config["MAIL_MODE_APERCU"]:
        return MODE_TEST
    if adresse_fictive(destinataire):
        return "Adresse fictive : aucun email ne peut y arriver."
    return "" if smtp_actif() else SMTP_ABSENT


def adresse_application():
    """Les liens viennent de la configuration, jamais de l'en-tete Host de la requete."""
    c = current_app.config
    hote = "127.0.0.1" if c["HOTE"] in ("0.0.0.0", "::") else c["HOTE"]
    return c["URL_PUBLIQUE"] or f"http://{hote}:{c['PORT']}"


def _corps(modele, sujet, contexte):
    return render_template(f"emails/{modele}.html", sujet=sujet, adresse=adresse_application(),
                           etablissement=reglage("etablissement_nom"), **contexte)


def envoyer(modele, destinataire, sujet, document=None, **contexte):
    """Prepare un email ; il part juste apres le commit de la transaction en cours."""
    html = _corps(modele, sujet, {**contexte, "document": document})
    raison = _motif_sans_envoi(destinataire)
    ligne = EmailLog(destinataire=destinataire, sujet=sujet, modele=modele, statut="apercu" if raison else "en_attente",
                     erreur=raison, corps="" if not raison and modele in MODELES_SECRETS else html,
                     document_id=document.id if document is not None else None)
    db.session.add(ligne)
    db.session.flush()
    if not raison:
        _programmer(ligne, html)
    return ligne


def envoyer_code(utilisateur, motif, code, differe=False):
    """Envoie le code a l'adresse du compte, jamais ailleurs. Leve EnvoiError si le message n'est pas parti."""
    sujet, introduction = CODES[motif]
    contexte = {"utilisateur": utilisateur, "code": code, "introduction": introduction,
                "minutes": max(1, current_app.config["OTP_VALIDITE"] // 60)}
    raison = _motif_sans_envoi(utilisateur.email)
    if raison and raison not in (COMPTE_DEMO, MODE_TEST):
        raise EnvoiError(raison)
    if raison or differe:
        envoyer("code", utilisateur.email, sujet, **contexte)
        db.session.commit()
        return
    ligne = EmailLog(destinataire=utilisateur.email, sujet=sujet, modele="code", statut="en_attente", corps="")
    db.session.add(ligne)
    html = _corps("code", sujet, contexte)
    db.session.commit()         # aucune transaction ouverte pendant l'echange avec le serveur d'email
    erreur = _livrer(ligne.id, utilisateur.email, sujet, html)
    if erreur:
        raise EnvoiError(erreur)


def verifier_service():
    """Verifie que le serveur accepte nos identifiants, sans rien envoyer (resultat garde trente secondes).

    La recuperation de compte annonce ainsi une panne de la meme facon, que le compte existe ou non.
    """
    if current_app.config["MAIL_MODE_APERCU"]:
        return
    if not smtp_actif():
        raise EnvoiError(SMTP_ABSENT)
    instant, erreur = current_app.extensions.get("etat_smtp", (0, ""))
    if not instant or time.monotonic() - instant > 30:
        erreur = ""
        try:
            with mail.connect():
                pass
        except Exception as cause:  # noqa: BLE001 - toute panne doit etre expliquee
            erreur = expliquer(cause)
            current_app.logger.error("Serveur SMTP indisponible : %s", detail_technique(cause))
        current_app.extensions["etat_smtp"] = (time.monotonic(), erreur)
    if erreur:
        raise EnvoiError(erreur)


def renvoyer(ligne):
    ligne.statut, ligne.erreur = "en_attente", ""
    _programmer(ligne, ligne.corps)


def _programmer(ligne, html):
    db.session.info.setdefault("courriels", []).append((ligne.id, ligne.destinataire, ligne.sujet, html))
    db.session.info["application"] = current_app._get_current_object()


@event.listens_for(Session, "after_commit")
def _apres_commit(session):
    lot = session.info.pop("courriels", None)
    app = session.info.pop("application", None)
    if not lot or app is None:
        return
    fil = threading.Thread(target=_expedier, args=(app, lot), daemon=True)
    fil.start()
    if not app.config["MAIL_EN_ARRIERE_PLAN"]:
        fil.join()


@event.listens_for(Session, "after_rollback")
def _apres_annulation(session):
    session.info.pop("courriels", None)


def _expedier(app, lot):
    with app.app_context():
        for envoi in lot:
            _livrer(*envoi)


def _texte(html):
    """Version texte du message, pour les messageries sans HTML."""
    html = re.sub(r"(?s)<head.*?</head>", "", html)
    html = re.sub(r'(?s)<a href="([^"]+)"[^>]*>(.*?)</a>', r"\2 : \1", html)
    html = re.sub(r"(?i)</(p|h1|tr|div)>|<br>", "\n", html)
    from html import unescape
    lignes = [" ".join(ligne.split()) for ligne in unescape(re.sub(r"<[^>]+>", " ", html)).splitlines()]
    return "\n\n".join(ligne for ligne in lignes if ligne)


def composer(destinataire, sujet, html, document=None):
    message = Message(subject=sujet, recipients=[destinataire], html=html, body=_texte(html))
    with open(current_app.static_folder + "/images/logo-cims-email.png", "rb") as f:
        message.attach("logo-cims.png", "image/png", f.read(), "inline", headers={"Content-ID": "<logo-cims>"})
    if document is not None:
        contenu = lire_prive("documents", document.fichier)
        if contenu is None:     # un email qui annonce une piece absente serait trompeur
            raise FileNotFoundError("piece jointe absente")
        message.attach(f"{document.reference}.pdf", "application/pdf", contenu)
    return message


def _livrer(numero, destinataire, sujet, html):
    """Remet le message au serveur SMTP, note le resultat et renvoie la cause d'un echec."""
    erreur = ""
    ligne = db.session.get(EmailLog, numero)
    document = db.session.get(SignedDocument, ligne.document_id) if ligne is not None and ligne.document_id else None
    try:
        mail.send(composer(destinataire, sujet, html, document))
        current_app.logger.info("Email %s accepte par le serveur SMTP", numero)
    except Exception as cause:  # noqa: BLE001 - toute panne doit finir dans le journal
        erreur = expliquer(cause)
        current_app.logger.error("Email %s non envoye : %s", numero, detail_technique(cause))
    if ligne is not None:
        ligne.statut = "echec" if erreur else "envoye"
        ligne.erreur, ligne.sent_at = erreur, None if erreur else maintenant()
        db.session.add(ActivityLog(acteur="Système", action="email", resultat="echec" if erreur else "succes",
                                   detail=f"{'Échec de l’envoi' if erreur else 'Email envoyé'} : « {sujet} » à {destinataire}"[:400]))
        db.session.commit()
    return erreur


def expliquer(cause):
    if isinstance(cause, smtplib.SMTPAuthenticationError):
        return "Le serveur d'email refuse l'identifiant ou le mot de passe. Avec Gmail, il faut un mot de passe d'application de 16 caractères."
    if isinstance(cause, smtplib.SMTPRecipientsRefused):
        return "Le serveur d'email refuse l'adresse du destinataire."
    if isinstance(cause, smtplib.SMTPSenderRefused):
        return "Le serveur d'email refuse l'adresse de l'expéditeur."
    if isinstance(cause, smtplib.SMTPDataError):
        return "Le serveur d'email a refusé le message : limite d'envoi atteinte ou contenu rejeté."
    if isinstance(cause, ssl.SSLError):
        return "La connexion sécurisée au serveur d'email a échoué."
    if isinstance(cause, FileNotFoundError):
        return "La pièce jointe est introuvable : l'email n'a pas été envoyé."
    if isinstance(cause, TimeoutError):
        return "Le serveur d'email ne répond pas dans le délai prévu."
    if isinstance(cause, (OSError, smtplib.SMTPException)):
        return "Le serveur d'email est injoignable. Vérifiez la connexion Internet, l'hôte et le port."
    return f"Envoi impossible ({type(cause).__name__})."


def detail_technique(cause):
    """Reponse du serveur pour le journal technique, adresses masquees et sans secret."""
    if isinstance(cause, smtplib.SMTPRecipientsRefused):
        texte = " ".join(f"{code} {reponse!r}" for code, reponse in cause.recipients.values())
    elif isinstance(cause, smtplib.SMTPResponseException):
        reponse = cause.smtp_error
        texte = f"{cause.smtp_code} {reponse.decode('utf-8', 'replace') if isinstance(reponse, bytes) else reponse}"
    else:
        texte = str(cause)
    texte = re.sub(r"[^\s@<>'\"]+@[^\s@<>'\"]+", "<adresse>", " ".join(texte.split()))
    return f"{type(cause).__name__} : {texte}"[:400]
