"""Sauvegarde et restauration de la base SQLite et des fichiers prives."""
import re
import secrets
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

from flask import current_app
from flask_migrate import upgrade
from sqlalchemy import text

from ..extensions import db
from ..utils.fichiers import DOSSIERS
from ..utils.temps import maintenant
from ..utils.validation import Invalide

NOM = re.compile(r"^cims_\d{8}_\d{6}(_[a-z-]{1,20})?\.zip$")
INTERNE = re.compile(r"^fichiers/(" + "|".join(DOSSIERS) + r")/([0-9a-f]{32}\.(?:jpg|png|webp|pdf))$")
BASE = "gestion_presences.db"
TABLES = {"user", "employee_profile", "attendance", "absence", "authorization", "leave_request", "alembic_version"}
TAILLE_MAX = 1024 * 1024 * 1024


def _connexion():
    return sqlite3.connect(db.engine.url.database, timeout=15)


def sauvegarder(etiquette=""):
    dossier = current_app.config["DOSSIER_SAUVEGARDES"]
    cible = dossier / f"cims_{maintenant():%Y%m%d_%H%M%S}{'_' + etiquette if etiquette else ''}.zip"
    with tempfile.TemporaryDirectory() as temporaire:
        copie = Path(temporaire) / BASE
        # L'API de copie de SQLite donne une image coherente, meme pendant une ecriture.
        with closing(_connexion()) as source, closing(sqlite3.connect(copie)) as destination:
            source.backup(destination)
        with zipfile.ZipFile(cible, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(copie, BASE)
            for nom in DOSSIERS:
                for fichier in sorted((current_app.config["DOSSIER_PRIVE"] / nom).glob("*")):
                    archive.write(fichier, f"fichiers/{nom}/{fichier.name}")
    return cible


def lister():
    fichiers = [f for f in current_app.config["DOSSIER_SAUVEGARDES"].glob("*.zip") if NOM.match(f.name)]
    return sorted(fichiers, key=lambda f: f.name, reverse=True)


def chemin(nom):
    fichier = current_app.config["DOSSIER_SAUVEGARDES"] / (nom or "")
    if not NOM.match(nom or "") or not fichier.is_file():
        raise Invalide("Sauvegarde introuvable.")
    return fichier


def _controler(base):
    try:
        with closing(sqlite3.connect(base)) as c:
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise Invalide("La base contenue dans l'archive est endommagée.")
            if c.execute("PRAGMA foreign_key_check").fetchone():
                raise Invalide("La base contenue dans l'archive est incohérente.")
            tables = {nom for (nom,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not TABLES <= tables:
                raise Invalide("Cette archive ne provient pas de l'application CIMS.")
            revision = c.execute("SELECT version_num FROM alembic_version").fetchone()
            if not c.execute("SELECT 1 FROM user WHERE role='admin' AND status='active'").fetchone():
                raise Invalide("Cette sauvegarde ne contient aucun administrateur actif.")
    except sqlite3.DatabaseError:
        raise Invalide("La base contenue dans l'archive est illisible.") from None
    connues = Path(current_app.extensions["migrate"].directory) / "versions"
    if not revision or not any(f.name.startswith(revision[0]) for f in connues.glob("*.py")):
        raise Invalide("Cette sauvegarde provient d'une version plus récente de l'application.")


def restaurer(archive):
    """Controle l'archive, sauvegarde l'etat actuel, puis remplace les donnees. Renvoie la copie de securite."""
    with tempfile.TemporaryDirectory() as temporaire:
        copie = Path(temporaire) / BASE
        try:
            with zipfile.ZipFile(archive) as z:
                infos = z.infolist()
                if sum(i.file_size for i in infos) > TAILLE_MAX:
                    raise Invalide("L'archive est trop volumineuse.")
                noms = {i.filename for i in infos}
                if BASE not in noms or any(n != BASE and not INTERNE.match(n) for n in noms):
                    raise Invalide("Cette archive ne provient pas de l'application CIMS.")
                if z.testzip():
                    raise Invalide("L'archive est endommagée.")
                copie.write_bytes(z.read(BASE))
                _controler(copie)
                precedente = sauvegarder("avant-restauration")
                for nom in noms - {BASE}:
                    dossier, fichier = INTERNE.match(nom).groups()
                    cible = current_app.config["DOSSIER_PRIVE"] / dossier / fichier
                    cible.parent.mkdir(parents=True, exist_ok=True)
                    if not cible.exists():
                        cible.write_bytes(z.read(nom))
        except zipfile.BadZipFile:
            raise Invalide("Ce fichier n'est pas une archive de sauvegarde valide.") from None
        db.session.remove()
        db.engine.dispose()
        with closing(sqlite3.connect(copie)) as source, closing(_connexion()) as destination:
            source.backup(destination)
    upgrade()       # une sauvegarde plus ancienne recoit les migrations manquantes
    # Les numeros de compte peuvent avoir change : toutes les sessions sont fermees.
    db.session.execute(text("INSERT INTO application_settings (cle, valeur) VALUES ('epoque_sessions', :v) "
                            "ON CONFLICT(cle) DO UPDATE SET valeur = :v"), {"v": secrets.token_hex(8)})
    db.session.execute(text("UPDATE password_reset_token SET utilise_le = created_at WHERE utilise_le IS NULL"))
    db.session.commit()
    return precedente
