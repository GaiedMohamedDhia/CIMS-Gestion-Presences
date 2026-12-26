"""V3 : double pointage, verification, pauses, terminaux, signatures, documents, droits et journal."""
import re
from datetime import date, datetime, timedelta
from io import BytesIO

import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader

from cims import create_app
from cims.extensions import db
from cims.models import (Absence, ActivityLog, AdminSignature, Attendance, AttendanceCheck, AttendanceCorrection, AttendanceEvent,
                         BiometricDevice, Break, Department, EmailLog, LeaveDecision, LeaveRequest, Notification, SignedDocument, User,
                         WorkSchedule)
from cims.services import terminaux
from cims.services.absences import cloturer_delais, detecter_absences
from cims.services.demarrage import passer_en_v3, taches
from cims.services.reglages import definir, reglage
from cims.utils.fichiers import lire_prive
from conftest import client, compte, configuration, image, message, pdf

X = pytest.mark.exigence
J = date(2026, 3, 3)


@pytest.fixture(autouse=True)
def depuis_mars(app):
    """La base des tests est creee a la date reelle ; les scenarios se passent en mars 2026."""
    definir("double_pointage_depuis", "2026-03-01")
    db.session.commit()


def presence(u="fatima", d=J):
    return Attendance.query.filter_by(user_id=compte(u).id, date=d).populate_existing().first()


def controle(u="fatima", d=J):
    return AttendanceCheck.query.filter_by(user_id=compte(u).id, date=d).populate_existing().first()


def signature_png(couleur="#102347"):
    toile = Image.new("RGB", (600, 200), "white")
    ImageDraw.Draw(toile).line([(40, 150), (180, 40), (300, 160), (540, 60)], fill=couleur, width=9)
    sortie = BytesIO()
    toile.save(sortie, "PNG")
    return BytesIO(sortie.getvalue())


def signer(c, autoriser="1"):
    return message(c, c.post("/admin/signature/save", data={"nom": "Ada Admin", "fonction": "Directrice RH", "autoriser": autoriser,
                                                            "signature": (signature_png(), "s.png"), "cachet": (signature_png("#A01020"), "c.png")}))


@pytest.fixture
def simulateur(heure, admin):
    admin.post("/admin/terminals/save", data={"nom": "Entrée", "genre": "simulateur", "synchro_auto": "1"})
    for u, i in (("fatima", "101"), ("ali", "102")):
        assert "associé" in message(admin, admin.post("/admin/terminals/1/associate", data={"employee_id": compte(u).id, "identifiant": i, "consentement": "1"}))
    return db.session.get(BiometricDevice, 1)


def passer(admin, identifiant, h, m=0, sens="arrivee", jour="2026-03-03"):
    r = admin.post("/admin/terminals/1/simulate", data={"identifiant": identifiant, "date": jour, "heure": f"{h:02}:{m:02}", "sens": sens})
    assert "préparé" in message(admin, r)
    return message(admin, admin.post("/admin/terminals/1/synchroniser"))


def texte_pdf(document):
    lecteur = PdfReader(BytesIO(lire_prive("documents", document.fichier)))
    return " ".join(p.extract_text() for p in lecteur.pages).replace("\n", " "), sum(len(p.images) for p in lecteur.pages)


# --- Double pointage ------------------------------------------------------------------------------------------------

@X(41)
def test_deux_pointages_concordants(simulateur, heure, admin, fatima):
    fatima.post("/employee/pointage/arrivee")
    assert controle().statut == "en_attente", "un passage manquant n'est pas une fraude"
    heure(2026, 3, 3, 8, 45)
    assert "1 nouveau" in passer(admin, "101", 8, 33)
    c = controle()
    assert (c.statut, c.ecart_minutes, c.simule) == ("confirmee", 3, True)
    assert presence().check_in == datetime(2026, 3, 3, 8, 33) and presence().retard_minutes == 3, "l'heure du terminal fait foi"
    assert Attendance.query.count() == 1 and AttendanceEvent.query.count() == 2
    assert AttendanceEvent.query.filter_by(source="application").one().instant == datetime(2026, 3, 3, 8, 30), "original conserve"
    assert AttendanceCorrection.query.filter_by(geste="Heure du terminal retenue").count() == 1
    assert "0 nouveau" in message(admin, admin.post("/admin/terminals/1/synchroniser")), "aucun doublon"


@X(41)
def test_ecart_important_signale(simulateur, heure, admin, fatima):
    fatima.post("/employee/pointage/arrivee")
    heure(2026, 3, 3, 10, 0)
    passer(admin, "101", 9, 45)
    assert controle().statut == "anomalie" and "Écart" in controle().note and presence().retard_minutes == 75
    page = admin.get("/admin/verification?vue=a_traiter").text
    assert "Fatima Zahra" in page and "Anomalie détectée" in page


@X(41)
def test_terminal_seul_puis_application(simulateur, heure, admin, ali):
    heure(2026, 3, 3, 8, 40)
    passer(admin, "102", 8, 25)
    assert controle("ali").statut == "biometrique_seul" and presence("ali").source == "terminal"
    ali.post("/employee/pointage/arrivee")
    assert controle("ali").statut == "confirmee" and Attendance.query.count() == 1 and presence("ali").check_in.minute == 25


@X(42)
def test_confirmation_par_l_administrateur(heure, admin, fatima):
    fatima.post("/employee/pointage/arrivee")
    adresse = f"/admin/verification/{compte('fatima').id}/2026-03-03"
    heure(2026, 3, 3, 11, 0)
    assert "Motif" in message(admin, admin.post(adresse + "/confirmer")), "motif obligatoire"
    admin.post(adresse + "/confirmer", data={"motif": "Vue par la responsable", "arrivee": "09:10"})
    c = controle()
    assert c.statut == "validee_manuellement" and c.decide_par_id == compte("admin").id and presence().retard_minutes == 40
    h = AttendanceCorrection.query.one()
    assert "08:30" in h.avant and "09:10" in h.apres
    assert "Vue par la responsable" in admin.get(adresse).text


@X(42)
def test_fausse_declaration_transformee_en_absence(heure, admin, fatima):
    signer(admin)
    fatima.post("/employee/pointage/arrivee")
    adresse = f"/admin/verification/{compte('fatima').id}/2026-03-03"
    message(admin, admin.post(adresse + "/absence", data={"motif": "Absente du bureau", "commentaire": "Constaté sur place"}))
    a = Absence.query.one()
    assert presence() is None and a.statut == "a_justifier" and a.confirmee_le and controle().statut == "absence_confirmee"
    assert AttendanceEvent.query.count() == 1, "le pointage original reste"
    d = SignedDocument.query.filter_by(genre="absence").one()
    contenu, images = texte_pdf(d)
    for attendu in ("Fatima Zahra", "Absente du bureau", "Arrivée 08:30", d.reference, "Ada Admin", "Directrice RH", "08:30 – 17:00"):
        assert attendu in contenu, attendu
    assert images >= 3 and d.signe, "logo, signature et cachet"
    assert EmailLog.query.filter_by(modele="absence").count() == 1
    assert "déjà confirmée" in message(admin, admin.post(adresse + "/absence", data={"motif": "Absente du bureau"}))
    assert "déjà enregistrée" in message(fatima, fatima.post("/employee/pointage/arrivee")), "l'employe ne peut pas revenir sur la decision"


@X(42)
def test_refus_de_declaration_sans_confirmer_l_absence(heure, admin, fatima):
    fatima.post("/employee/pointage/arrivee")
    admin.post(f"/admin/verification/{compte('fatima').id}/2026-03-03/refuser", data={"motif": "Personne ne l'a vue"})
    assert controle().statut == "declaration_refusee" and Absence.query.one().confirmee_le is None and not SignedDocument.query.count()


@X(41)
def test_panne_du_terminal_n_invente_pas_d_absence(simulateur, heure, admin):
    message(admin, admin.post("/admin/terminals/1/panne"))
    page = message(admin, admin.post("/admin/terminals/1/synchroniser"))
    assert "ne répond pas" in page
    heure(2026, 3, 3, 12, 0)
    assert detecter_absences() == 0 and detecter_absences() == 0
    assert Notification.query.filter_by(titre="Terminal biométrique sans réponse").count() == 1
    assert "ne répond plus" in admin.get("/admin/verification").text
    admin.post("/admin/terminals/1/panne")
    admin.post("/admin/terminals/1/synchroniser")
    assert detecter_absences() == 2, "les absences sont constatees des que le terminal repond"


@X(41)
def test_nouveau_pointage_apres_decision(simulateur, heure, admin, fatima):
    fatima.post("/employee/pointage/arrivee")
    heure(2026, 3, 3, 9, 30)
    admin.post(f"/admin/verification/{compte('fatima').id}/2026-03-03/confirmer", data={"motif": "Vue au bureau"})
    passer(admin, "101", 9, 0)
    assert controle().statut == "validee_manuellement" and controle().a_revoir and presence().check_in.hour == 8


@X(41)
def test_depart_deduit_du_dernier_passage(simulateur, heure, admin):
    heure(2026, 3, 3, 17, 30)
    passer(admin, "101", 8, 30, "inconnu")
    passer(admin, "101", 12, 30, "inconnu")
    passer(admin, "101", 17, 5, "inconnu")
    assert (presence().check_in.hour, presence().check_out) == (8, datetime(2026, 3, 3, 17, 5))


def test_double_pointage_desactive(heure, admin, fatima):
    definir("double_pointage", False)
    db.session.commit()
    fatima.post("/employee/pointage/arrivee")
    assert presence() and controle() is None and admin.get("/admin/verification").status_code == 200


# --- Terminaux ------------------------------------------------------------------------------------------------------

class FauxZkteco:
    """Imite l'interface COM du SDK officiel ; aucun appareil n'est utilise."""
    lignes = [("101", 1, 0, 2026, 3, 3, 8, 20, 5, 0), ("999", 1, 1, 2026, 3, 3, 17, 1, 0, 0)]

    def __init__(self, repond=True):
        self.repond, self.reste, self.appels = repond, list(self.lignes), []

    def SetCommPassword(self, cle): self.appels.append(("cle", cle))                 # noqa: E704,N802
    def Connect_Net(self, ip, port): self.appels.append((ip, port)); return self.repond      # noqa: E702,E704,N802
    def GetSerialNumber(self, n): return "SN-42", True                               # noqa: E704,N802
    def EnableDevice(self, n, oui): self.appels.append(("actif", oui))               # noqa: E704,N802
    def ReadGeneralLogData(self, n): return True                                     # noqa: E704,N802
    def SSR_GetGeneralLogData(self, n): return (*self.reste.pop(0), True) if self.reste else ("", 0, 0, 0, 0, 0, 0, 0, 0, 0, False)   # noqa: E704,N802
    def Disconnect(self): self.appels.append("fin")                                  # noqa: E704,N802


@X(43)
def test_lecture_zkteco_avec_un_faux_sdk(monkeypatch, heure, admin):
    heure(2026, 3, 3, 18, 0)
    assert "réseau local" in message(admin, admin.post("/admin/terminals/save", data={"nom": "Hall", "genre": "zkteco", "adresse_ip": "8.8.8.8"}))
    admin.post("/admin/terminals/save", data={"nom": "Hall", "genre": "zkteco", "adresse_ip": "192.168.1.201", "cle_communication": "77"})
    admin.post("/admin/terminals/1/associate", data={"employee_id": compte("fatima").id, "identifiant": "101", "consentement": "1"})
    faux = FauxZkteco()
    monkeypatch.setattr(terminaux, "_objet_zkteco", lambda: faux)
    assert "2 nouveau" in message(admin, admin.post("/admin/terminals/1/synchroniser"))
    assert ("cle", 77) in faux.appels and faux.appels[-2:] == [("actif", True), "fin"], "le terminal est toujours rendu a l'usage"
    assert presence().check_in == datetime(2026, 3, 3, 8, 20, 5) and db.session.get(BiometricDevice, 1).numero_serie == "SN-42"
    page = message(admin, admin.post("/admin/terminals/1/associate", data={"employee_id": compte("ali").id, "identifiant": "999", "consentement": "1"}))
    assert "1 pointage" in page and controle("ali").statut == "anomalie", "sortie sans entree"
    monkeypatch.setattr(terminaux, "_objet_zkteco", lambda: FauxZkteco(False))
    assert "ne répond pas" in message(admin, admin.post("/admin/terminals/1/tester"))
    assert db.session.get(BiometricDevice, 1, populate_existing=True).etat == "erreur"


@X(43)
def test_import_de_fichiers(heure, admin):
    heure(2026, 3, 3, 18, 0)
    admin.post("/admin/terminals/save", data={"nom": "Annexe", "genre": "fichier"})
    admin.post("/admin/terminals/1/associate", data={"employee_id": compte("fatima").id, "identifiant": "101", "consentement": "1"})
    brut = "      101\t2026-03-03 08:31:00\t1\t0\t1\t0\n      101\t2026-03-03 17:02:00\t1\t1\t1\t0\nligne illisible\n"
    r = message(admin, admin.post("/admin/terminals/1/import", data={"fichier": (BytesIO(brut.encode()), "attlog.dat")}))
    assert "2 pointage(s) importé(s)" in r and "1 ligne(s) écartée(s)" in r
    assert (presence().retard_minutes, presence().check_out.hour) == (1, 17)
    csv = "Matricule;Date;Sens\n101;03/03/2026 08:31:00;Entrée\n101;02/03/2026 08:15;Entrée\n"
    r = message(admin, admin.post("/admin/terminals/1/import", data={"fichier": (BytesIO(csv.encode("cp1252")), "export.csv")}))
    assert "1 pointage(s) importé(s), 1 déjà connu(s)" in r
    for contenu, nom in ((b"MZ", "a.exe"), (b"", "vide.csv"), (b"PK", "faux.xlsx")):
        admin.post("/admin/terminals/1/import", data={"fichier": (BytesIO(contenu), nom)})
    assert AttendanceEvent.query.count() == 3


@X(43)
def test_simulateur_interdit_en_production(app, heure, admin):
    app.config["ENVIRONNEMENT"] = "production"
    admin.post("/admin/terminals/save", data={"nom": "Entrée", "genre": "simulateur"})
    assert BiometricDevice.query.count() == 0 and "Simulateur" not in admin.get("/admin/terminals").text


@X(43)
def test_simulateur_clairement_identifie(simulateur, admin, fatima, heure):
    fatima.post("/employee/pointage/arrivee")
    passer(admin, "101", 8, 30)
    assert "Aucun appareil n’est connecté" in admin.get("/admin/terminals/1").text and "(simulé)" in fatima.get("/employee/dashboard").text
    assert "empreinte" not in " ".join(c.name for t in db.metadata.sorted_tables for c in t.columns if t.name.startswith("biometric"))


def test_accord_obligatoire(heure, admin):
    admin.post("/admin/terminals/save", data={"nom": "Entrée", "genre": "simulateur"})
    assert "accord" in message(admin, admin.post("/admin/terminals/1/associate", data={"employee_id": compte("ali").id, "identifiant": "5"}))


def test_tache_de_fond(simulateur, heure, admin, fatima):
    fatima.post("/employee/pointage/arrivee")
    admin.post("/admin/terminals/1/simulate", data={"identifiant": "101", "date": "2026-03-03", "heure": "08:30", "sens": "arrivee"})
    heure(2026, 3, 3, 8, 50)
    taches()
    assert controle().statut == "confirmee"


# --- Pauses ---------------------------------------------------------------------------------------------------------

@X(44)
def test_pause_complete(heure, admin, fatima):
    fatima.post("/employee/pointage/arrivee")
    heure(2026, 3, 3, 10, 0)
    assert "Motif" in message(fatima, fatima.post("/employee/pointage/pause")), "motif obligatoire"
    fatima.post("/employee/pointage/pause", data={"genre": "autre"})
    assert Break.query.count() == 0, "« autre » doit etre precise"
    fatima.post("/employee/pointage/pause", data={"genre": "cafe"})
    assert "déjà en cours" in message(fatima, fatima.post("/employee/pointage/pause", data={"genre": "priere"}))
    heure(2026, 3, 3, 10, 12)
    d = admin.get("/api/admin/direct").json
    assert d["stats"]["en_pause"] == 1 and d["pauses"][0]["nom"] == "Fatima Zahra" and d["pauses"][0]["motif"] == "Pause café" and d["pauses"][0]["heure"] == "10:00"
    assert "En pause" in admin.get("/admin/presences").text and "10:00" in fatima.get("/employee/dashboard").text
    assert "0 h 12" in message(fatima, fatima.post("/employee/pointage/reprise"))
    b = Break.query.populate_existing().one()
    assert (b.minutes, b.statut, presence().pause_minutes) == (12, "terminee", 12)
    assert "Aucune pause" in message(fatima, fatima.post("/employee/pointage/reprise"))
    for page in ("/admin/breaks?genre=cafe", "/employee/breaks"):
        assert "Pause café" in (admin if "admin" in page else fatima).get(page).text
    assert ActivityLog.query.filter_by(action="pause").count() == 2


@X(44)
def test_pause_remuneree_non_deduite(heure, admin, fatima):
    admin.post("/admin/settings/presences", data={"detection_absences": "1", "heure_limite_absence": "10:00", "conges_annuels": "26", "rappel_justification_jours": "2",
                                                       "delai_justification_jours": "3", "double_pointage": "1", "ecart_max_minutes": "15", "synchro_minutes": "10", "pauses_remunerees": ["priere"]})
    assert reglage("pauses_remunerees") == "priere"
    fatima.post("/employee/pointage/arrivee")
    for genre, h in (("priere", 12), ("dejeuner", 13)):
        heure(2026, 3, 3, h, 0)
        fatima.post("/employee/pointage/pause", data={"genre": genre})
        heure(2026, 3, 3, h, 30)
        fatima.post("/employee/pointage/reprise")
    heure(2026, 3, 3, 17, 0)
    fatima.post("/employee/pointage/depart")
    assert (presence().pause_minutes, presence().travail_minutes) == (30, 480)


@X(44)
def test_pause_oubliee_la_veille(heure, fatima):
    fatima.post("/employee/pointage/arrivee")
    fatima.post("/employee/pointage/pause", data={"genre": "cafe"})
    heure(2026, 3, 4, 8, 0)
    taches()
    b = Break.query.populate_existing().one()
    assert (b.statut, b.fin, b.minutes) == ("interrompue", None, 0), "aucune duree inventee"


# --- Horaires -------------------------------------------------------------------------------------------------------

HORAIRES = {"mode_horaire": "auto", "normal_debut": "08:30", "normal_fin": "17:00", "normal_tolerance": "0", "ramadan_du": "2026-02-18",
            "ramadan_au": "2026-03-19", "ramadan_debut": "09:00", "ramadan_fin": "15:00", "ramadan_tolerance": "0"}


@X(45)
@pytest.mark.parametrize("h,m,retard", [(9, 0, 0), (9, 1, 1)])
def test_horaire_du_ramadan(heure, admin, fatima, h, m, retard):
    assert "enregistrés" in message(admin, admin.post("/admin/settings/horaires/save", data=HORAIRES))
    assert WorkSchedule.query.filter_by(ramadan=True).count() == 1 and "Mode Ramadan" in fatima.get("/employee/dashboard").text
    heure(2026, 3, 3, h, m)
    fatima.post("/employee/pointage/arrivee")
    assert presence().retard_minutes == retard
    if retard:
        corps = EmailLog.query.filter_by(modele="retard").one().corps
        assert all(x in corps for x in ("09:00", "09:01", "1 minute", "3 mars 2026")), "heure normale, heure reelle, minutes et date"


@X(45)
def test_mode_horaire_force_et_controles(heure, admin, fatima):
    admin.post("/admin/settings/horaires/save", data={**HORAIRES, "mode_horaire": "normal"})
    heure(2026, 3, 3, 8, 45)
    fatima.post("/employee/pointage/arrivee")
    assert presence().retard_minutes == 15
    for faux in ({"ramadan_fin": "08:00"}, {"ramadan_au": "2026-02-01"}, {"ramadan_au": "2026-06-01"}, {"normal_debut": ""}):
        admin.post("/admin/settings/horaires/save", data={**HORAIRES, **faux})
    assert reglage("mode_horaire") == "normal" and WorkSchedule.query.filter_by(ramadan=True).one().date_fin == date(2026, 3, 19)


# --- Absences et conges ---------------------------------------------------------------------------------------------

@X(46)
def test_dossier_d_absence_complet(heure, admin, fatima, ali):
    signer(admin)
    admin.post("/admin/record-absence", data={"employee_id": compte("fatima").id, "date": "2026-03-02", "motif": "Aucun pointage"})
    a = Absence.query.one()
    e = EmailLog.query.filter_by(modele="absence").one()
    assert a.limite_justification == date(2026, 3, 6) and "Justifier mon absence" in e.corps and "2 mars 2026" in e.corps and "Aucun pointage" in e.corps
    assert Notification.query.filter_by(user_id=compte("fatima").id, categorie="absence").count() == 1
    assert "Absence à justifier" in fatima.get("/employee/dashboard").text and "Justifier mon absence" in fatima.get(f"/employee/absences?justifier={a.id}").text
    fatima.post(f"/employee/absences/{a.id}/justifier", data={"explication": "Grève des transports", "commentaire": "Attestation jointe", "fichier": (pdf(), "a.pdf")})
    admin.post(f"/admin/absences/{a.id}/decision", data={"decision": "en_verification"})
    assert Absence.query.populate_existing().one().statut == "en_verification"
    assert "Commentaire" in message(admin, admin.post(f"/admin/absences/{a.id}/decision", data={"decision": "refusee"}))
    admin.post(f"/admin/absences/{a.id}/decision", data={"decision": "refusee", "commentaire": "Attestation illisible"})
    documents = SignedDocument.query.filter_by(genre="absence").order_by(SignedDocument.id).all()
    assert [d.remplace for d in documents] == [True, False]
    contenu, _ = texte_pdf(documents[1])
    assert all(x in contenu for x in ("Grève des transports", "Attestation illisible", "Justification refusée", "Attestation jointe"))
    e = EmailLog.query.filter_by(modele="absence_decision").one()
    assert e.document_id == documents[1].id and "Attestation illisible" in e.corps and "Grève" not in e.corps
    r = fatima.get(f"/mes-documents/{documents[1].id}")
    assert r.status_code == 200 and r.data.startswith(b"%PDF")
    r.close()
    assert ali.get(f"/mes-documents/{documents[1].id}").status_code == 404
    assert "rouvrir" in message(fatima, fatima.post(f"/employee/absences/{a.id}/justifier", data={"explication": "Nouvelle tentative"}))
    admin.post(f"/admin/absences/{a.id}/relancer")
    assert Absence.query.populate_existing().one().statut == "a_justifier"
    assert "envoyée" in message(fatima, fatima.post(f"/employee/absences/{a.id}/justifier", data={"explication": "Copie lisible"}))


@X(46)
def test_delai_de_justification(heure, admin, fatima):
    admin.post("/admin/record-absence", data={"employee_id": compte("fatima").id, "date": "2026-03-02", "motif": "Aucun pointage"})
    heure(2026, 3, 6, 9, 0)
    assert cloturer_delais() == 0
    heure(2026, 3, 7, 9, 0)
    assert cloturer_delais() == 1 and cloturer_delais() == 0 and Absence.query.one().statut == "non_justifiee"
    assert "délai est dépassé" in message(fatima, fatima.post("/employee/absences/1/justifier", data={"explication": "Trop tard"}))


@X(47)
@pytest.mark.parametrize("decision,titre", [("acceptee", "Congé accepté"), ("refusee", "Congé refusé")])
def test_rapport_de_conge(heure, admin, fatima, decision, titre):
    signer(admin)
    fatima.post("/employee/leaves/new", data={"type_id": "1", "date_debut": "2026-03-10", "date_fin": "2026-03-11", "motif": "Voyage familial"})
    if decision == "refusee":
        admin.post("/admin/leave/1/respond", data={"action": decision})
        assert LeaveRequest.query.one().statut == "en_attente", "motif obligatoire"
    admin.post("/admin/leave/1/respond", data={"action": decision, "commentaire": "Selon le planning"})
    d, trace, e = SignedDocument.query.one(), LeaveDecision.query.one(), EmailLog.query.filter_by(modele="conge_decision").one()
    assert (d.titre, d.signe, trace.decision, trace.document_id, e.document_id) == (titre, True, decision, d.id, d.id)
    contenu, images = texte_pdf(d)
    assert all(x in contenu for x in ("Fatima Zahra", "CIMS-000", "10/03/2026", "11/03/2026", "2 jour", "Selon le planning", "Ada Admin", d.reference)) and images >= 3
    assert "Selon le planning" in e.corps and "Ada Admin" in e.corps and titre in fatima.get("/employee/documents").text


@X(47)
def test_conge_exclu_du_pointage_et_des_absences(heure, admin, fatima):
    fatima.post("/employee/leaves/new", data={"type_id": "1", "date_debut": "2026-03-04", "date_fin": "2026-03-05"})
    admin.post("/admin/leave/1/respond", data={"action": "acceptee"})
    heure(2026, 3, 4, 12, 0)
    f = compte("fatima").id
    ligne = next(e for e in admin.get("/api/employees?date=2026-03-04").json if e["id"] == f)
    assert ligne["statut"] == "conge" and not ligne["saisie"] and not ligne["absence_possible"]
    for mode in ("presence", "absence"):
        r = admin.post("/admin/bulk-attendance", json={"date": "2026-03-04", "mode": mode, "time": "08:30", "motif": "Essai refusé", "ids": [f]}).json
        assert r["reussis"] == 0 and "congé" in r["refus"][0]["raison"]
    admin.post("/admin/record-absence", data={"employee_id": f, "date": "2026-03-04", "motif": "Essai refusé"})
    detecter_absences()
    assert Absence.query.filter_by(user_id=f, date=date(2026, 3, 4)).count() == 0
    assert admin.get("/api/admin/direct").json["stats"]["en_conge"] == 1
    assert any("En congé" in e["title"] for e in fatima.get("/api/calendrier?start=2026-03-01&end=2026-03-31").json)


@X(48)
def test_collectif_present_sans_motif(heure, admin):
    ids = [compte("fatima").id, compte("ali").id]
    r = admin.post("/admin/bulk-attendance", json={"date": "2026-03-03", "mode": "presence", "time": "08:30", "ids": ids}).json
    assert r["reussis"] == 2 and r["faits"] == ["Ali Ben Ali", "Fatima Zahra"] and controle().statut == "validee_manuellement"


@X(48)
def test_collectif_un_rapport_par_absence(heure, admin):
    signer(admin)
    ids = [compte("fatima").id, compte("ali").id]
    assert admin.post("/admin/bulk-attendance", json={"date": "2026-03-03", "mode": "absence", "ids": ids}).status_code == 400
    r = admin.post("/admin/bulk-attendance", json={"date": "2026-03-03", "mode": "absence", "motif": "Aucune nouvelle", "commentaire": "Appel sans réponse", "ids": ids}).json
    documents = SignedDocument.query.filter_by(genre="absence").all()
    assert r["reussis"] == 2 and {d.user_id for d in documents} == set(ids) and len({d.reference for d in documents}) == 2
    assert "Aucune nouvelle (Appel sans réponse)" in texte_pdf(documents[0])[0]
    r = admin.post("/admin/bulk-attendance", json={"date": "2026-03-03", "mode": "presence", "time": "08:30", "ids": ids})
    assert r.status_code == 400 and r.json["champ"] == "motif"


@X(48)
def test_collectif_corrige_une_absence_automatique(heure, admin):
    heure(2026, 3, 3, 12, 0)
    detecter_absences()
    r = admin.post("/admin/bulk-attendance", json={"date": "2026-03-03", "mode": "presence", "time": "08:30", "motif": "Oubli de pointage", "ids": [compte("fatima").id]}).json
    assert r["reussis"] == 1 and presence() and Absence.query.count() == 1


# --- Signature et documents -----------------------------------------------------------------------------------------

@X(49)
def test_document_non_signe_sans_autorisation(heure, admin, fatima):
    assert "enregistrée" in signer(admin, "0")
    admin.post("/admin/record-absence", data={"employee_id": compte("fatima").id, "date": "2026-03-02", "motif": "Aucun pointage"})
    d = SignedDocument.query.one()
    contenu, images = texte_pdf(d)
    assert not d.signe and not d.certificat and "Document non signé" in contenu and images == 1, "seul le logo est imprime"
    assert "Configurez" in message(admin, admin.post(f"/admin/documents/{d.id}/sign"))
    signer(admin)
    assert "Document signé" in message(admin, admin.post(f"/admin/documents/{d.id}/sign"))
    assert SignedDocument.query.filter_by(remplace=False).one().signe


@X(49)
def test_sceau_numerique_et_verification(app, heure, admin, visiteur):
    from cims.services.signatures import sceau_intact
    signer(admin)
    r = admin.get("/admin/reports/export.pdf?type=presences&debut=2026-03-01&fin=2026-03-31")
    d = SignedDocument.query.one()
    assert d.certificat and sceau_intact(r.data) and "non délivré par une autorité" in texte_pdf(d)[0]
    faux = r.data[:-40] + b"\n% ajout\n" + r.data[-40:]
    assert sceau_intact(faux) is False
    page = visiteur.get(f"/verifier/{d.jeton}").text
    assert d.reference in page and "Ada Admin" in page
    assert "identique" in visiteur.post(f"/verifier/{d.jeton}", data={"fichier": (BytesIO(r.data), "a.pdf")}).text
    assert "pas l’original" in visiteur.post(f"/verifier/{d.jeton}", data={"fichier": (BytesIO(faux), "a.pdf")}).text
    assert visiteur.get("/verifier/inconnu").status_code == 404
    cle = (app.config["DOSSIER_INSTANCE"] / "cles" / "sceau.p12").read_bytes()
    assert cle and str(app.config["SECRET_KEY"]).encode() not in cle
    chemin = app.config["DOSSIER_PRIVE"] / "documents" / d.fichier
    chemin.write_bytes(faux)
    assert admin.get(f"/admin/documents/{d.id}").status_code == 404, "un fichier modifie n'est plus servi"


def test_verification_publique_sans_nom_d_employe(heure, admin, visiteur):
    admin.post("/admin/record-absence", data={"employee_id": compte("fatima").id, "date": "2026-03-02", "motif": "Aucun pointage"})
    page = visiteur.get(f"/verifier/{SignedDocument.query.one().jeton}").text
    assert "Zahra" not in page and "Aucun pointage" not in page


@X(49)
def test_images_de_signature_controlees(app, admin, fatima):
    base = {"nom": "Ada Admin", "fonction": "Directrice", "autoriser": "1"}
    vide = BytesIO()
    Image.new("RGB", (300, 100), "white").save(vide, "PNG")
    for envoi in ({"signature": (image("JPEG"), "s.png")}, {"signature": (BytesIO(vide.getvalue()), "s.png")}, {"dessin": "data:image/png;base64,xx"}, {}):
        admin.post("/admin/signature/save", data={**base, **envoi})
    assert AdminSignature.query.count() == 0 and not list((app.config["DOSSIER_PRIVE"] / "signatures").glob("*"))
    signer(admin)
    r = admin.get("/admin/signature/image/signature")
    assert r.mimetype == "image/png" and r.headers["Cache-Control"] == "no-store"
    r.close()
    assert fatima.get("/admin/signature/image/signature").status_code == 403
    admin.post("/admin/signature/delete/signature")
    s = AdminSignature.query.populate_existing().one()
    assert (s.fichier, s.utilisable) == (None, False) and s.cachet and ActivityLog.query.filter_by(action="signature").count() == 2


# --- Droits, comptes et journal ---------------------------------------------------------------------------------------

@X(50)
def test_droits_toutes_les_pages(app):
    from cims.admin import LIBRES, RUBRIQUE
    pages = {r.endpoint[6:] for r in app.url_map.iter_rules() if r.endpoint.startswith("admin.")}
    assert pages == set(RUBRIQUE) | LIBRES


@X(50)
def test_administrateur_aux_droits_limites(app, admin):
    admin.post("/admin/employee/add", data={"prenom": "Sami", "nom": "Second", "email": "sami@test.tn", "genre": "Homme", "role": "admin", "password": "Correct-Cheval7"})
    u = compte("sami")
    assert "Droits" in message(admin, admin.post(f"/admin/administrators/{u.id}/permissions", data={"droits": ["rapports"]}))
    c = client(app, "sami@test.tn")
    assert c.get("/admin/reports").status_code == 200 and c.get("/admin/dashboard").status_code == 200
    for page in ("employees", "audit", "settings", "administrators", "presences", "leaves", "departments", "signature/image/cachet"):
        assert c.get("/admin/" + page).status_code == (404 if "image" in page else 403), page
    assert c.get("/api/employees").status_code == 403 and "Employés</span>" not in c.get("/admin/dashboard").text
    assert not any(r["detail"] != "Page" for r in c.get("/api/recherche?q=fatima").json)
    moi = compte("admin").id
    assert "propres droits" in message(admin, admin.post(f"/admin/administrators/{moi}/permissions", data={"droits": ["rapports"]}))


@X(50)
def test_administrateurs_separes_des_employes(heure, admin):
    a = compte("admin").id
    assert "admin@test.tn" in admin.get("/admin/administrators").text and "admin@test.tn" not in admin.get("/admin/employees").text.split('id="liste"')[1]
    assert a not in [e["id"] for e in admin.get("/api/employees").json] and admin.get("/api/admin/direct").json["stats"]["total"] == 2
    admin.post("/admin/record-absence", data={"employee_id": a, "date": "2026-03-02", "motif": "Essai refusé"})
    admin.post("/admin/bulk-attendance", json={"date": "2026-03-03", "mode": "absence", "motif": "Essai refusé", "ids": [a]})
    heure(2026, 3, 3, 12, 0)
    detecter_absences()
    assert Absence.query.filter_by(user_id=a).count() == 0
    assert "Connexions récentes" in admin.get(f"/admin/administrators/{a}").text


@X(50)
def test_compte_suspendu(app, admin, visiteur, fatima):
    f = compte("fatima").id
    admin.post(f"/admin/employee/{f}/statut", data={"statut": "suspended"})
    assert compte("fatima").libelle_statut == "Suspendu" and fatima.get("/employee/dashboard").status_code == 302
    r = visiteur.post("/login", data={"email": "fatima@test.tn", "password": "Correct-Cheval7"})
    assert r.status_code == 401 and "suspendu" in r.text
    assert "fatima@test.tn" in admin.get("/admin/employees?statut=suspended").text and "fatima@test.tn" not in admin.get("/admin/employees?statut=disabled").text.split('id="liste"')[1]
    admin.post(f"/admin/employee/{f}/statut", data={"statut": "active"})
    assert client(app, "fatima@test.tn").get("/employee/dashboard").status_code == 200


@X(51)
def test_journal_filtre_et_exporte(admin, fatima):
    fatima.post("/employee/pointage/arrivee")
    db.session.add(ActivityLog(acteur="Ada Admin", action="parametres", detail="Modifiés : rapport_signataire", resultat="succes", user_id=compte("admin").id))
    db.session.commit()
    page = admin.get("/admin/audit?action=parametres").text
    assert "Modification du signataire des rapports administratifs" in page and "rapport_signataire" not in page
    f = compte("fatima").id
    for filtre, attendu in ((f"utilisateur={f}", True), ("departement=1", True), ("departement=2", False), ("action=pointage", True), ("search=fatima arrivée", True),
                            ("resultat=echec&action=pointage", False), ("debut=2020-01-01&fin=2020-02-01", False)):
        texte = admin.get("/admin/audit/export.csv?" + filtre).data.decode("utf-8-sig")
        assert ("Arrivée à" in texte) is attendu, filtre
    assert admin.get("/admin/audit/export.xlsx").data[:2] == b"PK" and admin.get("/admin/audit/export.pdf?action=pointage").data[:4] == b"%PDF"
    assert admin.get("/admin/audit/export.exe").status_code == 404 and "Détails" in admin.get("/admin/audit").text


@X(51)
def test_journal_couvre_les_actions(heure, admin, fatima):
    signer(admin)
    fatima.post("/employee/pointage/arrivee")
    fatima.post("/employee/pointage/pause", data={"genre": "cafe"})
    fatima.post("/employee/pointage/reprise")
    fatima.post("/employee/leaves/new", data={"type_id": "1", "date_debut": "2026-03-10", "date_fin": "2026-03-10"})
    admin.post("/admin/leave/1/respond", data={"action": "refusee", "commentaire": "Effectif réduit"})
    admin.post("/admin/record-presence", data={"employee_id": compte("fatima").id, "date": "2026-03-03", "time": "08:20", "motif": "Erreur de pointage", "remplacer": "1"})
    admin.post("/admin/record-absence", data={"employee_id": compte("ali").id, "date": "2026-03-02", "motif": "Aucun pointage"})
    traces = " | ".join(a.detail for a in ActivityLog.query)
    for attendu in ("Début de pause", "Fin de pause", "Congé refusé", "Création : Congé refusé", "Signature apposée", "08:20", "Absence enregistrée"):
        assert attendu in traces, attendu
    assert not re.search(r"password|PRIVATE KEY|p12", traces, re.I)


@X(52)
def test_filtre_des_departements(admin):
    definir("version_donnees", 0)
    db.session.add(Department(nom="Finance et comptabilité", code="FIN"))
    db.session.commit()
    for page in ("employees", "bulk-attendance", "presences", "absences", "leaves", "authorizations", "verification", "breaks", "reports", "audit", "dashboard"):
        html = admin.get("/admin/" + page).text
        assert "Tous les départements" in html and html.count("Finance et comptabilité") >= 1, page


def test_passage_en_v3_une_seule_fois(app, admin):
    app.config["MODE_DEMO"] = True
    definir("version_donnees", 0)
    h = WorkSchedule.query.filter_by(par_defaut=True).one()
    h.tolerance_minutes = 10
    db.session.commit()
    passer_en_v3()
    assert h.tolerance_minutes == 0 and Department.query.count() == 10
    h.tolerance_minutes = 5
    db.session.commit()
    passer_en_v3()
    assert h.tolerance_minutes == 5 and User.query.count() == 3


def test_toutes_les_pages_avec_des_donnees(simulateur, heure, admin, fatima):
    """Aucune page ne doit echouer quand chaque rubrique contient quelque chose."""
    signer(admin)
    fatima.post("/employee/pointage/arrivee")
    fatima.post("/employee/pointage/pause", data={"genre": "autre", "motif": "Appel urgent"})
    passer(admin, "101", 8, 30)
    fatima.post("/employee/leaves/new", data={"type_id": "1", "date_debut": "2026-03-10", "date_fin": "2026-03-10"})
    admin.post("/admin/leave/1/respond", data={"action": "acceptee"})
    admin.post("/admin/record-absence", data={"employee_id": compte("ali").id, "date": "2026-03-02", "motif": "Aucun pointage"})
    f, a = compte("fatima").id, compte("ali").id
    for page in ("dashboard", "verification", "verification?vue=a_traiter", f"verification/{f}/2026-03-03", f"verification/{a}/2026-03-02", "breaks", "terminals", "terminals/1",
                 "administrators", "signature", "documents", "audit", "absences", "leaves", "presences", "employees", f"employee/{f}", "schedules",
                 *(f"settings?onglet={o}" for o in ("etablissement", "general", "presences", "horaires", "notifications", "email", "rapports", "sauvegardes")),
                 *(f"reports?type={t}&employe={f if t == 'individuel' else ''}" for t in ("journalier", "presences", "individuel", "pauses", "autorisations", "conges_acceptes", "audit"))):
        assert admin.get("/admin/" + page).status_code == 200, page
    for page in ("dashboard", "presences", "absences", "leaves", "breaks", "documents"):
        assert fatima.get("/employee/" + page).status_code == 200, page
    assert fatima.get("/profil").status_code == admin.get("/profil").status_code == 200
    assert timedelta(0) == J - presence().date


@X(41)
def test_donnees_conservees_apres_redemarrage(dossier):
    """Deux demarrages successifs sur le meme fichier SQLite."""
    for tour in (1, 2):
        app = create_app(configuration(dossier))
        with app.app_context():
            if tour == 1:
                c = client(app, "fatima@test.tn")
                c.post("/employee/pointage/arrivee")
                c.post("/employee/pointage/pause", data={"genre": "cafe"})
                signer(client(app, "admin@test.tn"))
            else:
                assert Attendance.query.count() == 1 and Break.query.one().statut == "en_cours" and AttendanceEvent.query.count() == 1
                assert AdminSignature.query.one().utilisable and User.query.count() == 3
                assert "Pause café" in client(app, "fatima@test.tn").get("/employee/dashboard").text
            db.session.remove()
            db.engine.dispose()
