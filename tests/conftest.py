"""Chaque test recoit une copie d'une base SQLite creee par les vraies migrations."""
import re
import shutil
import sys
from datetime import date, datetime, time, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from flask import g, has_app_context
from flask.testing import FlaskClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cims import create_app                                         # noqa: E402
from cims.extensions import db                                      # noqa: E402
from cims.models import Department, User                            # noqa: E402
from cims.services.comptes import creer_utilisateur                 # noqa: E402
from cims.services.demarrage import initialiser_base                # noqa: E402
from cims.services.reglages import definir                          # noqa: E402
from config import TestingConfig                                    # noqa: E402

MDP = "Correct-Cheval7"
MARDI = date(2026, 3, 3)


def configuration(dossier, **options):
    return type("Essai", (TestingConfig,), {
        "DOSSIER_INSTANCE": dossier / "instance", "DOSSIER_PRIVE": dossier / "prive", "DOSSIER_SAUVEGARDES": dossier / "sauvegardes",
        "SQLALCHEMY_DATABASE_URI": "sqlite:///" + (dossier / "instance" / "gestion_presences.db").as_posix(),
        "MODE_DEMO": False, **options})


@pytest.fixture(scope="session")
def modele(tmp_path_factory):
    dossier = tmp_path_factory.mktemp("modele")
    app = create_app(configuration(dossier))
    with app.app_context():
        initialiser_base()
        si = Department(nom="Systèmes d'information", code="SI")
        db.session.add_all([si, Department(nom="Ressources humaines", code="RH")])
        db.session.flush()
        for prenom, nom, email, role in (("Ada", "Admin", "admin@test.tn", "admin"), ("Fatima", "Zahra", "fatima@test.tn", "employee"),
                                         ("Ali", "Ben Ali", "ali@test.tn", "employee")):
            u = creer_utilisateur({"prenom": prenom, "nom": nom, "email": email, "genre": "Femme", "department_id": str(si.id),
                                   "date_embauche": "2025-01-06"}, role=role, mot_de_passe=MDP)
            u.created_at = datetime(2025, 1, 6)
        definir("derniere_detection", "2026-03-02")
        db.session.commit()
        db.session.remove()
        db.engine.dispose()
    return dossier


@pytest.fixture
def dossier(modele, tmp_path):
    shutil.copytree(modele, tmp_path / "app")
    return tmp_path / "app"


@pytest.fixture
def app(dossier):
    app = create_app(configuration(dossier))
    with app.app_context():
        yield app
        db.session.remove()
        db.engine.dispose()


@pytest.fixture
def heure(monkeypatch):
    """Fixe l'heure du serveur partout dans l'application."""
    def fixer(*instant):
        t = datetime(*instant)
        for nom, module in list(sys.modules.items()):
            if nom.startswith("cims"):
                if hasattr(module, "maintenant"):
                    monkeypatch.setattr(module, "maintenant", lambda: t)
                if hasattr(module, "aujourdhui"):
                    monkeypatch.setattr(module, "aujourdhui", t.date)
        return t
    fixer(2026, 3, 3, 8, 30)
    return fixer


class Navigateur(FlaskClient):
    """Les tests gardent un contexte ouvert : on oublie l'identite memorisee avant chaque requete, comme en vrai."""
    def open(self, *args, **kwargs):
        if has_app_context():
            for cle in list(g):
                g.pop(cle)
        return super().open(*args, **kwargs)


def client(app, email=None, mdp=MDP):
    app.test_client_class = Navigateur
    c = app.test_client()
    if email:
        r = c.post("/login", data={"email": email, "password": mdp})
        assert r.status_code == 302, "connexion refusee"
    return c


@pytest.fixture
def visiteur(app):
    return client(app)


@pytest.fixture
def admin(app):
    return client(app, "admin@test.tn")


@pytest.fixture
def fatima(app):
    return client(app, "fatima@test.tn")


@pytest.fixture
def ali(app):
    return client(app, "ali@test.tn")


def compte(email):
    return User.query.filter_by(email=email + "@test.tn").populate_existing().one()


def message(c, reponse):
    """Texte de la page obtenue apres un formulaire (message affiche compris)."""
    assert reponse.status_code == 302, reponse.status_code
    import html
    return html.unescape(c.get(reponse.location).get_data(as_text=True))


def image(format_="PNG", taille=(300, 200)):
    sortie = BytesIO()
    Image.new("RGB", taille, "#0866A0").save(sortie, format_)
    return BytesIO(sortie.getvalue())


def pdf():
    return BytesIO(b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n")


def code_recu(rang=-1):
    """Code lu dans l'email garde en mode de test ; ailleurs, seule son empreinte existe."""
    from cims.models import EmailLog
    corps = EmailLog.query.filter_by(modele="code").order_by(EmailLog.id).all()[rang].corps
    return re.search(r">(\d{6})</td>", corps)[1]


def lien(html, chemin):
    return re.search(rf"/{chemin}/[\w-]+", html)[0]


def pytest_collection_modifyitems(items):
    """Reporte le numero d'exigence dans le rapport XML."""
    for item in items:
        for marque in item.iter_markers("exigence"):
            item.user_properties.append(("exigence", marque.args[0]))
