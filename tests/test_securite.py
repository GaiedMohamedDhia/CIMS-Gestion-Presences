"""Permissions, isolation, CSRF, XSS, en-tetes, pages d'erreur et liens."""
import re

import pytest

from cims import create_app
from cims.extensions import db
from cims.models import Absence, Authorization, LeaveRequest, User
from conftest import MDP, client, compte, configuration, image, pdf

X = pytest.mark.exigence
PUBLIQUES = {"static", "commun.verifier", "auth.login", "auth.verifier_connexion", "auth.register", "auth.verifier_email", "auth.activation", "auth.activation_statut", "auth.activation_photo", "auth.activation_quitter", "auth.renvoyer_code", "auth.mot_de_passe_oublie",
             "auth.recuperation_code", "auth.recuperation_mot_de_passe", "auth.reinitialiser", "commun.index"}


def _routes(app):
    for r in app.url_map.iter_rules():
        chemin = re.sub(r"<int:\w+>", "1", r.rule).replace("<format_>", "csv").replace("<geste>", "arrivee").replace("<genre>", "absences")
        chemin = re.sub(r"<[^>]+>", "x", chemin)
        yield r.endpoint, chemin, "POST" if "POST" in r.methods and "GET" not in r.methods else "GET"


@X(33)
def test_chaque_route_protegee(app, visiteur, fatima, admin):
    nb = 0
    for point, chemin, methode in _routes(app):
        if point in PUBLIQUES:
            continue
        nb += 1
        r = visiteur.open(chemin, method=methode)
        assert r.status_code == 401 if chemin.startswith("/api/") else (r.status_code == 302 and "/login" in r.location), chemin
        if point.startswith("admin.") or point in ("api.employees", "api.statistiques_admin"):
            assert fatima.open(chemin, method=methode).status_code == 403, chemin
        if point.startswith("employee.") or point in ("api.jours_ouvrables", "api.statistiques_employe"):
            assert admin.open(chemin, method=methode).status_code == 403, chemin
    assert nb > 105 and User.query.count() == 3


@X(34)
def test_isolation_entre_employes(app, heure, admin, fatima, ali):
    admin.post("/admin/record-absence", data={"employee_id": compte("fatima").id, "date": "2026-03-02", "motif": "Non prévenu"})
    fatima.post("/employee/absences/1/justifier", data={"explication": "Raison personnelle", "fichier": (pdf(), "c.pdf")})
    fatima.post("/employee/authorizations/new", data={"date": "2026-03-04", "heure_debut": "10:00", "heure_fin": "11:00", "motif": "Secret-sortie", "fichier": (image(), "a.png")})
    fatima.post("/employee/leaves/new", data={"type_id": "2", "date_debut": "2026-03-10", "date_fin": "2026-03-11", "motif": "Secret-conge", "fichier": (pdf(), "a.pdf")})
    fatima.post("/profil/avatar", data={"avatar": (image(), "a.png")})
    assert (Absence.query.count(), Authorization.query.count(), LeaveRequest.query.count()) == (1, 1, 1)
    for genre in ("absences", "autorisations", "conges"):
        r = fatima.get(f"/pieces/{genre}/1")
        assert r.status_code == 200
        r.close()
        assert ali.get(f"/pieces/{genre}/1").status_code == 404
    assert ali.get(f"/avatar/{compte('fatima').id}").status_code == 404
    for chemin in ("/employee/absences/1/justifier", "/employee/authorizations/1/cancel", "/employee/leaves/1/cancel"):
        assert ali.post(chemin, data={"explication": "intrusion"}).status_code == 404
    pages = "".join(ali.get("/employee/" + p).text for p in ("dashboard", "absences", "authorizations", "leaves", "presences"))
    assert "Secret" not in pages and "Raison personnelle" not in pages


def test_fichiers_prives_hors_du_dossier_public(app):
    assert "static" not in str(app.config["DOSSIER_PRIVE"])
    for chemin in ("/static/../config.py", "/private_uploads/avatars/x.webp", "/instance/gestion_presences.db", "/.env"):
        assert app.test_client().get(chemin).status_code == 404


@X(35)
def test_csrf(dossier):
    app = create_app(configuration(dossier, WTF_CSRF_ENABLED=True))
    with app.app_context():
        c = client(app)
        assert c.post("/login", data={"email": "admin@test.tn", "password": MDP}).status_code == 400
        jeton = lambda chemin: re.search(r'name="csrf-token" content="([^"]+)"', c.get(chemin).text)[1]  # noqa: E731
        assert c.post("/login", data={"email": "admin@test.tn", "password": MDP, "csrf_token": jeton("/login")}).status_code == 302
        nb = 0
        for point, chemin, methode in _routes(app):
            if methode == "POST" and point not in PUBLIQUES:
                assert c.post(chemin).status_code == 400, chemin
                nb += 1
        assert nb >= 35
        corps, en_tete = {"mode": "presence", "ids": []}, {"X-Requested-With": "fetch"}
        assert "authentique" in c.post("/admin/bulk-attendance", json=corps, headers=en_tete).json["message"]
        r = c.post("/admin/bulk-attendance", json=corps, headers={**en_tete, "X-CSRFToken": jeton("/admin/dashboard")})
        assert "authentique" not in r.json["message"]
        db.session.remove()
        db.engine.dispose()


def test_xss_echappe(admin, fatima):
    mechant = "<img src=x onerror=alert(1)>"
    fatima.post("/profil/modifier", data={"prenom": mechant, "nom": "Zahra", "genre": "Femme"})
    for page in ("/admin/employees", "/admin/presences", "/admin/audit", f"/admin/employee/{compte('fatima').id}", "/admin/bulk-attendance"):
        assert mechant not in admin.get(page).text
    assert mechant not in admin.get("/admin/employees?search=" + mechant).text


def test_en_tetes_et_aucun_script_en_ligne(app, admin):
    r = admin.get("/admin/dashboard")
    assert "script-src 'self'" in r.headers["Content-Security-Policy"] and r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Cache-Control"] == "no-store" and "cims_session" not in r.text
    assert not re.search(r"<script(?![^>]*\bsrc=)|\son\w+=\"|https?://(?!127)", r.text)


def test_limitation_des_essais(dossier):
    app = create_app(configuration(dossier, RATELIMIT_ENABLED=True))
    with app.app_context():
        c = client(app)
        codes = [c.post("/login", data={"email": f"x{n}@test.tn", "password": "x"}).status_code for n in range(17)]
        assert codes[0] == 401 and codes[-1] == 429
        from cims.extensions import limiter
        limiter.reset()
        limiter.enabled = False
        db.session.remove()
        db.engine.dispose()


@X(38)
def test_pages_erreur(dossier, monkeypatch):
    app = create_app(configuration(dossier, PROPAGATE_EXCEPTIONS=False))
    with app.app_context():
        c = client(app, "admin@test.tn")
        r = c.get("/nulle-part")
        assert r.status_code == 404 and "Page introuvable" in r.text and "logo-cims" in r.text
        import cims.admin.employes as module
        monkeypatch.setattr(module, "aujourd_hui", lambda *_: 1 / 0)
        r = c.get("/admin/dashboard")
        assert r.status_code == 500 and "Erreur interne" in r.text and "ZeroDivision" not in r.text and "Traceback" not in r.text
        db.session.remove()
        db.engine.dispose()


def test_liens_et_ressources(heure, admin, fatima, visiteur):
    """Suit tous les liens des pages : aucun ne doit mener a une erreur."""
    total = 0
    for c, depart in ((admin, "/admin/dashboard"), (fatima, "/employee/dashboard"), (visiteur, "/login")):
        file, vus = [depart], set()
        while file:
            u = file.pop()
            cle = re.sub(r"\d+", "N", u)
            if cle in vus:
                continue
            vus.add(cle)
            r = c.get(u)
            assert r.status_code < 400, u
            if r.mimetype == "text/html":
                page = r.text
                file += [x.replace("&amp;", "&") for x in re.findall(r'(?:href|src|data-url|data-calendrier)="(/(?!profil/avatar)[^"#]*)', page)]
                for cible in re.findall(r'<form[^>]*action="(/[^"?]*)', page):
                    c.application.url_map.bind("").match(cible, method="POST" if f'action="{cible}"' in page and c.application.url_map.bind("").test(cible, "POST") else "GET")
            r.close()
        total += len(vus)
    assert total > 90


def test_icones_toutes_presentes(app):
    from pathlib import Path
    racine = Path(app.static_folder).parent
    connues = set(re.findall(r'id="([^"]+)"', (racine / "static/vendor/lucide/icones.svg").read_text(encoding="utf-8")))
    pages = "".join(f.read_text(encoding="utf-8") for f in (racine / "templates").rglob("*.html"))
    assert set(re.findall(r"icone\('([^']+)'", pages)) <= connues
