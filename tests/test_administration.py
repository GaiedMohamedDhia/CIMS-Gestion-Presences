"""Employes, import, recherche, exports et statistiques."""
import csv
import re
from datetime import date
from io import BytesIO, StringIO

import pytest
from openpyxl import Workbook, load_workbook

from cims.models import Attendance, EmailLog, LeaveRequest, User
from cims.services.rapports import TYPES
from cims.services.statistiques import graphiques, resume
from conftest import MDP, client, compte, lien, message

X = pytest.mark.exigence
FICHE = {"prenom": "Sana", "nom": "Test", "email": "sana@test.tn", "genre": "Femme", "role": "employee", "department_id": "1", "poste": "Analyste"}


@X(11)
def test_ajout_employe_et_premier_acces(app, admin, visiteur):
    r = admin.post("/admin/employee/add", data=FICHE)
    assert r.status_code == 302 and compte("sana").profile.matricule == "CIMS-0004"
    adresse = lien(EmailLog.query.filter_by(modele="bienvenue").one().corps, "reset-password")
    visiteur.post(adresse, data={"password": MDP, "confirm_password": MDP})
    client(app, "sana@test.tn")


@X(11)
@pytest.mark.parametrize("faux", [{"email": "ali@test.tn"}, {"email": "x"}, {"nom": ""}, {"role": "chef"}, {"password": "faible"}, {"matricule": "CIMS-0001"},
                                  {"matricule": "<b>"}, {"date_embauche": "hier"}, {"solde_annuel": "-3"}, {"department_id": "77"}])
def test_ajout_invalide(admin, faux):
    assert admin.post("/admin/employee/add", data={**FICHE, **faux}).status_code == 400
    assert User.query.count() == 3


@X(12)
def test_modification_employe(admin):
    u = compte("fatima")
    r = admin.post(f"/admin/employee/{u.id}/edit", data={**FICHE, "email": "fatima@test.tn", "matricule": "RH-7", "solde_annuel": "28,5"})
    assert r.status_code == 302
    u = compte("fatima")
    assert (u.prenom, u.profile.matricule, u.profile.solde_annuel, u.profile.poste) == ("Sana", "RH-7", 28.5, "Analyste")
    assert admin.post(f"/admin/employee/{u.id}/edit", data={**FICHE, "email": "ali@test.tn"}).status_code == 400


@X(13)
def test_archivage_conserve_l_historique(app, heure, admin, fatima):
    fatima.post("/employee/pointage/arrivee")
    u = compte("fatima")
    admin.post(f"/admin/employee/{u.id}/statut", data={"statut": "archived"})
    assert compte("fatima").status == "archived" and Attendance.query.count() == 1
    assert fatima.get("/employee/dashboard").status_code == 302, "sa session doit etre fermee"
    assert client(app).post("/login", data={"email": "fatima@test.tn", "password": MDP}).status_code == 401
    assert "fatima@test.tn" not in admin.get("/admin/employees").text
    assert "fatima@test.tn" in admin.get("/admin/employees?statut=archived").text
    admin.post(f"/admin/employee/{u.id}/statut", data={"statut": "active"})
    client(app, "fatima@test.tn")


def test_dernier_administrateur_protege(admin):
    u = compte("admin")
    admin.post(f"/admin/employee/{u.id}/statut", data={"statut": "disabled"})
    admin.post("/admin/employees/actions", data={"ids": [u.id], "geste": "archived"})
    admin.post(f"/admin/employee/{u.id}/edit", data={**FICHE, "email": "admin@test.tn"})
    assert (compte("admin").status, compte("admin").role) == ("active", "admin")


def test_actions_groupees(admin):
    ids = [compte("fatima").id, compte("ali").id]
    admin.post("/admin/employees/actions", data={"ids": ids, "geste": "departement", "department_id": "2"})
    assert compte("ali").profile.department.code == "RH"
    admin.post("/admin/employees/actions", data={"ids": ids, "geste": "disabled"})
    assert {compte("ali").status, compte("fatima").status} == {"disabled"}
    assert "au moins un" in message(admin, admin.post("/admin/employees/actions", data={"geste": "disabled"}))


def _importer(admin, contenu, nom="e.csv"):
    return admin.post("/admin/employees/import", data={"fichier": (BytesIO(contenu), nom)}).text


def test_import_csv(admin):
    page = _importer(admin, "Prénom;Nom;Email;Genre;Département\nLina;Test;lina@test.tn;femme;SI\nX;Y;ali@test.tn;Homme;SI\nZ;;z;Homme;Inconnu\n".encode("utf-8-sig"))
    assert "déjà utilisé" in page and "Département inconnu" in page and User.query.count() == 3
    cle = re.search(r'name="cle" value="(\w+)"', page)[1]
    admin.post("/admin/employees/import/confirm", data={"cle": cle})
    assert compte("lina").profile.department.code == "SI" and User.query.count() == 4
    admin.post("/admin/employees/import/confirm", data={"cle": cle})
    assert User.query.count() == 4, "un import ne se confirme qu'une fois"


def test_import_excel_et_fichiers_refuses(admin):
    classeur, sortie = Workbook(), BytesIO()
    classeur.active.append(["prenom", "nom", "email", "genre", "date_embauche"])
    classeur.active.append(["Omar", "Test", "omar@test.tn", "Homme", "05/01/2026"])
    classeur.save(sortie)
    page = _importer(admin, sortie.getvalue(), "e.xlsx")
    admin.post("/admin/employees/import/confirm", data={"cle": re.search(r'name="cle" value="(\w+)"', page)[1]})
    assert f"{compte('omar').profile.date_embauche}" == "2026-01-05"
    assert "illisible" in _importer(admin, b"PK faux", "e.xlsx") and "Colonnes manquantes" in _importer(admin, b"a;b\n1;2\n")
    assert ".csv ou .xlsx" in _importer(admin, b"x", "e.exe")
    admin.post("/admin/employees/import/confirm", data={"cle": "../../config"})
    assert User.query.count() == 4


@X(32)
def test_recherche_filtres_tri_pagination(admin):
    for n in range(12):
        admin.post("/admin/employee/add", data={**FICHE, "prenom": f"P{n:02}", "email": f"p{n}@test.tn", "department_id": "2"})
    page = admin.get("/admin/employees?search=fatima").text
    assert "fatima@test.tn" in page and "ali@test.tn" not in page
    assert "fatima@test.tn" not in admin.get("/admin/employees?departement=2").text
    assert "admin@test.tn" not in admin.get("/admin/employees?search=admin").text.split('id="liste"')[1], "les administrateurs ont leur page"
    assert "page 2 sur 2" in admin.get("/admin/employees?page=2").text
    a, z = (admin.get(f"/admin/employees?tri=matricule&ordre={o}").text for o in ("asc", "desc"))
    assert "CIMS-0002" in a and "CIMS-0002" not in z
    assert admin.get("/admin/employees?tri=password_hash&page=abc&departement=x").status_code == 200
    assert [r["titre"] for r in admin.get("/api/recherche?q=fatima").json] == ["Fatima Zahra"]


def test_recherche_employe_limitee(fatima):
    assert not any("Ali" in r["titre"] for r in fatima.get("/api/recherche?q=ali").json)


@pytest.fixture
def donnees(heure, admin, fatima, ali):
    heure(2026, 3, 3, 9, 0)
    fatima.post("/employee/pointage/arrivee")
    ali.post("/employee/leaves/new", data={"type_id": "1", "date_debut": "2026-03-16", "date_fin": "2026-03-17"})
    heure(2026, 3, 3, 12, 0)
    fatima.post("/employee/pointage/pause", data={"genre": "dejeuner"})
    heure(2026, 3, 3, 13, 0)
    fatima.post("/employee/pointage/reprise")
    heure(2026, 3, 3, 17, 0)
    fatima.post("/employee/pointage/depart")
    admin.post("/admin/record-absence", data={"employee_id": compte("ali").id, "date": "2026-03-03", "motif": "Non prévenu"})
    fatima.post("/employee/authorizations/new", data={"date": "2026-03-04", "heure_debut": "10:00", "heure_fin": "11:00", "motif": "Démarche"})
    for debut, reponse in (("23", "acceptee"), ("30", "refusee")):
        fatima.post("/employee/leaves/new", data={"type_id": "1", "date_debut": f"2026-03-{debut}", "date_fin": f"2026-03-{debut}"})
        numero = LeaveRequest.query.order_by(LeaveRequest.id.desc()).first().id
        admin.post(f"/admin/leave/{numero}/respond", data={"action": reponse, "commentaire": "Effectif réduit"})
    return admin


def _adresse(genre, format_):
    suite = f"&employe={compte('fatima').id}" if genre == "individuel" else ""
    debut, fin = ("2026-03-01", "2026-03-31") if genre != "audit" else (date.today(), date.today())      # le journal garde l'heure reelle
    return f"/admin/reports/export.{format_}?type={genre}&debut={debut}&fin={fin}{suite}"


@X(30)
@pytest.mark.parametrize("genre", TYPES)
def test_export_pdf(donnees, genre):
    r = donnees.get(_adresse(genre, "pdf"))
    assert r.mimetype == "application/pdf" and r.data.startswith(b"%PDF-") and b"%%EOF" in r.data[-32:] and b"/Image" in r.data


@X(31)
@pytest.mark.parametrize("genre", TYPES)
def test_export_excel_et_csv(donnees, genre):
    feuille = load_workbook(BytesIO(donnees.get(_adresse(genre, "xlsx")).data)).active
    texte = " ".join(str(c) for l in feuille.iter_rows(values_only=True) for c in l if c is not None)
    assert TYPES[genre][0] in texte
    lignes = list(csv.reader(StringIO(donnees.get(_adresse(genre, "csv")).data.decode("utf-8-sig")), delimiter=";"))
    assert len(lignes) >= 2 and len({len(l) for l in lignes}) == 1


def test_formule_neutralisee_dans_les_exports(admin):
    admin.post("/admin/employee/add", data={**FICHE, "poste": "=HYPERLINK(\"http://x\")"})
    assert ";=HYPER" not in admin.get("/admin/employees/export.csv").text
    feuille = load_workbook(BytesIO(admin.get("/admin/employees/export.xlsx").data)).active
    assert not [c.value for l in feuille.iter_rows() for c in l if c.data_type == "f"]


def test_statistiques_issues_de_la_base(donnees):
    r = resume(date(2026, 3, 1), date(2026, 3, 31))
    assert (r["presences"], r["retards"], r["absences"], r["travail"]) == (1, 1, 1, 420)
    g = donnees.get("/api/admin/statistiques?debut=2026-03-01&fin=2026-03-31").json
    assert sum(g["periode"]["retards"]) == 1 and sum(g["mois"]["absences"]) == 1 and g["repartition"]["valeurs"] == [0, 1, 0, 1]


def test_semaines_de_deux_annees_distinctes(donnees):
    assert len(graphiques(date(2025, 3, 3), date(2026, 3, 31))["periode"]["etiquettes"]) == 57


@pytest.mark.parametrize("requete", ["type=mensuel&debut=2020-01-01&fin=2026-01-01", "type=individuel", "type=mensuel&debut=2026-03-31&fin=2026-03-01"])
def test_rapport_parametres_limites(admin, requete):
    assert admin.get("/admin/reports?" + requete).status_code == 200
    assert admin.get("/admin/reports?type=inconnu").status_code == 404
