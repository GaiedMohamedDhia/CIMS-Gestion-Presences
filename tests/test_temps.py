"""Pointage, retards, absences, autorisations, conges et notifications."""
from datetime import date, datetime

import pytest

from cims.extensions import db
from cims.models import Absence, ActivityLog, Attendance, Authorization, EmailLog, LeaveRequest, Notification, WorkSchedule
from cims.services.absences import detecter_absences, rappeler_justifications
from cims.services.demandes import solde
from conftest import compte, image, message, pdf

X = pytest.mark.exigence


def jour(u="fatima", d=date(2026, 3, 3)):
    return Attendance.query.filter_by(user_id=compte(u).id, date=d).populate_existing().first()


@X(14)
def test_arrivee_heure_du_serveur(heure, fatima):
    assert "08:30" in message(fatima, fatima.post("/employee/pointage/arrivee", data={"time": "06:00", "check_in": "2020-01-01"}))
    assert jour().check_in == datetime(2026, 3, 3, 8, 30) and jour().statut == "present"


@X(15)
@X(18)
def test_depart_et_heures_travaillees(heure, fatima):
    fatima.post("/employee/pointage/arrivee")
    heure(2026, 3, 3, 18, 0)
    assert "8 h 30" in message(fatima, fatima.post("/employee/pointage/depart"))
    assert (jour().travail_minutes, jour().supp_minutes) == (510, 60)       # 9 h 30 moins 1 h de pause ; 7 h 30 attendues


@X(18)
def test_pauses_pointees(heure, fatima):
    fatima.post("/employee/pointage/arrivee")
    heure(2026, 3, 3, 12, 0)
    fatima.post("/employee/pointage/pause", data={"genre": "dejeuner"})
    heure(2026, 3, 3, 12, 30)
    fatima.post("/employee/pointage/reprise")
    heure(2026, 3, 3, 17, 0)
    fatima.post("/employee/pointage/depart")
    assert (jour().pause_minutes, jour().travail_minutes) == (30, 480)


@X(18)
def test_depart_pendant_une_pause(heure, fatima):
    fatima.post("/employee/pointage/arrivee")
    heure(2026, 3, 3, 16, 0)
    fatima.post("/employee/pointage/pause", data={"genre": "cafe"})
    heure(2026, 3, 3, 17, 0)
    fatima.post("/employee/pointage/depart")
    assert (jour().pause_minutes, jour().pause_debut, jour().travail_minutes) == (60, None, 450)


@X(16)
def test_double_pointage_refuse(heure, fatima):
    fatima.post("/employee/pointage/arrivee")
    assert "déjà enregistrée" in message(fatima, fatima.post("/employee/pointage/arrivee"))
    heure(2026, 3, 3, 17, 0)
    fatima.post("/employee/pointage/depart")
    assert "déjà enregistré" in message(fatima, fatima.post("/employee/pointage/depart"))
    assert Attendance.query.count() == 1


@X(16)
def test_contrainte_unique_en_base(app, heure, fatima):
    fatima.post("/employee/pointage/arrivee")
    db.session.add(Attendance(user_id=compte("fatima").id, date=date(2026, 3, 3), check_in=datetime(2026, 3, 3, 9)))
    with pytest.raises(db.exc.IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_depart_ou_pause_sans_arrivee(heure, fatima):
    assert "Pointez d'abord" in message(fatima, fatima.post("/employee/pointage/depart"))
    fatima.post("/employee/pointage/pause", data={"genre": "cafe"})
    fatima.post("/employee/pointage/inconnu")
    assert Attendance.query.count() == 0


@X(17)
@pytest.mark.parametrize("h,m,retard", [(8, 29, 0), (8, 30, 0), (8, 31, 1), (9, 15, 45)])
def test_retard_et_tolerance(heure, fatima, h, m, retard):
    heure(2026, 3, 3, h, m)
    fatima.post("/employee/pointage/arrivee")
    assert jour().retard_minutes == retard and jour().statut == ("en_retard" if retard else "present")
    assert EmailLog.query.filter_by(modele="retard").count() == (1 if retard else 0)


def test_depart_anticipe_et_teletravail(heure, fatima, ali):
    fatima.post("/employee/pointage/arrivee")
    ali.post("/employee/pointage/arrivee", data={"teletravail": "1"})
    heure(2026, 3, 3, 16, 0)
    fatima.post("/employee/pointage/depart")
    assert (jour().statut, jour().anticipe_minutes) == ("depart_anticipe", 60) and jour("ali").statut == "teletravail"


def test_weekend_et_jour_ferie(heure, fatima):
    heure(2026, 3, 7, 11, 0)        # samedi
    fatima.post("/employee/pointage/arrivee")
    heure(2026, 3, 7, 13, 0)
    fatima.post("/employee/pointage/depart")
    assert (jour(d=date(2026, 3, 7)).retard_minutes, jour(d=date(2026, 3, 7)).supp_minutes) == (0, 120)
    heure(2026, 3, 20, 15, 0)       # fete de l'Independance
    fatima.post("/employee/pointage/arrivee")
    assert jour(d=date(2026, 3, 20)).retard_minutes == 0


def test_horaire_special_ramadan(heure, admin, fatima):
    r = admin.post("/admin/schedules/save", data={"nom": "Ramadan", "heure_debut": "09:30", "heure_fin": "14:30", "tolerance_minutes": "5",
                                                  "jours": list("01234"), "special": "1", "date_debut": "2026-02-18", "date_fin": "2026-03-19"})
    assert "enregistré" in message(admin, r)
    heure(2026, 3, 3, 9, 30)
    fatima.post("/employee/pointage/arrivee")
    assert jour().retard_minutes == 0


@X(19)
def test_pointage_collectif(heure, admin):
    ids = [compte("fatima").id, compte("ali").id]
    base = {"date": "2026-03-03", "mode": "presence", "time": "08:30", "motif": "Pointeuse en panne"}
    assert admin.post("/admin/bulk-attendance", json={**base, "time": "", "ids": ids}).status_code == 400
    assert admin.post("/admin/bulk-attendance", json={**base, "ids": []}).status_code == 400
    r = admin.post("/admin/bulk-attendance", json={**base, "ids": ids[:1]}).json
    assert r["reussis"] == 1 and jour().source == "collectif"
    r = admin.post("/admin/bulk-attendance", json={**base, "ids": ids}).json
    assert r["reussis"] == 1 and r["refus"][0]["raison"] == "Une présence existe déjà pour cette date."
    assert ActivityLog.query.filter_by(action="pointage_collectif").count() == 2


@X(19)
def test_absences_collectives(heure, admin):
    ids = [compte("fatima").id, compte("ali").id]
    assert admin.post("/admin/bulk-attendance", json={"date": "2026-03-02", "mode": "absence", "ids": ids}).status_code == 400, "motif obligatoire"
    r = admin.post("/admin/bulk-attendance", json={"date": "2026-03-02", "mode": "absence", "motif": "Non prévenu", "ids": ids}).json
    assert r["reussis"] == 2 and Absence.query.count() == 2
    assert admin.post("/admin/bulk-attendance", json={"date": "2026-03-01", "mode": "absence", "motif": "Non prévenu", "ids": ids}).json["reussis"] == 0


def test_correction_avec_motif_et_audit(heure, admin, fatima):
    fatima.post("/employee/pointage/arrivee")
    corps = {"employee_id": compte("fatima").id, "date": "2026-03-03", "time": "08:15", "depart": "17:00", "remplacer": "1"}
    assert "Motif" in message(admin, admin.post("/admin/record-presence", data=corps))
    assert jour().check_in.hour == 8 and jour().check_in.minute == 30
    admin.post("/admin/record-presence", data={**corps, "motif": "Oubli de pointage"})
    assert f"{jour().check_in:%H:%M}" == "08:15"
    trace = ActivityLog.query.filter_by(action="presence_correction").one()
    assert "08:30" in trace.detail and "08:15" in trace.detail and "Oubli de pointage" in trace.detail
    for faux in ({"date": "2026-03-04"}, {"depart": "07:00"}, {"time": "xx"}, {"pause": "600"}, {"employee_id": "999"}):
        admin.post("/admin/record-presence", data={**corps, "motif": "Essai invalide", **faux})
    assert f"{jour().check_in:%H:%M}" == "08:15" and Attendance.query.count() == 1


@X(20)
def test_declaration_absence(heure, admin, fatima):
    corps = {"employee_id": compte("fatima").id, "date": "2026-03-02", "motif": "Non prévenu"}
    assert "enregistrée" in message(admin, admin.post("/admin/record-absence", data=corps))
    assert "existe déjà" in message(admin, admin.post("/admin/record-absence", data=corps))
    assert EmailLog.query.filter_by(modele="absence").count() == 1
    assert "2 mars 2026" in fatima.get("/employee/absences").text
    for d in ("2026-03-04", "2026-03-01", "n'importe quoi"):
        admin.post("/admin/record-absence", data={**corps, "date": d})
    assert Absence.query.count() == 1


def test_absence_refusee_si_present(heure, admin, fatima):
    fatima.post("/employee/pointage/arrivee")
    assert "a pointé" in message(admin, admin.post("/admin/record-absence", data={"employee_id": compte("fatima").id, "date": "2026-03-03", "motif": "Non prévenu"}))


def test_detection_automatique_sans_doublon(app, heure, fatima):
    heure(2026, 3, 3, 9, 0)
    assert detecter_absences() == 0
    fatima.post("/employee/pointage/arrivee")
    heure(2026, 3, 3, 12, 0)
    assert detecter_absences() == 1 and detecter_absences() == 0
    assert Absence.query.one().user_id == compte("ali").id
    heure(2026, 3, 9, 7, 0)         # rattrapage de mercredi, jeudi et vendredi, sans le week-end
    assert detecter_absences() == 6


def test_pointage_tardif_retire_l_absence_automatique(heure, ali):
    heure(2026, 3, 3, 12, 0)
    detecter_absences()
    ali.post("/employee/pointage/arrivee")
    assert Absence.query.filter_by(user_id=compte("ali").id).count() == 0 and jour("ali").statut == "en_retard"


@X(21)
@X(22)
def test_justificatif_et_validation(app, heure, admin, fatima):
    admin.post("/admin/record-absence", data={"employee_id": compte("fatima").id, "date": "2026-03-02", "motif": "Non prévenu"})
    a = Absence.query.one()
    page = message(fatima, fatima.post(f"/employee/absences/{a.id}/justifier",
                                       data={"explication": "Consultation confidentielle", "fichier": (pdf(), "../../certificat.pdf")}))
    assert "envoyée" in page
    db.session.refresh(a)
    assert a.statut == "en_attente" and a.fichier_nom == "certificat.pdf" and (app.config["DOSSIER_PRIVE"] / "absences" / a.fichier).is_file()
    r = admin.get(f"/pieces/absences/{a.id}")
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    r.close()
    assert "Commentaire" in message(admin, admin.post(f"/admin/absences/{a.id}/decision", data={"decision": "refusee"}))
    admin.post(f"/admin/absences/{a.id}/decision", data={"decision": "justifiee", "commentaire": "Vu"})
    db.session.refresh(a)
    assert a.statut == "justifiee" and a.decide_par_id == compte("admin").id
    assert EmailLog.query.filter_by(modele="absence_decision").count() == 1
    partout = " ".join(x.detail for x in ActivityLog.query) + " ".join(e.corps for e in EmailLog.query)
    assert "Consultation confidentielle" not in partout
    assert "déjà justifiée" in message(fatima, fatima.post(f"/employee/absences/{a.id}/justifier", data={"explication": "encore une fois"}))


@X(21)
@pytest.mark.parametrize("contenu,nom", [(b"MZ\x00", "virus.pdf"), (b"<html>", "page.html"), (b"%PDF-1.4 tronque", "a.pdf"),
                                         (b"%PDF-1.4 /JavaScript (x) %%EOF", "a.pdf"), (b"x" * (5 * 1024 * 1024 + 1), "gros.pdf")],
                         ids=["programme", "html", "tronque", "javascript", "trop_gros"])
def test_justificatif_refuse(app, heure, admin, fatima, contenu, nom):
    from io import BytesIO
    admin.post("/admin/record-absence", data={"employee_id": compte("fatima").id, "date": "2026-03-02", "motif": "Non prévenu"})
    fatima.post("/employee/absences/1/justifier", data={"explication": "Explication valable", "fichier": (BytesIO(contenu), nom)})
    assert Absence.query.one().statut == "a_justifier" and not list((app.config["DOSSIER_PRIVE"] / "absences").glob("*.*"))


def test_annulation_absence_tracee(heure, admin):
    admin.post("/admin/record-absence", data={"employee_id": compte("fatima").id, "date": "2026-03-02", "motif": "Non prévenu"})
    admin.post("/admin/absences/1/annuler", data={})
    assert Absence.query.count() == 1
    admin.post("/admin/absences/1/annuler", data={"motif": "Erreur de saisie"})
    assert Absence.query.count() == 0 and ActivityLog.query.filter(ActivityLog.detail.contains("Erreur de saisie")).count() == 1


def test_rappel_unique(heure, admin):
    admin.post("/admin/record-absence", data={"employee_id": compte("fatima").id, "date": "2026-03-02", "motif": "Non prévenu"})
    Absence.query.one().created_at = datetime(2026, 3, 3, 9)
    heure(2026, 3, 12, 9, 0)
    assert rappeler_justifications() == 1 and rappeler_justifications() == 0


SORTIE = {"date": "2026-03-04", "heure_debut": "08:30", "heure_fin": "10:00", "motif": "Démarche administrative"}


@X(23)
def test_demande_autorisation(heure, fatima):
    assert "envoyée" in message(fatima, fatima.post("/employee/authorizations/new", data={**SORTIE, "fichier": (image(), "p.png")}))
    a = Authorization.query.one()
    assert (a.statut, a.duree_minutes) == ("en_attente", 90) and a.fichier
    assert Notification.query.filter_by(user_id=compte("admin").id, categorie="autorisation").count() == 1
    for faux in ({}, {"date": "2026-03-02"}, {"heure_fin": "08:00"}, {"motif": ""}, {"date": "2026-03-07"}):
        fatima.post("/employee/authorizations/new", data={**SORTIE, **faux})
    assert Authorization.query.count() == 1


@X(24)
def test_acceptation_autorisation(heure, admin, fatima):
    fatima.post("/employee/authorizations/new", data=SORTIE)
    admin.post("/admin/authorization/1/respond", data={"action": "acceptee"})
    a = db.session.get(Authorization, 1, populate_existing=True)
    assert a.statut == "acceptee" and a.decide_le
    assert "déjà été traitée" in message(admin, admin.post("/admin/authorization/1/respond", data={"action": "refusee", "commentaire": "non"}))
    heure(2026, 3, 4, 10, 0)
    fatima.post("/employee/pointage/arrivee")
    assert jour(d=date(2026, 3, 4)).statut == "autorise" and jour(d=date(2026, 3, 4)).retard_minutes == 0
    assert EmailLog.query.filter_by(modele="autorisation_decision").count() == 1


@X(25)
def test_refus_autorisation(heure, admin, fatima):
    fatima.post("/employee/authorizations/new", data=SORTIE)
    admin.post("/admin/authorization/1/respond", data={"action": "refusee"})
    assert db.session.get(Authorization, 1, populate_existing=True).statut == "en_attente"
    admin.post("/admin/authorization/1/respond", data={"action": "refusee", "commentaire": "Réunion prévue"})
    assert db.session.get(Authorization, 1, populate_existing=True).statut == "refusee"
    assert "Réunion prévue" in fatima.get("/employee/authorizations").text


def test_annulation_demande(heure, fatima, ali):
    fatima.post("/employee/authorizations/new", data=SORTIE)
    assert ali.post("/employee/authorizations/1/cancel").status_code == 404
    fatima.post("/employee/authorizations/1/cancel")
    assert Authorization.query.one().statut == "annulee"


CONGE = {"type_id": "1", "date_debut": "2026-03-18", "date_fin": "2026-03-24", "motif": "Vacances"}


@X(26)
def test_demande_conge(heure, fatima):
    assert fatima.get("/api/jours-ouvrables?debut=2026-03-18&fin=2026-03-24").json["jours"] == 4
    assert "4 jour" in message(fatima, fatima.post("/employee/leaves/new", data=CONGE))      # sans week-end ni le 20 mars ferie
    assert LeaveRequest.query.one().jours == 4 and solde(compte("fatima"))["disponible"] == 22
    for faux in ({}, {"date_debut": "2026-04-10", "date_fin": "2026-04-01"}, {"date_debut": "2026-03-28", "date_fin": "2026-03-29"},
                 {"date_debut": "2026-04-13", "date_fin": "2026-07-01"}, {"type_id": "2", "date_debut": "2026-04-13", "date_fin": "2026-04-14"},
                 {"type_id": "99", "date_debut": "2026-04-13", "date_fin": "2026-04-14"}):
        fatima.post("/employee/leaves/new", data={**CONGE, **faux})
    assert LeaveRequest.query.count() == 1, "chevauchement, inversion, week-end, solde, justificatif et type inconnu sont refuses"


@X(27)
def test_validation_conge(heure, admin, fatima):
    fatima.post("/employee/leaves/new", data=CONGE)
    admin.post("/admin/leave/1/respond", data={"action": "acceptee", "commentaire": "Bon repos"})
    assert LeaveRequest.query.populate_existing().one().statut == "acceptee" and solde(compte("fatima"))["pris"] == 4
    heure(2026, 3, 18, 8, 30)
    assert "en congé" in message(fatima, fatima.post("/employee/pointage/arrivee"))
    heure(2026, 3, 18, 12, 0)
    detecter_absences()
    assert Absence.query.filter_by(user_id=compte("fatima").id, date=date(2026, 3, 18)).count() == 0
    assert EmailLog.query.filter_by(modele="conge_decision").count() == 1


@X(27)
def test_refus_conge_et_solde_modifie(heure, admin, fatima):
    fatima.post("/employee/leaves/new", data=CONGE)
    compte("fatima").profile.solde_annuel = 2
    db.session.commit()
    assert "insuffisant" in message(admin, admin.post("/admin/leave/1/respond", data={"action": "acceptee"}))
    admin.post("/admin/leave/1/respond", data={"action": "refusee", "commentaire": "Solde insuffisant"})
    assert LeaveRequest.query.populate_existing().one().statut == "refusee" and solde(compte("fatima"))["pris"] == 0


@X(28)
def test_notifications(heure, admin, fatima, ali):
    admin.post("/admin/record-absence", data={"employee_id": compte("fatima").id, "date": "2026-03-02", "motif": "Non prévenu"})
    d = fatima.get("/api/notifications").json
    assert d["non_lues"] == 1 and ali.get("/api/notifications").json["non_lues"] == 0
    numero = d["dernieres"][0]["id"]
    assert ali.post(f"/notifications/{numero}/lire").status_code == 404
    assert fatima.post(f"/notifications/{numero}/lire", headers={"X-Requested-With": "fetch"}).json["success"]
    assert fatima.get("/api/notifications").json["non_lues"] == 0
    admin.post("/admin/record-absence", data={"employee_id": compte("fatima").id, "date": "2026-02-27", "motif": "Non prévenu"})
    fatima.post("/notifications/tout-lire")
    assert fatima.get("/api/notifications").json["non_lues"] == 0 and "27/02/2026" in fatima.get("/notifications").text


def test_calendriers(heure, admin, fatima, ali):
    fatima.post("/employee/pointage/arrivee")
    ali.post("/employee/leaves/new", data=CONGE)
    q = "/api/calendrier?start=2026-03-01T00:00:00&end=2026-03-31T00:00:00"
    miens = [e["title"] for e in fatima.get(q).json]
    assert "Présent" in miens and "Fête de l'Indépendance" in miens and not any("ongé" in t for t in miens)
    tous = [e["title"] for e in admin.get(q + "&vue=presences").json]
    assert "1 présent(s)" in tous and any("Ali Ben Ali" in t for t in tous)
    assert admin.get("/api/calendrier?start=1900-01-01&end=2100-01-01").status_code == 400


def test_un_seul_horaire_special_a_la_fois(admin):
    corps = {"heure_debut": "09:00", "heure_fin": "14:00", "jours": ["0"], "special": "1", "date_debut": "2026-05-01", "date_fin": "2026-05-31"}
    admin.post("/admin/schedules/save", data={"nom": "A", **corps, "nom": "Spécial A"})
    admin.post("/admin/schedules/save", data={**corps, "nom": "Spécial B"})
    assert WorkSchedule.query.filter_by(special=True).count() == 1
