"""Donnees JSON des pages : graphiques, calendriers, recherche et notifications."""
from collections import defaultdict
from datetime import timedelta

from flask import abort, jsonify, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_
from sqlalchemy.orm import joinedload

from . import bp
from ..admin import accessible
from ..extensions import limiter
from ..models import (Absence, Attendance, Authorization, Break, Department, EmployeeProfile, Holiday, LeaveRequest,
                      Notification, User)
from ..services import pauses
from ..services.activation import nombre_a_traiter
from ..services.horaires import Calendrier
from ..services.presences import absence_ouverte, employes_actifs, etat_journee
from ..services.statistiques import aujourd_hui, graphiques
from ..utils.acces import admin_requis, employe_requis
from ..utils.temps import aujourdhui, bornes, jours_entre, lire_date, maintenant


def _droit(rubrique):
    if rubrique not in current_user.droits:
        abort(403)


def _periode():
    debut, fin = bornes("mois")
    debut = lire_date(request.args.get("debut"), debut)
    fin = lire_date(request.args.get("fin"), fin)
    if fin < debut:
        debut, fin = fin, debut
    return debut, min(fin, debut + timedelta(days=366))


@bp.get("/admin/statistiques")
@admin_requis
def statistiques_admin():
    return jsonify(graphiques(*_periode(), departement_id=request.args.get("departement", type=int)))


@bp.get("/employee/statistiques")
@employe_requis
def statistiques_employe():
    return jsonify(graphiques(*_periode(), user_id=current_user.id))


@bp.get("/employees")
@admin_requis
def employees():
    """Liste du pointage collectif, avec la situation de chacun a la date choisie."""
    _droit("presences")
    jour = min(lire_date(request.args.get("date"), aujourdhui()), aujourdhui())
    calendrier = Calendrier()
    etat = etat_journee(jour, employes_actifs(request.args.get("departement", type=int)), calendrier)
    heures = {e["user"].id: calendrier.horaire(e["user"], jour) for e in etat}
    return jsonify([{
        "heure": f"{heures[e['user'].id].heure_debut:%H:%M}" if heures[e["user"].id] else "",
        "id": e["user"].id, "nom": e["user"].nom_complet, "email": e["user"].email,
        "matricule": e["user"].profile.matricule, "initiales": e["user"].initiales, "teinte": e["user"].id % 6,
        "avatar": url_for("commun.avatar", utilisateur_id=e["user"].id, v=e["user"].avatar[:8]) if e["user"].avatar else None,
        "departement": e["user"].profile.department.nom if e["user"].profile.department else "",
        "statut": e["statut"], "libelle": e["libelle"],
        "saisie": (not e["absence"] and e["statut"] in ("absent", "attendu", "repos", "ferie")) or
        bool(e["absence"] and absence_ouverte(e["absence"])), "correction": bool(e["absence"]),
        "absence_possible": not e["absence"] and e["statut"] in ("absent", "attendu")} for e in etat])


@bp.get("/admin/direct")
@admin_requis
def direct():
    """Situation du moment, relue en base a chaque appel."""
    departement = request.args.get("departement", type=int)
    instant, jour = maintenant(), aujourdhui()
    nombre = pauses.nombre_par_personne(jour)
    etat = etat_journee(jour, employes_actifs(departement))
    mouvements = []
    for e in etat:
        p = e["presence"]
        if p:
            mouvements.append((p.check_in, e["user"].nom_complet, "Arrivée", "succes" if not p.retard_minutes else "alerte"))
            if p.check_out:
                mouvements.append((p.check_out, e["user"].nom_complet, "Départ", "neutre"))
    for b in Break.query.filter_by(date=jour):
        if b.user.role == "employee" and (not departement or b.user.profile.department_id == departement):
            mouvements.append((b.debut, b.user.nom_complet, b.libelle_genre, "info"))
            if b.fin:
                mouvements.append((b.fin, b.user.nom_complet, "Fin de pause", "info"))
    ouvertes = pauses.ouvertes(departement)
    chiffres = aujourd_hui(departement)
    return jsonify(
        heure=f"{instant:%H:%M:%S}", serveur=instant.isoformat(),
        stats={k: x for k, x in chiffres.items() if isinstance(x, int)},
        pauses=[{"nom": b.user.nom_complet, "motif": b.libelle_genre + (f" : {b.motif}" if b.motif else ""), "debut": b.debut.isoformat(),
                 "heure": f"{b.debut:%H:%M}", "nombre": nombre.get(b.user_id, 1), "initiales": b.user.initiales, "teinte": b.user_id % 6} for b in ouvertes],
        mouvements=[{"heure": f"{h:%H:%M}", "nom": n, "quoi": q, "ton": t} for h, n, q, t in sorted(mouvements, key=lambda m: m[0], reverse=True)[:8]])


COULEURS = {"succes": "#0F8F6B", "alerte": "#B26A00", "danger": "#C0392B", "info": "#0866A0", "neutre": "#64748B"}


def _evenement(titre, debut, fin=None, ton="info", url=None, detail=""):
    sortie = {"title": titre, "start": debut.isoformat(), "allDay": True, "color": COULEURS[ton],
              "extendedProps": {"detail": detail}}
    if fin:
        sortie["end"] = (fin + timedelta(days=1)).isoformat()       # FullCalendar exclut le dernier jour
    if url:
        sortie["url"] = url
    return sortie


@bp.get("/calendrier")
@login_required
def calendrier():
    ici = aujourdhui()
    debut = lire_date((request.args.get("start") or "")[:10], ici - timedelta(days=31))
    fin = lire_date((request.args.get("end") or "")[:10], ici + timedelta(days=31))
    if not timedelta(0) <= fin - debut <= timedelta(days=400):
        return jsonify(success=False, message="Période invalide."), 400
    evenements = []
    feries = Holiday.query.all()
    for j in jours_entre(debut, fin):
        for f in feries:
            if f.tombe_le(j):
                evenements.append(_evenement(f.nom, j, ton="neutre", detail="Jour férié"))
    conges = LeaveRequest.query.options(joinedload(LeaveRequest.user), joinedload(LeaveRequest.type)).filter(
        LeaveRequest.statut.in_(["en_attente", "acceptee"]), LeaveRequest.date_debut <= fin, LeaveRequest.date_fin >= debut)
    admin = current_user.est_admin
    if not admin:
        conges = conges.filter(LeaveRequest.user_id == current_user.id)
    for c in conges:
        qui = f"{c.user.nom_complet} – congé" if admin else c.type.nom
        if not admin and c.statut == "acceptee":
            qui = f"En congé : {c.type.nom}"
        evenements.append(_evenement(qui + (" (en attente)" if c.statut == "en_attente" else ""), c.date_debut, c.date_fin,
                                     "info" if c.statut == "acceptee" else "alerte",
                                     url_for("admin.leaves" if admin else "employee.leaves"), f"{c.jours} jour(s)"))
    vue = request.args.get("vue")
    if admin and vue == "presences":
        par_jour = defaultdict(lambda: [0, 0])
        for p in Attendance.query.filter(Attendance.date.between(debut, fin)):
            par_jour[p.date][0] += 1
            par_jour[p.date][1] += p.retard_minutes > 0
        for j, (presents, retards) in par_jour.items():
            lien = url_for("admin.presences", date=j.isoformat())
            evenements.append(_evenement(f"{presents} présent(s)", j, ton="succes", url=lien))
            if retards:
                evenements.append(_evenement(f"{retards} retard(s)", j, ton="alerte", url=lien))
        nb = defaultdict(int)
        for a in Absence.query.filter(Absence.date.between(debut, fin)):
            nb[a.date] += 1
        for j, n in nb.items():
            evenements.append(_evenement(f"{n} absence(s)", j, ton="danger",
                                         url=url_for("admin.absences", debut=j.isoformat(), fin=j.isoformat())))
    elif not admin:
        ton = {"present": "succes", "teletravail": "info", "autorise": "info"}
        for p in Attendance.query.filter(Attendance.user_id == current_user.id, Attendance.date.between(debut, fin)):
            evenements.append(_evenement(p.libelle + (f" ({p.retard_minutes} min)" if p.retard_minutes else ""), p.date, ton=ton.get(p.statut, "alerte"),
                                         detail=f"{p.check_in:%H:%M}" + (f" – {p.check_out:%H:%M}" if p.check_out else "")))
        for a in Absence.query.filter(Absence.user_id == current_user.id, Absence.date.between(debut, fin)):
            evenements.append(_evenement("Absence", a.date, ton="danger", detail=a.libelle, url=url_for("employee.absences")))
        for a in Authorization.query.filter(Authorization.user_id == current_user.id, Authorization.date.between(debut, fin),
                                            Authorization.statut.in_(["en_attente", "acceptee"])):
            evenements.append(_evenement(f"Sortie {a.heure_debut:%H:%M}", a.date, ton="info", detail=a.libelle,
                                         url=url_for("employee.authorizations")))
    return jsonify(evenements)


@bp.get("/jours-ouvrables")
@employe_requis
def jours_ouvrables():
    """Apercu du nombre de jours avant l'envoi ; le calcul est refait au depot."""
    debut, fin = lire_date(request.args.get("debut")), lire_date(request.args.get("fin"))
    if not debut or not fin or fin < debut or (fin - debut).days > 366:
        return jsonify(success=False, message="Période invalide."), 400
    return jsonify(success=True, jours=len(Calendrier().jours_ouvrables(current_user, debut, fin)))


PAGES = {
    "admin": [("Tableau de bord", "admin.dashboard"), ("Employés", "admin.employees"), ("Administrateurs", "admin.administrateurs"), ("Vérification des présences", "admin.verification"),
              ("Pauses", "admin.pauses"), ("Terminaux biométriques", "admin.terminaux"), ("Documents signés", "admin.documents"),
              ("Signature électronique", "admin.signature"), ("Demandes d'activation", "admin.activations"), ("Importer des employés", "admin.importer"),
              ("Pointage collectif", "admin.bulk_attendance"), ("Présences", "admin.presences"), ("Absences", "admin.absences"),
              ("Autorisations de sortie", "admin.authorizations"), ("Congés", "admin.leaves"), ("Départements", "admin.departments"),
              ("Horaires et jours fériés", "admin.schedules"), ("Rapports", "admin.reports"), ("Journal d'audit", "admin.audit"),
              ("Emails", "admin.emails"), ("Paramètres et sauvegardes", "admin.settings"), ("Mon profil", "commun.profil")],
    "employee": [("Tableau de bord", "employee.dashboard"), ("Mes présences", "employee.presences"), ("Mon calendrier", "employee.calendrier"),
                 ("Mes absences", "employee.absences"), ("Mes autorisations de sortie", "employee.authorizations"),
                 ("Mes congés", "employee.leaves"), ("Mes pauses", "employee.mes_pauses"), ("Mes documents", "employee.documents"), ("Mon profil", "commun.profil"), ("Notifications", "commun.notifications")],
}


@bp.get("/recherche")
@login_required
@limiter.limit("120 per minute")
def recherche():
    q = (request.args.get("q") or "").strip()[:60]
    resultats = [{"titre": t, "detail": "Page", "url": url_for(p), "icone": "file-text"}
                 for t, p in PAGES[current_user.role] if q.lower() in t.lower() and accessible(p)]
    if current_user.est_admin and len(q) >= 2 and "employes" in current_user.droits:
        motif = f"%{q}%"
        personnes = User.query.join(EmployeeProfile).filter(or_(
            User.nom.ilike(motif), User.prenom.ilike(motif), (User.prenom + " " + User.nom).ilike(motif),
            User.email.ilike(motif), EmployeeProfile.matricule.ilike(motif))).order_by(User.nom).limit(7)
        resultats = [{"titre": u.nom_complet, "detail": f"{u.profile.matricule} · {u.profile.poste or u.libelle_role}",
                      "url": url_for("admin.employee_detail", numero=u.id), "icone": "user"} for u in personnes] + resultats
        resultats += [{"titre": d.nom, "detail": "Département", "url": url_for("admin.employees", departement=d.id),
                       "icone": "building-2"} for d in Department.query.filter(Department.nom.ilike(motif)).limit(4)]
    return jsonify(resultats[:12])


@bp.get("/notifications")
@login_required
def notifications():
    requete = Notification.query.filter_by(user_id=current_user.id)
    return jsonify(non_lues=requete.filter_by(lu=False).count(), activations=nombre_a_traiter() if current_user.est_admin else None, dernieres=[
        {"id": n.id, "titre": n.titre, "message": n.message, "lien": n.lien, "lu": n.lu, "categorie": n.categorie,
         "date": f"{n.created_at:%d/%m/%Y %H:%M}"} for n in requete.order_by(Notification.id.desc()).limit(7)])


