"""Extensions Flask, creees une seule fois et rattachees dans create_app()."""
import smtplib
import ssl

from flask import request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import LoginManager
from flask_mail import Connection, Mail
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect
from sqlalchemy import MetaData, event
from sqlalchemy.engine import Engine
import sqlite3

DELAI_SMTP = 20

conventions = {
    "ix": "ix_%(column_0_label)s", "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s", "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
}


class ConnexionAvecDelai(Connection):
    """Flask-Mail attend indefiniment un serveur muet : on borne l'attente."""

    def configure_host(self):
        if self.mail.use_ssl:
            hote = smtplib.SMTP_SSL(self.mail.server, self.mail.port, timeout=DELAI_SMTP, context=ssl.create_default_context())
        else:
            hote = smtplib.SMTP(self.mail.server, self.mail.port, timeout=DELAI_SMTP)
        if self.mail.use_tls:
            hote.starttls(context=ssl.create_default_context())
        if self.mail.username and self.mail.password:
            hote.login(self.mail.username, self.mail.password)
        return hote


db = SQLAlchemy(metadata=MetaData(naming_convention=conventions))
migrate = Migrate(render_as_batch=True)
login_manager = LoginManager()
csrf = CSRFProtect()
limiter = Limiter(key_func=get_remote_address, default_limits=[])
mail = Mail()


@event.listens_for(Engine, "connect")
def activer_cles_etrangeres(connexion, _):
    if isinstance(connexion, sqlite3.Connection):
        curseur = connexion.cursor()
        curseur.execute("PRAGMA foreign_keys=ON")
        curseur.execute("PRAGMA busy_timeout=8000")
        curseur.close()


@event.listens_for(Engine, "savepoint")
def ouvrir_transaction(connexion, _):
    """Sans BEGIN prealable, SQLite valide tout a la fin du point de reprise : un retour arriere serait perdu."""
    brute = connexion.connection.dbapi_connection
    if isinstance(brute, sqlite3.Connection) and not brute.in_transaction:
        connexion.exec_driver_sql("BEGIN IMMEDIATE")


def attend_json():
    """Vrai pour les appels JavaScript, qui veulent une reponse JSON et non une page."""
    return request.path.startswith("/api/") or request.headers.get("X-Requested-With") == "fetch"
