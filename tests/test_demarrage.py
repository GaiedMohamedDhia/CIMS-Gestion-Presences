"""Demarrage : un seul serveur par port, pages figees au lancement, erreurs conservees."""
import importlib.util
import socket
from pathlib import Path

from cims.services.demarrage import journal_fichier, precharger_gabarits

RACINE = Path(__file__).resolve().parent.parent


def _lanceur():
    spec = importlib.util.spec_from_file_location("lanceur", RACINE / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_un_seul_serveur_par_port():
    lanceur = _lanceur()
    ancien = socket.socket()
    ancien.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)        # comme les versions precedentes
    ancien.bind(("127.0.0.1", 0))
    ancien.listen()
    port = ancien.getsockname()[1]
    assert lanceur.reserver_port("127.0.0.1", port) is None
    ancien.close()
    prise = lanceur.reserver_port("127.0.0.1", port)
    assert prise is not None and lanceur.reserver_port("127.0.0.1", port) is None
    prise.close()


def test_pages_lues_au_demarrage(app):
    precharger_gabarits(app)
    charges = {cle[1] for cle in app.jinja_env.cache.keys()}
    assert {"base.html", "admin/dashboard.html", "auth/login.html"} <= charges


def test_erreur_gardee_dans_un_fichier(app, tmp_path):
    ancien, app.config["DOSSIER_INSTANCE"] = app.config["DOSSIER_INSTANCE"], tmp_path
    avant = list(app.logger.handlers)
    try:
        journal_fichier(app)
        app.logger.error("panne d'essai")
        assert "panne d'essai" in (tmp_path / "journal" / "cims.log").read_text(encoding="utf-8")
    finally:
        app.config["DOSSIER_INSTANCE"] = ancien
        for h in set(app.logger.handlers) - set(avant):
            h.close()
            app.logger.removeHandler(h)
