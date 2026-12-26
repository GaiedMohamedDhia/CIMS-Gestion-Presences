"""Configuration de l'application. Tout ce qui est secret vient du fichier .env."""
import os
import secrets
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

RACINE = Path(__file__).resolve().parent
load_dotenv(RACINE / ".env")


def booleen(nom, defaut=False):
    valeur = os.getenv(nom)
    if valeur is None or not valeur.strip():
        return defaut
    return valeur.strip().lower() in {"1", "true", "yes", "oui", "on"}


def entier(nom, defaut):
    try:
        return int(os.getenv(nom, "").strip() or defaut)
    except ValueError:
        return defaut


def cle_locale():
    """Cle secrete generee au premier lancement local et gardee hors du code."""
    fichier = RACINE / "instance" / "cle_secrete"
    if not fichier.exists():
        fichier.parent.mkdir(exist_ok=True)
        fichier.write_text(secrets.token_hex(32), encoding="ascii")
    return fichier.read_text(encoding="ascii").strip()


class Config:
    ENVIRONNEMENT = "development"
    TESTING = False
    DEBUG = False
    SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
    HOTE = os.getenv("HOST", "127.0.0.1")
    PORT = entier("PORT", 5000)

    DOSSIER_INSTANCE = RACINE / "instance"
    SQLALCHEMY_DATABASE_URI = "sqlite:///" + (RACINE / "instance" / "gestion_presences.db").as_posix()
    DOSSIER_PRIVE = RACINE / "private_uploads"
    DOSSIER_SAUVEGARDES = RACINE / "backups"

    FUSEAU = "Africa/Tunis"
    MAX_CONTENT_LENGTH = 64 * 1024 * 1024      # plafond general (restauration d'archive)
    TAILLE_MAX_FICHIER = 5 * 1024 * 1024       # avatars, justificatifs, imports
    MAX_FORM_MEMORY_SIZE = 2 * 1024 * 1024

    SESSION_COOKIE_NAME = "cims_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=entier("SESSION_MINUTES", 60))
    REMEMBER_COOKIE_NAME = "cims_souvenir"
    REMEMBER_COOKIE_DURATION = timedelta(days=14)
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = False
    WTF_CSRF_TIME_LIMIT = None                 # le jeton expire avec la session

    RATELIMIT_STORAGE_URI = "memory://"
    RATELIMIT_HEADERS_ENABLED = False

    # Meme configuration que PixelDesk. MAIL_MODE_APERCU=true est un mode de test explicite : rien n'est envoye.
    MAIL_SERVER = os.getenv("MAIL_SERVER", "").strip()
    MAIL_PORT = entier("MAIL_PORT", 587)
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "").strip() or None
    MAIL_PASSWORD = "".join(os.getenv("MAIL_PASSWORD", "").split()) or None   # Gmail l'affiche avec des espaces
    MAIL_USE_TLS = booleen("MAIL_USE_TLS", True)
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "").strip() or (f"CIMS <{MAIL_USERNAME}>" if MAIL_USERNAME else None)
    MAIL_MODE_APERCU = booleen("MAIL_MODE_APERCU", False)
    MAIL_EN_ARRIERE_PLAN = True
    OTP_LONGUEUR = 6
    OTP_VALIDITE = entier("OTP_VALIDITE_SECONDES", 600)
    OTP_ESSAIS_MAX = entier("OTP_ESSAIS_MAX", 5)
    OTP_DELAI_RENVOI = entier("OTP_DELAI_RENVOI_SECONDES", 60)
    OTP_LIMITE_HORAIRE = entier("OTP_LIMITE_HORAIRE", 10)
    # Certificat de signature numerique de l'etablissement, facultatif. Sans lui, CIMS utilise un certificat interne.
    SIGNATURE_P12 = os.getenv("SIGNATURE_P12", "").strip()
    SIGNATURE_P12_MOT_DE_PASSE = os.getenv("SIGNATURE_P12_MOT_DE_PASSE", "")
    URL_PUBLIQUE = os.getenv("URL_PUBLIQUE", "").strip().rstrip("/")

    MODE_DEMO = False
    PLANIFICATEUR = True

    @classmethod
    def verifier(cls):
        """Points a controler avant de demarrer (surcharge en production)."""


class DevelopmentConfig(Config):
    DEBUG = booleen("FLASK_DEBUG", False)
    MODE_DEMO = booleen("DEMO_MODE", True)
    SECRET_KEY = Config.SECRET_KEY or None

    @classmethod
    def verifier(cls):
        if not cls.SECRET_KEY:
            cls.SECRET_KEY = cle_locale()


class ProductionConfig(Config):
    ENVIRONNEMENT = "production"
    SESSION_COOKIE_SECURE = booleen("COOKIES_HTTPS", True)
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE

    @classmethod
    def verifier(cls):
        if len(cls.SECRET_KEY or "") < 32:
            raise RuntimeError("Production : definissez SECRET_KEY (32 caracteres au minimum) dans .env.")


class TestingConfig(Config):
    ENVIRONNEMENT = "testing"
    TESTING = True
    SECRET_KEY = "cle-utilisee-uniquement-par-les-tests-automatiques"
    RATELIMIT_ENABLED = False
    WTF_CSRF_ENABLED = False
    MAIL_SERVER = ""
    SIGNATURE_P12 = ""
    MAIL_MODE_APERCU = True
    MAIL_USERNAME = MAIL_PASSWORD = None       # jamais les identifiants du .env pendant les tests
    MAIL_DEFAULT_SENDER = "cims@test.tn"
    MAIL_EN_ARRIERE_PLAN = False
    MODE_DEMO = True
    PLANIFICATEUR = False


CONFIGURATIONS = {"development": DevelopmentConfig, "production": ProductionConfig, "testing": TestingConfig}


def configuration_active():
    return CONFIGURATIONS.get(os.getenv("APP_ENV", "development").strip().lower(), DevelopmentConfig)
