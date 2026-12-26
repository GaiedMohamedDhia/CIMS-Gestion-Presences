"""Emails, organisation, parametres, sauvegardes et reprise MySQL."""
import html
import re
import smtplib
import socketserver
import sys
import threading
import zipfile
from email import message_from_string
from io import BytesIO
from pathlib import Path

import pytest

from cims import create_app
from cims.extensions import db
from cims.models import (Absence, ActivityLog, ApplicationSettings, Attendance, Authorization, Department, EmailLog, Holiday, LeaveType, OtpCode,
                         User, WorkSchedule)
from cims.services import sauvegardes
from conftest import MDP, client, compte, configuration, image, message

X = pytest.mark.exigence
FICHE = {"prenom": "Sana", "nom": "Test", "email": "sana@test.tn", "genre": "Femme", "role": "employee", "department_id": "1", "poste": "Analyste"}
RACINE = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- Emails
@X(29)
def test_email_en_mode_apercu(admin):
    u = compte("fatima")
    assert "aperçu" in message(admin, admin.post(f"/admin/employee/{u.id}/email", data={"sujet": "Réunion", "message": "Rendez-vous <script>alert(1)</script> à 10 h"}))
    e = EmailLog.query.one()
    assert (e.statut, e.sent_at, e.destinataire) == ("apercu", None, "fatima@test.tn")
    page = admin.get(f"/admin/emails/{e.id}/apercu").text
    assert "logo-cims-email.png" in page and "<script>" not in page and "&lt;script&gt;" in page
    assert "sinistres" not in page and "Aperçu" in admin.get("/admin/emails").text


class _Smtp(socketserver.StreamRequestHandler):
    """Petit serveur SMTP local : il recoit reellement les messages, sans les transmettre."""
    def handle(self):
        dire = lambda t: self.wfile.write((t + "\r\n").encode())  # noqa: E731
        dire("220 test")
        while ligne := self.rfile.readline():
            ordre = ligne.strip().upper()
            if ordre.startswith(b"DATA"):
                dire("354 ok")
                corps = b""
                while (l := self.rfile.readline()) != b".\r\n":
                    corps += l
                self.server.recus.append(corps.decode())
            elif ordre == b"QUIT":
                return dire("221 fin")
            dire("250 ok")


@pytest.fixture
def smtp():
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Smtp) as serveur:
        serveur.daemon_threads, serveur.recus = True, []
        threading.Thread(target=serveur.serve_forever, daemon=True).start()
        yield serveur
        serveur.shutdown()


def _application_smtp(dossier, port):
    return create_app(configuration(dossier, MAIL_SERVER="127.0.0.1", MAIL_PORT=port, MAIL_USE_TLS=False, MAIL_SUPPRESS_SEND=False, MAIL_MODE_APERCU=False,
                                    MAIL_DEFAULT_SENDER="cims@test.tn"))


INSCRIPTION = {"prenom": "Nadia", "nom": "Test", "email": "nadia@cims-essai.tn", "telephone": "20 000 000", "genre": "Femme", "department_id": "1",
               "password": "Autre-Bateau42", "confirm_password": "Autre-Bateau42"}


def _code_du_message(brut):
    corps = message_from_string(brut)
    texte = next(p for p in corps.walk() if p.get_content_type() == "text/plain").get_payload(decode=True).decode("utf-8", "replace")
    return re.search(r"^\s*(\d{6})\s*$", texte, re.M)[1]


@X(29)
def test_inscription_avec_le_code_recu_par_smtp(dossier, smtp):
    """Le code est lu dans le message reellement recu par le serveur, jamais dans la base."""
    app = _application_smtp(dossier, smtp.server_address[1])
    with app.app_context():
        c = client(app)
        assert c.post("/register", data=INSCRIPTION).location == "/verify-email"
        assert "Code envoyé à <strong>na*ia@cims-essai.tn" in c.get("/verify-email").text
        e = EmailLog.query.filter_by(modele="code").populate_existing().one()
        assert e.statut == "envoye" and e.sent_at and e.corps == "", "un code reellement envoye n'est pas conserve"
        assert "To: nadia@cims-essai.tn" in smtp.recus[0] and "Content-ID: <logo-cims>" in smtp.recus[0]
        assert c.post("/verify-email", data={"code": _code_du_message(smtp.recus[0])}).location == "/activation"
        assert "To: admin@test.tn" in "".join(smtp.recus), "l'administrateur est prevenu par email"
        a = client(app)
        assert a.post("/login", data={"email": "admin@test.tn", "password": MDP}).location == "/login/code"
        a.post("/login/code", data={"code": _code_du_message(smtp.recus[-1])})
        a.post("/admin/activations/%d/accepter" % User.query.filter_by(email="nadia@cims-essai.tn").one().id)
        recu = message_from_string(smtp.recus[-1])
        texte = next(m for m in recu.walk() if m.get_content_type() == "text/plain").get_payload(decode=True).decode("utf-8", "replace")
        assert recu["To"] == "nadia@cims-essai.tn" and "Vous pouvez maintenant" in texte, "decision recue par le serveur"
        c = client(app)
        c.post("/forgot-password", data={"email": "nadia@cims-essai.tn"})
        assert c.post("/forgot-password/code", data={"code": _code_du_message(smtp.recus[-1])}).location == "/forgot-password/new"
        db.session.remove()
        db.engine.dispose()


@X(29)
def test_code_non_envoye_annonce_et_supprime(dossier):
    for port, serveur, cause in ((9, "127.0.0.1", "injoignable"), (25, "", "configurer-email")):
        app = _application_smtp(dossier, port)
        app.config["MAIL_SERVER"] = serveur
        with app.app_context():
            c = client(app)
            c.post("/register", data={**INSCRIPTION, "email": f"nadia{port}@cims-essai.tn"})
            page = c.get("/verify-email").text
            assert "Aucun code envoyé." in page and cause in page and "Code envoyé à" not in page
            assert OtpCode.query.count() == 0 and User.query.filter_by(status="pending", email=f"nadia{port}@cims-essai.tn").count() == 1
            r = c.post("/forgot-password", data={"email": "personne@cims-essai.tn"})
            assert r.status_code == 200 and cause in html.unescape(r.text), "une panne est annoncee sans rechercher le compte"
            db.session.remove()
            db.engine.dispose()


@X(29)
def test_aucun_envoi_vers_la_demonstration(dossier, smtp):
    from cims.services.courriels import envoyer
    app = _application_smtp(dossier, smtp.server_address[1])
    with app.app_context():
        compte("ali").is_demo = True
        db.session.commit()
        for adresse in ("ali@test.tn", "quelqu.un@example.com"):
            assert envoyer("message", adresse, "Sujet", utilisateur=compte("ali"), texte="x", expediteur="y").statut == "apercu"
        db.session.commit()
        assert smtp.recus == []
        db.session.remove()
        db.engine.dispose()


def test_configuration_reprise_de_pixeldesk(tmp_path):
    from cims.services.configuration_email import _reprendre, ecrire_env
    (tmp_path / ".env").write_text("EMAIL_HOST=smtp.gmail.com\nEMAIL_PORT=587\nEMAIL_USE_TLS=true\nEMAIL_HOST_USER=a@b.tn\nEMAIL_HOST_PASSWORD=abcd efgh\nAUTRE_CLE=secret\n", encoding="utf-8")
    valeurs = _reprendre(tmp_path)
    assert valeurs == {"MAIL_SERVER": "smtp.gmail.com", "MAIL_PORT": "587", "MAIL_USE_TLS": "true", "MAIL_USERNAME": "a@b.tn", "MAIL_PASSWORD": "abcd efgh"}
    cible = tmp_path / "cims.env"
    cible.write_text("PORT=5000\nMAIL_SERVER=\n# note\n", encoding="utf-8")
    ecrire_env(cible, valeurs)
    assert cible.read_text(encoding="utf-8").splitlines()[:3] == ["PORT=5000", "MAIL_SERVER=smtp.gmail.com", "# note"]


@X(29)
def test_panne_smtp_ne_bloque_pas(dossier):
    app = _application_smtp(dossier, 9)       # port ferme
    with app.app_context():
        c = client(app, "admin@test.tn")
        u = compte("fatima")
        assert c.post(f"/admin/employee/{u.id}/email", data={"sujet": "Essai", "message": "Bonjour à tous"}).status_code == 302
        e = EmailLog.query.populate_existing().one()
        assert e.statut == "echec" and "injoignable" in e.erreur
        db.session.remove()
        db.engine.dispose()


def test_erreurs_smtp_expliquees(app):
    from cims.services.courriels import expliquer
    assert "mot de passe d'application" in expliquer(smtplib.SMTPAuthenticationError(535, b"secret"))
    assert "secret" not in expliquer(smtplib.SMTPAuthenticationError(535, b"secret"))


def test_lien_construit_sans_l_entete_host(app):
    from cims.services.comptes import envoyer_reinitialisation
    with app.test_request_context(headers={"Host": "pirate.example"}):
        envoyer_reinitialisation(compte("ali"))
        db.session.commit()
    assert "pirate.example" not in EmailLog.query.one().corps


# ---------------------------------------------------------- Organisation
def test_departements(admin):
    admin.post("/admin/departments/save", data={"nom": "Qualité", "code": "qa", "schedule_id": "1"})
    d = Department.query.filter_by(code="QA").one()
    admin.post("/admin/departments/save", data={"id": d.id, "nom": "Qualité et tests", "code": "QA"})
    admin.post("/admin/departments/save", data={"nom": "Autre", "code": "qa"})
    assert Department.query.count() == 3 and d.nom == "Qualité et tests"
    admin.post(f"/admin/departments/{d.id}/archive")
    admin.post("/admin/departments/1/archive")
    db.session.expire_all()
    assert d.archive and not db.session.get(Department, 1).archive, "un departement occupe ne s'archive pas"


def test_horaires_feries_types(admin):
    ok = {"nom": "Matin", "heure_debut": "07:00", "heure_fin": "13:00", "jours": ["0", "1"]}
    admin.post("/admin/schedules/save", data=ok)
    for faux in ({}, {"nom": "B", "heure_fin": "06:00"}, {"nom": "C", "jours": []}, {"nom": "D", "pause_minutes": "30"}):
        admin.post("/admin/schedules/save", data={**ok, **faux})
    assert WorkSchedule.query.count() == 2
    admin.post("/admin/schedules/1/archive")
    assert not WorkSchedule.query.populate_existing().filter_by(par_defaut=True).one().archive
    admin.post("/admin/holidays/save", data={"date": "2026-05-27", "nom": "Aïd el-Idha"})
    admin.post("/admin/holidays/save", data={"date": "2026-05-27", "nom": "Doublon"})
    f = Holiday.query.filter_by(nom="Aïd el-Idha").one()
    assert Holiday.query.count() == 9
    admin.post(f"/admin/holidays/{f.id}/delete")
    admin.post("/admin/leave-types/save", data={"nom": "Formation"})
    admin.post("/admin/leave-types/save", data={"nom": "formation"})
    assert Holiday.query.count() == 8 and LeaveType.query.count() == 5


def test_parametres(admin):
    admin.post("/admin/settings/etablissement", data={"etablissement_nom": "Centre de test", "etablissement_sigle": "CIMS"})
    admin.post("/admin/settings/presences", data={"heure_limite_absence": "25:99", "conges_annuels": "30", "rappel_justification_jours": "3"})
    valeurs = {r.cle: r.valeur for r in ApplicationSettings.query}
    assert "Centre de test" in valeurs["etablissement_nom"] and "conges_annuels" not in valeurs, "une section invalide n'est pas enregistree a moitie"
    assert ActivityLog.query.filter_by(action="parametres").count() == 1
    assert admin.post("/admin/settings/inconnue").status_code == 404


def test_rapport_periodique_une_seule_fois(app, heure, admin):
    from cims.services.demarrage import rapport_periodique
    admin.post("/admin/settings/notifications", data={"rapport_periodique": "mois"})
    assert rapport_periodique() is True and rapport_periodique() is False
    assert "01/02/2026" in EmailLog.query.filter_by(modele="rapport").one().corps


# ----------------------------------------------------------- Sauvegardes
def _restaurer(c, **champs):
    return c.post("/admin/backups/restore", data={"confirmation": "RESTAURER", "password": MDP, **champs})


@X(39)
def test_sauvegarde_complete(app, admin, fatima):
    fatima.post("/profil/avatar", data={"avatar": (image(), "a.png")})
    admin.post("/admin/backups/create")
    archive = sauvegardes.lister()[0]
    with zipfile.ZipFile(archive) as z:
        assert set(z.namelist()) == {"gestion_presences.db", f"fichiers/avatars/{compte('fatima').avatar}"} and z.testzip() is None
    r = admin.get("/admin/backups/" + archive.name)
    assert r.status_code == 200 and r.data[:2] == b"PK"
    r.close()
    assert admin.get("/admin/backups/..%2f..%2fconfig.py").status_code == 404 and admin.get("/admin/backups/config.py").status_code == 404


@X(40)
def test_restauration(app, admin, fatima):
    fatima.post("/profil/avatar", data={"avatar": (image(), "a.png")})
    admin.post("/admin/backups/create")
    nom, photo = sauvegardes.lister()[0].name, compte("fatima").avatar
    fatima.post("/profil/avatar/supprimer")
    admin.post(f"/admin/employee/{compte('ali').id}/statut", data={"statut": "archived"})
    assert _restaurer(admin, nom=nom).location == "/login"
    db.session.remove()
    assert compte("ali").status == "active" and compte("fatima").avatar == photo
    assert (app.config["DOSSIER_PRIVE"] / "avatars" / photo).is_file()
    assert fatima.get("/profil").status_code == 302, "les sessions ouvertes sont fermees"
    assert any("avant-restauration" in f.name for f in sauvegardes.lister())
    client(app, "ali@test.tn")
    assert ActivityLog.query.filter_by(action="restauration", resultat="succes").count() == 1


@X(40)
def test_restauration_depuis_un_fichier(app, admin):
    admin.post("/admin/backups/create")
    contenu = sauvegardes.lister()[0].read_bytes()
    admin.post("/admin/employee/add", data=FICHE)
    _restaurer(admin, archive=(BytesIO(contenu), "copie.zip"))
    db.session.remove()
    assert User.query.count() == 3


def _zip(**fichiers):
    sortie = BytesIO()
    with zipfile.ZipFile(sortie, "w") as z:
        for nom, contenu in fichiers.items():
            z.writestr(nom.replace("__", "/"), contenu)
    return BytesIO(sortie.getvalue())


@X(40)
def test_restaurations_refusees(app, admin):
    admin.post("/admin/backups/create")
    nom = sauvegardes.lister()[0].name
    admin.post("/admin/employee/add", data=FICHE)
    essais = [{"nom": nom, "password": "faux"}, {"nom": nom, "confirmation": "oui"}, {"nom": "../x.zip"},
              {"archive": (BytesIO(b"pas un zip"), "a.zip")}, {"archive": (_zip(**{"gestion_presences.db": b"faux"}), "a.zip")},
              {"archive": (_zip(**{"gestion_presences.db": b"", "..__evil.py": b"x"}), "a.zip")}]
    for champs in essais:
        assert _restaurer(admin, **champs).location.endswith("onglet=sauvegardes")
    assert User.query.count() == 4 and len(sauvegardes.lister()) == 1


# --------------------------------------------------------- Reprise MySQL
DUMP = r"""-- MySQL dump ; texte
/*!40101 SET NAMES utf8 */;
CREATE TABLE `Employe` (
  `idEmploye` int(11) NOT NULL AUTO_INCREMENT,
  `nom` varchar(100) NOT NULL,
  `email` varchar(100) NOT NULL,
  `mot_de_passe` varchar(255) NOT NULL,
  `Genre` enum('Homme','Femme') NOT NULL,
  `Nombre_Absences` int(11) DEFAULT 0,
  `date_creation` timestamp NOT NULL,
  PRIMARY KEY (`idEmploye`),
  UNIQUE KEY `email` (`email`)
) ENGINE=InnoDB;
INSERT INTO `Employe` VALUES (7,'Mona O\'Test; (A)','mona@test.tn','faux','Femme',2,'2025-02-01 10:00:00'),(9,'Vide','pas-un-email','x','Homme',0,'2025-02-01 10:00:00');
INSERT INTO `Presence` (`idPresence`, `idEmploye`, `date`, `heure`, `email`) VALUES (1,7,'2025-02-03','09:05:00',NULL),(2,9,'2025-02-03','08:00:00',NULL);
INSERT INTO `Absence` (`idAbsence`, `idEmploye`, `date`, `motif`) VALUES (1,7,'2025-02-04','Grippe, l''hiver'),(2,7,'2025-02-03','double');
INSERT INTO `Autorisation` (`idAutorisation`,`idEmploye`,`motif`,`date`,`nom`,`email`,`statut`) VALUES (1,7,'Banque','2025-02-05','x','x','acceptee');
"""


def test_reprise_mysql(app):
    sys.path.insert(0, str(RACINE / "scripts"))
    from migrer_mysql import importer, lire_export
    nb, ecartes = importer(lire_export(DUMP))
    db.session.commit()
    assert nb == {"administrateur": 0, "employe": 1, "presence": 1, "absence": 1, "autorisation": 1} and len(ecartes) == 3
    u = compte("mona")
    assert (u.prenom, u.nom) == ("Mona", "O'Test; (A)")
    assert Attendance.query.one().retard_minutes == 35 and Absence.query.one().motif == "Grippe, l'hiver"
    assert Authorization.query.one().statut == "acceptee"
    assert sum(importer(lire_export(DUMP))[0].values()) == 0, "relancer l'import ne cree pas de doublon"


def test_simulation_n_ecrit_rien(app):
    sys.path.insert(0, str(RACINE / "scripts"))
    from migrer_mysql import importer, lire_export
    assert importer(lire_export(DUMP))[0]["employe"] == 1
    db.session.rollback()
    assert User.query.count() == 3 and Attendance.query.count() == 0


def test_retour_arriere_apres_un_point_de_reprise(app):
    with db.session.begin_nested():
        db.session.add(Department(nom="Provisoire", code="PRO"))
    db.session.rollback()
    assert Department.query.filter_by(code="PRO").count() == 0
