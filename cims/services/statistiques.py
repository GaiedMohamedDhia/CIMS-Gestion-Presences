"""Chiffres des tableaux de bord : uniquement des comptages dans SQLite."""
from collections import Counter, defaultdict
from datetime import date, timedelta

from sqlalchemy import func

from ..extensions import db
from ..models import (Absence, Attendance, AttendanceCheck, Authorization, Department, EmployeeProfile, LeaveRequest, SignedDocument,
                      User)
from ..utils.temps import MOIS_COURTS, aujourdhui, jours_entre
from .presences import employes_actifs, etat_journee


def _taux(presents, absents):
    total = presents + absents
    return round(100 * presents / total, 1) if total else None


def _filtre(requete, modele, debut, fin, departement_id=None, user_id=None):
    requete = requete.filter(modele.date.between(debut, fin))
    if user_id:
        requete = requete.filter(modele.user_id == user_id)
    if departement_id:
        requete = requete.join(EmployeeProfile, EmployeeProfile.user_id == modele.user_id) \
            .filter(EmployeeProfile.department_id == departement_id)
    return requete


def aujourd_hui(departement_id=None):
    equipe = employes_actifs(departement_id)
    etat = etat_journee(aujourdhui(), equipe)
    statuts = Counter(ligne["statut"] for ligne in etat)
    presences = [ligne["presence"] for ligne in etat if ligne["presence"]]
    absents = statuts["absent"] + statuts["absence_justifiee"] + statuts["absence_non_justifiee"]
    return {"total": len(equipe), "presents": len(presences), "absents": absents, "en_pause": statuts["en_pause"],
            "partis": sum(1 for p in presences if p.check_out), "attendus": statuts["attendu"], "repos": statuts["repos"] + statuts["ferie"],
            "retards": sum(1 for p in presences if p.retard_minutes),
            "au_travail": sum(1 for p in presences if p.check_out is None),
            "en_conge": statuts["conge"], "taux": _taux(len(presences), absents)}


def controles(debut, fin, departement_id=None):
    """Double pointage et dossiers d'absence d'une periode."""
    def compter(modele, *conditions):
        return _filtre(db.session.query(func.count(modele.id)), modele, debut, fin, departement_id).filter(*conditions).scalar()

    def controle(*conditions):
        return compter(AttendanceCheck, *conditions)
    statuts = dict(_filtre(db.session.query(Absence.statut, func.count(Absence.id)), Absence, debut, fin, departement_id)
                   .group_by(Absence.statut).all())
    rapports = db.session.query(func.count(SignedDocument.id)).filter(SignedDocument.signe, SignedDocument.remplace.is_(False))
    return {
        "confirmees": controle(AttendanceCheck.statut.in_(["confirmee", "validee_manuellement"])),
        "a_verifier": controle(AttendanceCheck.statut.in_(["en_attente", "biometrique_seul"])),
        "sans_terminal": controle(AttendanceCheck.app_arrivee.isnot(None), AttendanceCheck.bio_arrivee.is_(None)),
        "anomalies": controle(AttendanceCheck.statut == "anomalie"),
        "absences_confirmees": compter(Absence, Absence.confirmee_le.isnot(None)),
        "a_justifier": statuts.get("a_justifier", 0), "justifiees": statuts.get("justifiee", 0),
        "non_justifiees": statuts.get("non_justifiee", 0) + statuts.get("refusee", 0),
        "rapports_absence": rapports.filter(SignedDocument.genre == "absence").scalar(), "rapports_signes": rapports.scalar()}


def resume(debut, fin, departement_id=None, user_id=None):
    """Presences, absences, retards et heures d'une periode."""
    nb, retards, anticipes, travail, supp = _filtre(db.session.query(
        func.count(Attendance.id), func.sum(func.iif(Attendance.retard_minutes > 0, 1, 0)),
        func.sum(func.iif(Attendance.anticipe_minutes > 0, 1, 0)),
        func.sum(Attendance.travail_minutes), func.sum(Attendance.supp_minutes)),
        Attendance, debut, fin, departement_id, user_id).one()
    absences = dict(_filtre(db.session.query(Absence.statut, func.count(Absence.id)), Absence, debut, fin,
                            departement_id, user_id).group_by(Absence.statut).all())
    justifiees = absences.get("justifiee", 0)
    total = sum(absences.values())
    return {"presences": nb or 0, "retards": retards or 0, "anticipes": anticipes or 0, "travail": travail or 0,
            "supp": supp or 0, "absences": total, "justifiees": justifiees, "non_justifiees": total - justifiees,
            "taux": _taux(nb or 0, total)}


def _par_jour(debut, fin, departement_id, user_id=None):
    presences = {j: (n, r or 0) for j, n, r in _filtre(db.session.query(
        Attendance.date, func.count(Attendance.id), func.sum(func.iif(Attendance.retard_minutes > 0, 1, 0))),
        Attendance, debut, fin, departement_id, user_id).group_by(Attendance.date)}
    absences = dict(_filtre(db.session.query(Absence.date, func.count(Absence.id)), Absence, debut, fin,
                            departement_id, user_id).group_by(Absence.date).all())
    return presences, absences


def _regrouper(debut, fin, presences, absences, par_mois):
    """Additionne les jours, par jour, par semaine ou par mois selon la longueur de la periode."""
    pas = "mois" if par_mois else ("jour" if (fin - debut).days <= 31 else "semaine")
    noms, valeurs = {}, defaultdict(lambda: [0, 0, 0])
    for j in jours_entre(debut, fin):
        # La cle est une date complete : deux semaines d'annees differentes ne se melangent pas.
        if pas == "mois":
            cle = j.replace(day=1)
            noms[cle] = f"{MOIS_COURTS[j.month - 1]} {j.year % 100:02d}"
        elif pas == "jour":
            if j not in presences and j not in absences and j.weekday() >= 5:
                continue
            cle = j
            noms[cle] = f"{j:%d/%m}"
        else:
            cle = j - timedelta(days=j.weekday())
            noms[cle] = f"{cle:%d/%m}"
        nb, retard = presences.get(j, (0, 0))
        case = valeurs[cle]
        case[0] += nb - retard
        case[1] += retard
        case[2] += absences.get(j, 0)
    return {"pas": pas, "etiquettes": list(noms.values()), "a_lheure": [valeurs[c][0] for c in noms],
            "retards": [valeurs[c][1] for c in noms], "absences": [valeurs[c][2] for c in noms]}


def graphiques(debut, fin, departement_id=None, user_id=None):
    presences, absences = _par_jour(debut, fin, departement_id, user_id)
    r = resume(debut, fin, departement_id, user_id)
    fin_mois = fin
    debut_mois = date(fin.year - 1, fin.month, 1) + timedelta(days=32)
    debut_mois = debut_mois.replace(day=1)
    p_mois, a_mois = _par_jour(debut_mois, fin_mois, departement_id, user_id)
    donnees = {
        "resume": r,
        "periode": _regrouper(debut, fin, presences, absences, False),
        "mois": _regrouper(debut_mois, fin_mois, p_mois, a_mois, True),
        "repartition": {"etiquettes": ["À l'heure", "En retard", "Absences justifiées", "Absences non justifiées"],
                        "valeurs": [r["presences"] - r["retards"], r["retards"], r["justifiees"], r["non_justifiees"]]},
    }
    if not user_id:
        noms, taux = [], []
        for d in Department.query.filter_by(archive=False).order_by(Department.nom):
            if departement_id and d.id != departement_id:
                continue
            valeur = resume(debut, fin, d.id)["taux"]
            if valeur is not None:
                noms.append(d.nom)
                taux.append(valeur)
        donnees["departements"] = {"etiquettes": noms, "taux": taux}
    return donnees


def demandes_en_attente():
    return {
        "autorisations": Authorization.query.filter_by(statut="en_attente").count(),
        "conges": LeaveRequest.query.filter_by(statut="en_attente").count(),
        "absences": Absence.query.filter(Absence.statut.in_(["en_attente", "en_verification"])).count(),
        "verifications": AttendanceCheck.query.filter((AttendanceCheck.statut == "anomalie") | AttendanceCheck.a_revoir).count(),
        "comptes": User.query.filter_by(status="pending", email_verified=True).count(),
    }
