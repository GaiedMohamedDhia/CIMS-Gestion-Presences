"""Connexion, inscription, profil, photo et mots de passe."""
import re

import pytest

from cims import create_app
from cims.extensions import db
from cims.models import ActivityLog, EmailLog, Notification, OtpCode, User
from cims.services.demarrage import initialiser_base
from conftest import MDP, client, code_recu, compte, configuration, image, message

X = pytest.mark.exigence
NOUVEAU = "Autre-Bateau42"
INSCRIPTION = {"prenom": "Nadia", "nom": "Test", "email": "Nadia@Test.tn", "telephone": "+216 20 000 000", "genre": "Femme",
               "department_id": "1", "password": NOUVEAU, "confirm_password": NOUVEAU}


@X(1)
def test_base_creee_automatiquement(tmp_path):
    app = create_app(configuration(tmp_path))
    assert not (tmp_path / "instance" / "gestion_presences.db").exists()
    with app.app_context():
        initialiser_base()
        assert (tmp_path / "instance" / "gestion_presences.db").is_file()
        assert db.session.execute(db.text("PRAGMA foreign_keys")).scalar() == 1
        tables = set(db.inspect(db.engine).get_table_names())
        assert {"user", "employee_profile", "department", "attendance", "absence", "authorization", "leave_request", "notification",
                "activity_log", "work_schedule", "holiday", "email_log", "otp_code", "password_reset_token", "application_settings"} <= tables
        db.engine.dispose()


@X(1)
def test_redemarrage_conserve_les_donnees(app, dossier):
    compte("ali").telephone = "71 111 111"
    db.session.commit()
    db.session.remove()
    autre = create_app(configuration(dossier))
    with autre.app_context():
        initialiser_base()
        assert User.query.count() == 3
        assert compte("ali").telephone == "71 111 111"
        db.engine.dispose()


@X(1)
def test_demonstration_seulement_en_developpement(tmp_path):
    app = create_app(configuration(tmp_path, MODE_DEMO=True))
    with app.app_context():
        initialiser_base()
        assert {u.email for u in User.query} >= {"admin@cims.tn", "fatima@cims.tn", "ali@cims.tn", "leila@cims.tn"}
        assert client(app).post("/login", data={"email": "admin@cims.tn", "password": "admin123"}).status_code == 302
        app.config["MODE_DEMO"] = False
        r = client(app).post("/login", data={"email": "admin@cims.tn", "password": "admin123"})
        assert r.status_code == 401 and "désactivés" in r.text
        db.engine.dispose()


def test_production_exige_une_cle_et_ignore_la_demo(monkeypatch):
    from config import ProductionConfig
    assert ProductionConfig.MODE_DEMO is False and ProductionConfig.SESSION_COOKIE_SECURE is True
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "")
    with pytest.raises(RuntimeError):
        create_app(ProductionConfig)


@X(2)
def test_connexion_admin(visiteur):
    r = visiteur.post("/login", data={"email": " ADMIN@test.tn ", "password": MDP})
    assert r.location == "/admin/dashboard"
    assert "Bienvenue Ada" in visiteur.get(r.location).text


@X(3)
def test_connexion_employe(visiteur):
    r = visiteur.post("/login", data={"email": "fatima@test.tn", "password": MDP})
    assert r.location == "/employee/dashboard" and visiteur.get(r.location).status_code == 200


@pytest.mark.parametrize("email,mdp", [("admin@test.tn", "faux"), ("inconnu@test.tn", MDP), ("", ""), ("' OR 1=1 --", "x")])
def test_connexion_refusee(visiteur, email, mdp):
    r = visiteur.post("/login", data={"email": email, "password": mdp})
    assert r.status_code == 401 and visiteur.get("/admin/dashboard").status_code == 302


def test_compte_bloque_apres_cinq_echecs(app, heure):
    c = client(app)
    for _ in range(5):
        r = c.post("/login", data={"email": "ali@test.tn", "password": "faux"})
    assert "bloqué" in r.text
    assert c.post("/login", data={"email": "ali@test.tn", "password": MDP}).status_code == 401
    heure(2026, 3, 3, 8, 46)
    assert c.post("/login", data={"email": "ali@test.tn", "password": MDP}).status_code == 302


def test_souvenir_et_redirection_interne(visiteur):
    r = visiteur.post("/login?next=/profil", data={"email": "ali@test.tn", "password": MDP, "remember": "1"})
    assert r.location == "/profil"
    assert any("cims_souvenir" in c and "HttpOnly" in c for c in r.headers.getlist("Set-Cookie"))


@pytest.mark.parametrize("suite", ["https://exemple.com", "//exemple.com", "/\\exemple.com", "javascript:alert(1)"])
def test_redirection_externe_refusee(app, suite):
    r = client(app).post("/login", query_string={"next": suite}, data={"email": "ali@test.tn", "password": MDP})
    assert r.location == "/employee/dashboard"


@X(4)
def test_deconnexion(fatima):
    assert fatima.get("/logout").status_code == 405
    assert fatima.post("/logout").location == "/login"
    assert fatima.get("/employee/dashboard").status_code == 302


@X(5)
def test_inscription_complete(app, visiteur):
    """Inscription, code recu par email, puis attente de l'administrateur."""
    r = visiteur.post("/register", data={**INSCRIPTION, "role": "admin", "status": "active", "avatar": (image(), "moi.png")})
    assert r.location == "/verify-email" and "Confirmez votre adresse" in visiteur.get(r.location).text
    u = compte("nadia")
    assert (u.role, u.status, u.email_verified) == ("employee", "pending", False) and u.avatar
    assert EmailLog.query.filter_by(modele="code").one().destinataire == "nadia@test.tn"
    assert visiteur.get("/employee/dashboard").status_code == 302, "aucun acces avant le code"
    faux = "000000" if code_recu() != "000000" else "111111"
    assert "Il vous reste 4 essai" in visiteur.post("/verify-email", data={"code": faux}).text
    r = visiteur.post("/verify-email", data={"code": code_recu()})
    page = visiteur.get(r.location).text
    assert r.location == "/activation" and "attend l’activation" in page and "Vérifier le statut" in page and "/activation/photo" in page
    u = compte("nadia")
    assert (u.role, u.status, u.email_verified) == ("employee", "pending", True), "le code n'active jamais le compte"
    for chemin in ("/employee/dashboard", "/profil", "/api/notifications"):
        assert visiteur.get(chemin).status_code in (302, 401), "aucun acces sans l'accord de l'administrateur"
    photo = visiteur.get("/activation/photo")
    assert photo.status_code == 200 and client(app).get("/activation/photo").status_code == 404
    photo.close()


def _demande(app, **champs):
    c = client(app)
    c.post("/register", data={**INSCRIPTION, **champs})
    c.post("/verify-email", data={"code": code_recu()})
    return c


@X(5)
def test_demande_signalee_puis_acceptee(app, admin):
    c = client(app)
    c.post("/register", data=INSCRIPTION)
    assert admin.get("/api/notifications").json["activations"] == 0, "rien a traiter avant la confirmation de l'adresse"
    refus = admin.post(f"/admin/activations/{compte('nadia').id}/accepter")
    assert "pas encore confirmé" in message(admin, refus) and compte("nadia").status == "pending"
    c.post("/verify-email", data={"code": code_recu()})
    u = compte("nadia")
    lien = f"/admin/activations?demande={u.id}"
    n = Notification.query.filter_by(user_id=compte("admin").id, titre="Nouvelle demande d'activation").one()
    e = EmailLog.query.filter_by(modele="compte_nouveau", destinataire="admin@test.tn").one()
    assert n.lien == lien and lien in e.corps and "+216 20 000 000" in e.corps
    assert admin.get("/api/notifications").json["activations"] == 1
    assert 'data-nb="activations">1<' in admin.get("/admin/dashboard").text and "1 demande d’activation" in admin.get("/admin/dashboard").text
    page = admin.get(lien).text
    for attendu in ("Nadia Test", "nadia@test.tn", "+216 20 000 000", "Vérifié", "Consulter le profil", "Accepter le compte", "Refuser le compte"):
        assert attendu in page
    assert "Accepter le compte" in admin.get(f"/admin/employee/{u.id}").text
    assert c.get("/activation/statut").json["etat"] == "attente"
    assert "est activé" in message(admin, admin.post(f"/admin/activations/{u.id}/accepter"))
    assert compte("nadia").status == "active" and c.get("/activation/statut").json["etat"] == "acceptee"
    assert "Votre compte est activé" in c.get("/activation").text and c.get("/employee/dashboard").status_code == 302
    e = EmailLog.query.filter_by(destinataire="nadia@test.tn", modele="compte_active").one()
    assert "Votre compte CIMS a été activé par l’administrateur. Vous pouvez maintenant accéder à votre espace personnel." in e.corps
    a = ActivityLog.query.filter_by(action="activation").one()
    assert a.acteur.startswith("Ada Admin") and "accepté : Nadia Test" in a.detail and a.created_at
    assert "déjà été traitée" in message(admin, admin.post(f"/admin/activations/{u.id}/refuser", data={"motif": "Trop tard"}))
    assert client(app, "nadia@test.tn", NOUVEAU).get("/employee/dashboard").status_code == 200
    assert admin.get("/api/notifications").json["activations"] == 0


@X(5)
def test_demande_refusee_avec_motif(app, admin):
    c, u = _demande(app), compte("nadia")
    for motif in ("", "non", "x" * 251):
        admin.post(f"/admin/activations/{u.id}/refuser", data={"motif": motif})
    assert compte("nadia").status == "pending", "le motif est obligatoire"
    assert "motif" in message(admin, admin.post(f"/admin/employee/{u.id}/statut", data={"statut": "disabled"})), "aucun refus sans motif"
    admin.post(f"/admin/activations/{u.id}/refuser", data={"motif": "Personne inconnue <b>"})
    u = compte("nadia")
    assert (u.status, u.demande_refusee, u.libelle_statut) == ("disabled", True, "Refusé")
    e = EmailLog.query.filter_by(destinataire="nadia@test.tn", modele="compte_refuse").one()
    assert "Votre demande de création de compte CIMS a été refusée par l’administrateur." in e.corps and "Personne inconnue &lt;b&gt;" in e.corps
    assert c.get("/activation/statut").json["etat"] == "refusee" and "Personne inconnue &lt;b&gt;" in c.get("/activation").text
    a = ActivityLog.query.filter_by(action="activation").one()
    assert a.acteur.startswith("Ada Admin") and "Motif : Personne inconnue" in a.detail
    c = client(app)
    assert c.post("/login", data={"email": u.email, "password": "faux"}).status_code == 401
    assert c.post("/login", data={"email": u.email, "password": NOUVEAU}).location == "/activation"
    assert "Personne inconnue" in c.get("/activation").text and c.get("/employee/dashboard").status_code == 302
    assert "Nadia Test" in admin.get("/admin/activations?statut=refusee").text and "Nadia Test" not in admin.get("/admin/activations").text
    admin.post(f"/admin/activations/{u.id}/accepter")
    assert compte("nadia").status == "active" and [d.decision for d in compte("nadia").decisions] == ["acceptee", "refusee"]
    client(app, "nadia@test.tn", NOUVEAU)


@X(5)
def test_page_d_attente(app, admin, visiteur):
    assert visiteur.get("/activation").location == "/login" and visiteur.get("/activation/statut").status_code == 401
    _demande(app)
    assert visiteur.post("/login", data={"email": "nadia@test.tn", "password": NOUVEAU}).location == "/activation"
    assert "attend l’activation" in visiteur.get("/activation").text
    assert visiteur.post("/activation/quitter").location == "/login" and visiteur.get("/activation").location == "/login"
    assert Notification.query.filter_by(titre="Nouvelle demande d'activation").count() == 1, "une seule alerte par demande"


@X(5)
def test_adresse_supplementaire_prevenue(app, admin):
    corps = {"theme_defaut": "auto", "inscription_ouverte": "1"}
    assert "valide" in message(admin, admin.post("/admin/settings/general", data={**corps, "email_activations": "x"}))
    admin.post("/admin/settings/general", data={**corps, "email_activations": "rh@cims-essai.tn"})
    _demande(app)
    assert {e.destinataire for e in EmailLog.query.filter_by(modele="compte_nouveau")} == {"admin@test.tn", "rh@cims-essai.tn"}


@X(5)
def test_inscription_reprise_a_la_connexion(app, visiteur, heure):
    visiteur.post("/register", data=INSCRIPTION)
    heure(2026, 3, 3, 9, 0)
    c = client(app)
    assert c.post("/login", data={"email": "nadia@test.tn", "password": "faux"}).status_code == 401
    assert c.get("/verify-email").status_code == 302, "un mauvais mot de passe n'ouvre pas la page du code"
    assert c.post("/login", data={"email": "nadia@test.tn", "password": NOUVEAU}).location == "/verify-email"
    assert EmailLog.query.filter_by(modele="code").count() == 2
    assert c.post("/verify-email", data={"code": code_recu(0)}).status_code == 400, "l'ancien code est annule"
    assert c.post("/verify-email", data={"code": code_recu()}).location == "/activation"


# ------------------------------------------------------------------- Codes
@X(5)
def test_code_limite_expire_et_usage_unique(visiteur, heure):
    visiteur.post("/register", data=INSCRIPTION)
    bon = code_recu()
    assert bon not in OtpCode.query.one().empreinte
    faux = "000000" if bon != "000000" else "111111"
    for saisie in ("abc", "", "12345", faux):
        assert visiteur.post("/verify-email", data={"code": saisie}).status_code == 400
    assert "demandez un nouvel envoi" in visiteur.post("/verify-email", data={"code": faux}).text
    assert visiteur.post("/verify-email", data={"code": bon}).status_code == 400, "le bon code ne passe plus apres cinq essais"
    assert "Patientez" in message(visiteur, visiteur.post("/resend-code", data={"motif": "verification"}))
    assert OtpCode.query.count() == 1
    heure(2026, 3, 3, 8, 32)
    assert "Un nouveau code" in message(visiteur, visiteur.post("/resend-code", data={"motif": "verification"}))
    heure(2026, 3, 3, 8, 42, 1)
    assert "expiré" in visiteur.post("/verify-email", data={"code": code_recu()}).text
    visiteur.post("/resend-code", data={"motif": "verification"})
    assert visiteur.post("/verify-email", data={"code": code_recu()}).status_code == 302
    assert compte("nadia").email_verified
    from cims.services.codes import CodeRefuse, valider
    with pytest.raises(CodeRefuse):
        valider(compte("nadia"), "verification", code_recu())


def test_limite_horaire_des_codes(visiteur, heure):
    visiteur.post("/register", data=INSCRIPTION)
    for n in range(1, 12):
        heure(2026, 3, 3, 8, 30 + 2 * n)
        visiteur.post("/verify-email")     # garde la page ouverte
        with visiteur.session_transaction() as s:
            s["attente_verification"] = {"uid": compte("nadia").id, "depuis": f"2026-03-03T08:{30 + 2 * n:02}:00"}
        visiteur.post("/resend-code", data={"motif": "verification"})
    assert OtpCode.query.count() == 10


def test_attente_expiree(visiteur, heure):
    visiteur.post("/register", data=INSCRIPTION)
    heure(2026, 3, 3, 8, 46)
    assert visiteur.post("/verify-email", data={"code": code_recu()}).location == "/login" and compte("nadia").status == "pending"
    assert visiteur.post("/resend-code", data={"motif": "autre"}).status_code == 404


@X(9)
def test_verification_en_deux_etapes(app, fatima, monkeypatch):
    assert "configuré" in message(fatima, fatima.post("/profil/deux-etapes", data={"double_facteur": "1", "motdepasse": MDP}))
    import cims.commun
    monkeypatch.setattr(cims.commun, "smtp_actif", lambda: True)
    assert "incorrect" in message(fatima, fatima.post("/profil/deux-etapes", data={"double_facteur": "1", "motdepasse": "faux"}))
    assert not compte("fatima").double_facteur
    fatima.post("/profil/deux-etapes", data={"double_facteur": "1", "motdepasse": MDP})
    c = client(app)
    r = c.post("/login?next=/profil", data={"email": "fatima@test.tn", "password": MDP})
    assert r.location == "/login/code" and c.get("/profil").status_code == 302, "le mot de passe seul n'ouvre rien"
    assert c.post("/login/code", data={"code": "abcdef"}).status_code == 400
    assert c.post("/login/code", data={"code": code_recu()}).location == "/profil" and c.get("/profil").status_code == 200
    assert client(app).get("/login/code").location == "/login"


def test_code_obligatoire_pour_un_administrateur(app, monkeypatch):
    from cims.auth import vues
    monkeypatch.setattr(vues, "smtp_actif", lambda: True)
    c = client(app)
    assert c.post("/login", data={"email": "admin@test.tn", "password": MDP}).location == "/login/code"
    assert c.post("/login/code", data={"code": code_recu()}).location == "/admin/dashboard"


@X(5)
@pytest.mark.parametrize("champ,valeur", [("email", "ali@test.tn"), ("email", "invalide"), ("prenom", ""), ("telephone", "abc"),
                                          ("genre", "Autre"), ("department_id", ""), ("department_id", "999"), ("confirm_password", "different"),
                                          ("password", "court")])
def test_inscription_invalide(visiteur, champ, valeur):
    assert visiteur.post("/register", data={**INSCRIPTION, champ: valeur}).status_code == 400
    assert User.query.count() == 3


def test_inscription_photo_invalide_ne_laisse_rien(visiteur, app):
    from io import BytesIO
    assert visiteur.post("/register", data={**INSCRIPTION, "avatar": (BytesIO(b"<script>"), "x.png")}).status_code == 400
    assert User.query.count() == 3 and not list((app.config["DOSSIER_PRIVE"]).rglob("*.webp"))


def test_inscriptions_fermees(admin, visiteur):
    admin.post("/admin/settings/general", data={"theme_defaut": "auto"})
    assert visiteur.get("/register").location == "/login"


@pytest.mark.parametrize("mdp", ["Court-1a", "sansmajuscule-1", "SANSMINUSCULE-1", "SansChiffre-abc", "SansSpecial123", "Admin123-abcd", "A1-" + "a" * 130])
def test_mots_de_passe_faibles(app, mdp):
    from cims.utils.validation import Invalide, mot_de_passe_valide
    with pytest.raises(Invalide):
        mot_de_passe_valide(mdp, mdp)


@X(6)
def test_modification_profil(fatima):
    r = fatima.post("/profil/modifier", data={"prenom": "Fatma", "nom": "Zahra", "genre": "Femme", "telephone": "22 333 444",
                                              "role": "admin", "email": "pirate@test.tn", "matricule": "X"})
    assert "à jour" in message(fatima, r)
    u = compte("fatima")
    assert (u.prenom, u.telephone, u.role, u.email) == ("Fatma", "22 333 444", "employee", "fatima@test.tn")
    fatima.post("/profil/modifier", data={"prenom": "", "nom": "", "genre": "Femme"})
    assert compte("fatima").prenom == "Fatma"


@X(7)
@pytest.mark.parametrize("format_", ["PNG", "JPEG", "WEBP"])
def test_ajout_photo(app, fatima, format_):
    message(fatima, fatima.post("/profil/avatar", data={"avatar": (image(format_), "photo." + format_.lower())}))
    u = compte("fatima")
    premiere = u.avatar
    r = fatima.get(f"/avatar/{u.id}")
    assert r.status_code == 200 and r.mimetype == "image/webp"
    assert fatima.post("/profil/avatar", data={"avatar": (image(), "b.png")}).status_code == 302, "fichier encore en lecture"
    r.close()
    (app.config["DOSSIER_PRIVE"] / "avatars" / premiere).unlink(missing_ok=True)
    fatima.post("/profil/avatar", data={"avatar": (image(), "b.png")})
    fichiers = [f.name for f in (app.config["DOSSIER_PRIVE"] / "avatars").iterdir()]
    assert fichiers == [compte("fatima").avatar] and premiere not in fichiers


@X(7)
@pytest.mark.parametrize("contenu,nom", [(b"<svg onload=alert(1)>", "x.svg"), (b"MZ\x90", "photo.png"), (b"", "vide.png"), (b"a" * (5 * 1024 * 1024 + 1), "g.jpg")],
                         ids=["svg", "programme", "vide", "trop_gros"])
def test_photo_refusee(fatima, contenu, nom):
    from io import BytesIO
    r = fatima.post("/profil/avatar", data={"avatar": (BytesIO(contenu), nom)}, headers={"X-Requested-With": "fetch"})
    assert r.status_code == 400 and r.json["message"] and compte("fatima").avatar is None


@X(8)
def test_suppression_photo(app, fatima):
    fatima.post("/profil/avatar", data={"avatar": (image(), "a.png")})
    fatima.post("/profil/avatar/supprimer")
    assert compte("fatima").avatar is None and not list((app.config["DOSSIER_PRIVE"] / "avatars").iterdir())
    assert fatima.get(f"/avatar/{compte('fatima').id}").status_code == 404
    assert "FZ" in fatima.get("/profil").text


@X(9)
def test_changement_mot_de_passe(app, fatima):
    autre = client(app, "fatima@test.tn")
    assert "incorrect" in message(fatima, fatima.post("/profil/mot-de-passe", data={"actuel": "faux", "password": NOUVEAU, "confirm_password": NOUVEAU}))
    fatima.post("/profil/mot-de-passe", data={"actuel": MDP, "password": NOUVEAU, "confirm_password": NOUVEAU})
    assert fatima.get("/profil").status_code == 200
    assert autre.get("/profil").status_code == 302, "les autres sessions doivent etre fermees"
    assert client(app).post("/login", data={"email": "fatima@test.tn", "password": MDP}).status_code == 401
    client(app, "fatima@test.tn", NOUVEAU)


@X(10)
def test_reinitialisation(app):
    pages = []
    for adresse in ("personne@test.tn", "ali@test.tn"):
        c = client(app)
        assert c.post("/forgot-password", data={"email": adresse}).location == "/forgot-password/code"
        with c.session_transaction() as s:
            assert set(s["attente_reinitialisation"]) == {"email", "depuis"}, "le cookie ne doit pas reveler si le compte existe"
        refus = c.post("/forgot-password/code", data={"code": "abc"}).text
        pages.append(re.sub(r'(csrf[_-]token" (?:value|content)=")[^"]+', r"\1", refus))
    assert pages[0] == pages[1], "la page ne doit pas reveler si le compte existe"
    assert EmailLog.query.filter_by(modele="code").one().destinataire == "ali@test.tn"
    assert c.get("/forgot-password/new").location == "/forgot-password", "le code est obligatoire"
    assert c.post("/forgot-password/code", data={"code": code_recu()}).location == "/forgot-password/new"
    with c.session_transaction() as s:
        autorisation = dict(s["recuperation_validee"])
    assert c.post("/forgot-password/new", data={"password": "faible", "confirm_password": "faible"}).status_code == 400
    assert c.post("/forgot-password/new", data={"password": NOUVEAU, "confirm_password": NOUVEAU}).location == "/login"
    with c.session_transaction() as s:
        s["recuperation_validee"] = autorisation
    assert c.post("/forgot-password/new", data={"password": MDP, "confirm_password": MDP}).location == "/forgot-password", "cookie rejoue"
    assert EmailLog.query.filter_by(modele="alerte", destinataire="ali@test.tn").count() == 1
    client(app, "ali@test.tn", NOUVEAU)


@X(10)
def test_recuperation_expiree_ou_compte_ferme(app, heure, visiteur):
    visiteur.post("/forgot-password", data={"email": "ali@test.tn"})
    heure(2026, 3, 3, 8, 41)
    assert visiteur.post("/forgot-password/code", data={"code": code_recu()}).status_code == 400
    compte("fatima").status = "disabled"
    db.session.commit()
    visiteur.post("/forgot-password", data={"email": "fatima@test.tn"})
    assert EmailLog.query.filter_by(destinataire="fatima@test.tn").count() == 0


@X(10)
def test_reprise_d_une_adresse_jamais_confirmee(app, visiteur):
    """Le vrai titulaire recupere une adresse inscrite par quelqu'un d'autre."""
    client(app).post("/register", data=INSCRIPTION)
    visiteur.post("/forgot-password", data={"email": "nadia@test.tn"})
    visiteur.post("/forgot-password/code", data={"code": code_recu()})
    visiteur.post("/forgot-password/new", data={"password": MDP, "confirm_password": MDP})
    assert client(app).post("/login", data={"email": "nadia@test.tn", "password": NOUVEAU}).status_code == 401
    assert client(app).post("/login", data={"email": "nadia@test.tn", "password": MDP}).location == "/activation"


def test_le_journal_ne_contient_aucun_secret(app, visiteur, fatima):
    visiteur.post("/forgot-password", data={"email": "ali@test.tn"})
    fatima.post("/profil/mot-de-passe", data={"actuel": MDP, "password": NOUVEAU, "confirm_password": NOUVEAU})
    textes = " ".join(a.detail for a in ActivityLog.query)
    assert textes and not any(s in textes for s in (code_recu(), MDP, NOUVEAU))


@X(6)
def test_banniere_et_presentation(app, fatima, ali):
    assert "600" in message(fatima, fatima.post("/profil/banniere", data={"banniere": (image(), "petite.png")}))
    fatima.post("/profil/banniere", data={"banniere": (image(taille=(1200, 400)), "b.png")})
    r = fatima.get("/profil/banniere/image")
    assert r.status_code == 200 and r.mimetype == "image/webp" and ali.get("/profil/banniere/image").status_code == 404
    r.close()
    fatima.post("/profil/modifier", data={"prenom": "Fatima", "nom": "Zahra", "genre": "Femme", "biographie": "Bonjour <b>à tous</b>"})
    page = fatima.get("/profil").text
    assert "Bonjour &lt;b&gt;à tous" in page and "banniere/image" in page
    fatima.post("/profil/banniere/supprimer")
    assert not list((app.config["DOSSIER_PRIVE"] / "bannieres").iterdir()) and compte("fatima").banniere is None


@X(36)
def test_theme_enregistre(fatima):
    assert fatima.post("/profil/theme", json={"theme": "dark"}, headers={"X-Requested-With": "fetch"}).json["success"]
    assert 'data-theme-pref="dark"' in fatima.get("/employee/dashboard").text
    assert fatima.post("/profil/theme", json={"theme": "rose"}, headers={"X-Requested-With": "fetch"}).status_code == 400


def test_preferences_email(app, admin, fatima):
    fatima.post("/profil/preferences", data={"emails": ["presence", "conge"]})
    assert not compte("fatima").accepte_email("absence") and compte("fatima").accepte_email("conge")
