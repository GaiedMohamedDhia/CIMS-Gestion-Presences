"""Rapports : un meme contenu sert a l'ecran, a l'impression, au PDF, a Excel et au CSV."""
from datetime import datetime, time

from sqlalchemy.orm import joinedload

from ..models import (Absence, ActivityLog, Attendance, AttendanceCheck, Authorization, Break, Department, EmployeeProfile, LeaveRequest,
                      User)
from ..models.controle import STATUTS_PAUSE
from ..models.temps import STATUTS_ABSENCE, STATUTS_DEMANDE, STATUTS_PRESENCE
from ..utils.temps import bornes, date_longue, duree, jours_entre
from .horaires import Calendrier
from .journal import ACTIONS, lisible
from .presences import employes_actifs, etat_journee
from .statistiques import resume

TYPES = {
    "journalier": ("Rapport journalier", "jour"), "hebdomadaire": ("Rapport hebdomadaire", "semaine"),
    "mensuel": ("Rapport mensuel", "mois"), "annuel": ("Rapport annuel", "annee"),
    "individuel": ("Rapport individuel", "mois"), "departement": ("Rapport par département", "mois"),
    "presences": ("Rapport des présences", "mois"), "absences": ("Rapport des absences", "mois"), "retards": ("Rapport des retards", "mois"),
    "heures": ("Rapport des heures travaillées", "mois"), "conges": ("Rapport des congés", "annee"),
    "conges_acceptes": ("Rapport des congés acceptés", "annee"), "conges_refuses": ("Rapport des congés refusés", "annee"),
    "autorisations": ("Rapport des autorisations", "mois"), "pauses": ("Rapport des pauses", "mois"),
    "audit": ("Rapport du journal d'audit", "semaine"),
}
# Statuts proposes dans le filtre, selon le rapport.
STATUTS = {"presences": STATUTS_PRESENCE, "absences": STATUTS_ABSENCE, "conges": STATUTS_DEMANDE, "autorisations": STATUTS_DEMANDE,
           "pauses": STATUTS_PAUSE, "audit": {"succes": "Succès", "echec": "Échec"}}
AUDIT_MAX = 3000


def _heure(instant):
    return f"{instant:%H:%M}" if instant else "–"


def _taux(valeur):
    return "–" if valeur is None else f"{valeur:g} %".replace(".", ",")


def _nom_departement(u):
    return u.profile.department.nom if u.profile and u.profile.department else "–"


def _equipe(departement_id, user_id):
    requete = User.query.options(joinedload(User.profile).joinedload(EmployeeProfile.department)) \
        .filter(User.role == "employee", User.status != "pending")
    if user_id:
        requete = requete.filter(User.id == user_id)
    if departement_id:
        requete = requete.join(EmployeeProfile).filter(EmployeeProfile.department_id == departement_id)
    return requete.order_by(User.nom, User.prenom).all()


def _lignes(modele, debut, fin, equipe, colonne=None):
    colonne = colonne or modele.date
    return modele.query.options(joinedload(modele.user)).filter(
        colonne.between(debut, fin), modele.user_id.in_([u.id for u in equipe])).order_by(colonne, modele.user_id).all()


def construire(genre, debut=None, fin=None, departement_id=None, user_id=None, statut=None):
    titre, periode = TYPES[genre]
    if debut is None or fin is None:
        debut, fin = bornes(periode)
    equipe = _equipe(departement_id, user_id)
    par_numero = {u.id: u for u in equipe}
    cible, fiches = [], []
    statut = statut if statut in STATUTS.get(genre, {}) else None
    if statut:
        cible.append("Statut : " + STATUTS[genre][statut])
    if departement_id:
        cible.append("Département : " + Department.query.get_or_404(departement_id).nom)
    if user_id and equipe:
        cible.append(f"Employé : {equipe[0].nom_complet} ({equipe[0].profile.matricule})")
    total = resume(debut, fin, departement_id, user_id)
    stats = [("Présences", total["presences"]), ("Retards", total["retards"]), ("Absences", total["absences"]),
             ("Taux de présence", _taux(total["taux"])), ("Heures travaillées", duree(total["travail"]))]

    if genre == "journalier":
        fin = debut
        equipe_jour = [u for u in employes_actifs(departement_id) if not user_id or u.id == user_id]
        colonnes = ["Matricule", "Employé", "Département", "Statut", "Arrivée", "Départ", "Retard", "Travail"]
        lignes = [[e["user"].profile.matricule, e["user"].nom_complet, _nom_departement(e["user"]), e["libelle"],
                   _heure(e["presence"] and e["presence"].check_in), _heure(e["presence"] and e["presence"].check_out),
                   duree(e["presence"].retard_minutes) if e["presence"] and e["presence"].retard_minutes else "–",
                   duree(e["presence"].travail_minutes) if e["presence"] and e["presence"].check_out else "–"]
                  for e in etat_journee(debut, equipe_jour)]
        total = resume(debut, fin, departement_id, user_id)
        stats = [("Employés", len(lignes)), ("Présences", total["presences"]), ("Retards", total["retards"]),
                 ("Absences", total["absences"]), ("Heures travaillées", duree(total["travail"]))]
    elif genre == "individuel":
        calendrier = Calendrier()
        if user_id and equipe:
            u = equipe[0]
            pauses = Break.query.filter(Break.user_id == u.id, Break.date.between(debut, fin), Break.statut == "terminee").all()
            fiches = [("Employé", [("Nom et prénom", u.nom_complet), ("Matricule", u.profile.matricule), ("Département", _nom_departement(u)),
                                   ("Poste", u.profile.poste), ("Pauses", f"{len(pauses)}, soit {duree(sum(p.minutes for p in pauses))}"),
                                   ("Congés acceptés", sum(c.jours for c in LeaveRequest.query.filter(
                                       LeaveRequest.user_id == u.id, LeaveRequest.statut == "acceptee",
                                       LeaveRequest.date_debut.between(debut, fin))))])]
        colonnes = ["Date", "Employé", "Statut", "Arrivée", "Départ", "Retard", "Travail", "Heures supp."]
        lignes = []
        presences = {(p.user_id, p.date): p for p in _lignes(Attendance, debut, fin, equipe)}
        absences = {(a.user_id, a.date): a for a in _lignes(Absence, debut, fin, equipe)}
        for u in equipe:
            for j in jours_entre(debut, fin):
                p, a = presences.get((u.id, j)), absences.get((u.id, j))
                if p:
                    lignes.append([f"{j:%d/%m/%Y}", u.nom_complet, p.libelle, _heure(p.check_in), _heure(p.check_out),
                                   duree(p.retard_minutes) if p.retard_minutes else "–",
                                   duree(p.travail_minutes) if p.check_out else "–",
                                   duree(p.supp_minutes) if p.supp_minutes else "–"])
                elif a:
                    lignes.append([f"{j:%d/%m/%Y}", u.nom_complet, "Absence – " + a.libelle.lower()] + ["–"] * 5)
                elif user_id and calendrier.ferie(j):
                    lignes.append([f"{j:%d/%m/%Y}", u.nom_complet, "Férié – " + calendrier.ferie(j).nom] + ["–"] * 5)
    elif genre == "departement":
        colonnes = ["Département", "Effectif", "Présences", "Retards", "Absences", "Taux de présence", "Heures travaillées"]
        lignes = []
        for d in Department.query.order_by(Department.nom):
            if departement_id and d.id != departement_id:
                continue
            r = resume(debut, fin, d.id)
            if d.archive and not r["presences"] and not r["absences"]:
                continue
            lignes.append([d.nom, d.effectif, r["presences"], r["retards"], r["absences"], _taux(r["taux"]), duree(r["travail"])])
    elif genre == "absences":
        # Le motif personnel et le justificatif restent hors du rapport.
        colonnes = ["Date", "Matricule", "Employé", "Département", "Statut", "Origine"]
        origine = {"auto": "Détection automatique", "manuel": "Saisie", "collectif": "Pointage collectif", "import": "Ancienne base",
                   "verification": "Vérification"}
        lignes = [[f"{a.date:%d/%m/%Y}", a.user.profile.matricule, a.user.nom_complet, _nom_departement(par_numero[a.user_id]),
                   a.libelle, origine.get(a.source, a.source)] for a in _lignes(Absence, debut, fin, equipe)
                  if not statut or a.statut == statut]
        stats = [("Absences", total["absences"]), ("Justifiées", total["justifiees"]),
                 ("Non justifiées", total["non_justifiees"]), ("Taux de présence", _taux(total["taux"]))]
    elif genre == "retards":
        colonnes = ["Date", "Matricule", "Employé", "Département", "Arrivée", "Retard"]
        retards = [p for p in _lignes(Attendance, debut, fin, equipe) if p.retard_minutes]
        lignes = [[f"{p.date:%d/%m/%Y}", p.user.profile.matricule, p.user.nom_complet,
                   _nom_departement(par_numero[p.user_id]), _heure(p.check_in), duree(p.retard_minutes)] for p in retards]
        cumul = sum(p.retard_minutes for p in retards)
        stats = [("Retards", len(retards)), ("Cumul", duree(cumul)),
                 ("Retard moyen", duree(cumul / len(retards)) if retards else "–")]
    elif genre == "heures":
        colonnes = ["Matricule", "Employé", "Département", "Jours pointés", "Heures travaillées", "Heures supp.", "Moyenne par jour"]
        lignes = []
        for u in equipe:
            r = resume(debut, fin, user_id=u.id)
            lignes.append([u.profile.matricule, u.nom_complet, _nom_departement(u), r["presences"], duree(r["travail"]),
                           duree(r["supp"]), duree(r["travail"] / r["presences"]) if r["presences"] else "–"])
        stats = [("Jours pointés", total["presences"]), ("Heures travaillées", duree(total["travail"])),
                 ("Heures supplémentaires", duree(total["supp"]))]
    elif genre == "presences":
        controles = {(c.user_id, c.date): c for c in AttendanceCheck.query.filter(AttendanceCheck.date.between(debut, fin))}
        colonnes = ["Date", "Matricule", "Employé", "Département", "Application", "Terminal", "Arrivée retenue", "Départ", "Retard", "Statut", "Vérification"]
        lignes = []
        for p in _lignes(Attendance, debut, fin, equipe):
            if statut and p.statut != statut:
                continue
            c = controles.get((p.user_id, p.date))
            terminal = _heure(c and c.bio_arrivee) + (" (simulé)" if c and c.simule and c.bio_arrivee else "")
            lignes.append([f"{p.date:%d/%m/%Y}", p.user.profile.matricule, p.user.nom_complet, _nom_departement(par_numero[p.user_id]),
                           _heure(c and c.app_arrivee), terminal, _heure(p.check_in), _heure(p.check_out),
                           f"{p.retard_minutes} min" if p.retard_minutes else "–", p.libelle, c.libelle if c else "–"])
        stats[0] = ("Présences", len(lignes))
    elif genre == "autorisations":
        colonnes = ["Date", "Employé", "Département", "Horaire", "Durée", "Statut", "Réponse"]
        lignes = [[f"{a.date:%d/%m/%Y}", a.user.nom_complet, _nom_departement(par_numero[a.user_id]),
                   f"{a.heure_debut:%H:%M} – {a.heure_fin:%H:%M}", duree(a.duree_minutes), a.libelle, a.commentaire_admin or "–"]
                  for a in _lignes(Authorization, debut, fin, equipe) if not statut or a.statut == statut]
        stats = [("Demandes", len(lignes)), ("Acceptées", sum(x[5] == "Acceptée" for x in lignes)), ("Refusées", sum(x[5] == "Refusée" for x in lignes))]
    elif genre == "pauses":
        colonnes = ["Date", "Employé", "Département", "Motif", "Début", "Fin", "Durée", "Déduite", "Statut"]
        pauses = [p for p in _lignes(Break, debut, fin, equipe) if not statut or p.statut == statut]
        lignes = [[f"{p.date:%d/%m/%Y}", p.user.nom_complet, _nom_departement(par_numero[p.user_id]), p.libelle_genre + (f" : {p.motif}" if p.motif else ""),
                   _heure(p.debut), _heure(p.fin), duree(p.minutes) if p.statut == "terminee" else "–", "Non" if p.remuneree else "Oui", p.libelle] for p in pauses]
        finies = [p for p in pauses if p.statut == "terminee"]
        stats = [("Pauses", len(pauses)), ("Durée totale", duree(sum(p.minutes for p in finies))),
                 ("Durée moyenne", duree(sum(p.minutes for p in finies) / len(finies)) if finies else "–"),
                 ("Temps déduit", duree(sum(p.minutes for p in finies if not p.remuneree)))]
    elif genre == "audit":
        colonnes = ["Date et heure", "Utilisateur", "Action", "Détail", "Résultat"]
        requete = ActivityLog.query.filter(ActivityLog.created_at.between(datetime.combine(debut, time.min), datetime.combine(fin, time.max)))
        if user_id:
            requete = requete.filter(ActivityLog.user_id == user_id)
        elif departement_id:
            requete = requete.join(EmployeeProfile, EmployeeProfile.user_id == ActivityLog.user_id).filter(EmployeeProfile.department_id == departement_id)
        if statut:
            requete = requete.filter(ActivityLog.resultat == statut)
        nb = requete.count()
        lignes = [[f"{a.created_at:%d/%m/%Y %H:%M}", a.acteur.split(" (")[0], ACTIONS[a.action], lisible(a.detail), "Succès" if a.resultat == "succes" else "Échec"]
                  for a in requete.order_by(ActivityLog.id.desc()).limit(AUDIT_MAX)]
        stats = [("Actions", nb), ("Affichées", len(lignes)), ("Échecs", sum(x[4] == "Échec" for x in lignes))]
    elif genre in ("conges", "conges_acceptes", "conges_refuses"):
        statut = {"conges_acceptes": "acceptee", "conges_refuses": "refusee"}.get(genre, statut)
        colonnes = ["Employé", "Département", "Type", "Début", "Fin", "Jours", "Statut", "Motif du refus" if genre == "conges_refuses" else "Réponse"]
        demandes = [c for c in _lignes(LeaveRequest, debut, fin, equipe, LeaveRequest.date_debut) if not statut or c.statut == statut]
        lignes = [[c.user.nom_complet, _nom_departement(par_numero[c.user_id]), c.type.nom, f"{c.date_debut:%d/%m/%Y}",
                   f"{c.date_fin:%d/%m/%Y}", c.jours, c.libelle, c.commentaire_admin or "–"] for c in demandes]
        acceptes = [c for c in demandes if c.statut == "acceptee"]
        stats = [("Demandes", len(demandes)), ("Acceptées", len(acceptes)), ("Jours accordés", sum(c.jours for c in acceptes))]
    else:       # hebdomadaire, mensuel, annuel : une ligne par employe
        colonnes = ["Matricule", "Employé", "Département", "Présences", "Retards", "Absences", "Taux", "Heures"]
        lignes = []
        for u in equipe:
            r = resume(debut, fin, user_id=u.id)
            if u.status != "active" and not r["presences"] and not r["absences"]:
                continue
            lignes.append([u.profile.matricule, u.nom_complet, _nom_departement(u), r["presences"], r["retards"],
                           r["absences"], _taux(r["taux"]), duree(r["travail"])])

    texte = date_longue(debut).capitalize() if debut == fin else f"Du {debut:%d/%m/%Y} au {fin:%d/%m/%Y}"
    return {"genre": genre, "titre": titre, "debut": debut, "fin": fin, "periode": texte, "cible": " · ".join(cible),
            "colonnes": colonnes, "lignes": lignes, "stats": stats, "fiches": fiches,
            "employe": equipe[0] if user_id and equipe else None}
