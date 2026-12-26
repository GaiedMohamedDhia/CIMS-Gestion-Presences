"""Configuration du compte expediteur, sur le modele de la commande configurer_gmail de PixelDesk.

Le mot de passe n'est ni affiche ni journalise. Rien n'est enregistre si le serveur refuse la connexion.
"""
import getpass
import os
import sys
from pathlib import Path

from dotenv import dotenv_values
from flask import current_app

from config import RACINE
from ..extensions import mail
from .courriels import SMTP_ABSENT, adresse_fictive, composer, detail_technique, expliquer, smtp_actif

CORRESPONDANCE = {"MAIL_SERVER": "EMAIL_HOST", "MAIL_PORT": "EMAIL_PORT", "MAIL_USE_TLS": "EMAIL_USE_TLS",
                  "MAIL_USERNAME": "EMAIL_HOST_USER", "MAIL_PASSWORD": "EMAIL_HOST_PASSWORD"}


def ecrire_env(chemin, valeurs):
    """Remplace ou ajoute des cles sans toucher aux autres lignes."""
    modele = chemin if chemin.exists() else chemin.with_name(".env.example")
    lignes = modele.read_text(encoding="utf-8-sig").splitlines() if modele.exists() else []
    restantes = dict(valeurs)
    for i, ligne in enumerate(lignes):
        cle = ligne.split("=", 1)[0].strip()
        if "=" in ligne and cle in valeurs:
            lignes[i] = f"{cle}={valeurs[cle]}"
            restantes.pop(cle, None)
    lignes += [f"{cle}={valeur}" for cle, valeur in restantes.items()]
    provisoire = chemin.with_name(chemin.name + ".tmp")
    provisoire.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    os.replace(provisoire, chemin)


def _saisir():
    print("Ce compte Gmail sert uniquement d'expediteur.\n"
          "Mot de passe d'application : https://myaccount.google.com/apppasswords")
    return {"MAIL_SERVER": "smtp.gmail.com", "MAIL_PORT": "587", "MAIL_USE_TLS": "true", "MAIL_USERNAME": input("Adresse Gmail : ").strip(),
            "MAIL_PASSWORD": getpass.getpass("Mot de passe d'application (saisie masquee) : ")}


def _reprendre(chemin):
    fichier = Path(chemin)
    fichier = fichier / ".env" if fichier.is_dir() else fichier
    if not fichier.is_file():
        sys.exit(f"Fichier introuvable : {fichier}")
    source = dotenv_values(fichier, encoding="utf-8-sig")
    return {cle: (source.get(ancien) or "").strip() for cle, ancien in CORRESPONDANCE.items()}


def configurer(app, chemin=None):
    valeurs = _reprendre(chemin) if chemin else _saisir()
    valeurs["MAIL_PASSWORD"] = "".join(valeurs["MAIL_PASSWORD"].split())
    if "@" not in valeurs["MAIL_USERNAME"] or not valeurs["MAIL_PASSWORD"] or not valeurs["MAIL_SERVER"]:
        sys.exit("Adresse, mot de passe ou serveur manquant. Rien n'a ete enregistre.")
    if valeurs["MAIL_SERVER"] == "smtp.gmail.com" and (len(valeurs["MAIL_PASSWORD"]) != 16 or not valeurs["MAIL_PASSWORD"].isalnum()):
        sys.exit("Un mot de passe d'application Gmail compte 16 caracteres. Rien n'a ete enregistre.")
    app.config.update(MAIL_SERVER=valeurs["MAIL_SERVER"], MAIL_PORT=int(valeurs["MAIL_PORT"] or 587), MAIL_USERNAME=valeurs["MAIL_USERNAME"],
                      MAIL_PASSWORD=valeurs["MAIL_PASSWORD"], MAIL_USE_TLS=valeurs["MAIL_USE_TLS"].lower() in ("true", "1", "oui", "yes", "on"))
    mail.init_app(app)
    with app.app_context():
        try:
            with mail.connect():
                pass
        except Exception as cause:  # noqa: BLE001 - la cause est affichee
            sys.exit(f"{expliquer(cause)}\nDetail : {detail_technique(cause)}\nRien n'a ete enregistre.")
    ecrire_env(RACINE / ".env", {**valeurs, "MAIL_MODE_APERCU": "false"})
    print("Le serveur accepte ce compte. Configuration enregistree dans .env.\nRedemarrez l'application pour l'appliquer.")


def tester(adresse):
    if current_app.config["MAIL_MODE_APERCU"]:
        sys.exit("MAIL_MODE_APERCU=true : aucun envoi reel. Mettez false dans .env.")
    if not smtp_actif():
        sys.exit(SMTP_ABSENT)
    if adresse_fictive(adresse):
        sys.exit("Cette adresse est fictive, rien ne peut y arriver.")
    try:
        mail.send(composer(adresse, "Essai d'envoi CIMS", "<p>Ce message confirme que l'application CIMS sait envoyer des emails.</p>"))
    except Exception as cause:  # noqa: BLE001 - la cause est affichee
        sys.exit(f"{expliquer(cause)}\nDetail : {detail_technique(cause)}")
    print("Message accepte par le serveur. Verifiez la boite de reception et les indesirables.")
