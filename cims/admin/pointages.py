"""Presences, pointage collectif et absences."""
from flask import abort, jsonify, render_template, request, url_for
from flask_login import current_user
from sqlalchemy.orm import joinedload

from . import bp
from .employes import departements_actifs
from ..extensions import db
from ..models import Absence, EmployeeProfile, User
from ..models.temps import STATUTS_ABSENCE
from ..services.absences import confirmer, decider, declarer
from ..services.documents import derniers
from ..services.exports import telecharger
from ..services.horaires import Calendrier
from ..services.journal import journaliser
from ..services.notifications import notifier
from ..services.presences import STATUTS_JOUR, employes_actifs, etat_journee, saisir
from ..services.rapports import construire
from ..services.verification import actualiser, controle_du, noter_correction
from ..utils import validation as v
from ..utils.acces import admin_requis
from ..utils.requetes import action, lister
from ..utils.temps import aujourdhui, bornes, lire_date, maintenant


@bp.get("/presences")
@admin_requis
def presences():
    jour = lire_date(request.args.get("date"), aujourdhui())
    q = request.args.get("search", "").strip().lower()
    statut = request.args.get("statut")
    toutes = etat_journee(jour, employes_actifs(request.args.get("departement", type=int)))
    lignes = [e for e in toutes if (not q or q in f"{e['user'].nom_complet} {e['user'].profile.matricule}".lower())
              and (statut not in STATUTS_JOUR or e["statut"] == statut)]
    compte = {}
    for e in toutes:
        compte[e["statut"]] = compte.get(e["statut"], 0) + 1
    return render_template("admin/presences.html", jour=jour, lignes=lignes, departements=departements_actifs(),
                           statuts=STATUTS_JOUR, compte=compte, equipe=employes_actifs(),
                           vue="calendrier" if request.args.get("vue") == "calendrier" else "tableau")


@bp.get("/presences/export.<format_>")
@admin_requis
def presences_export(format_):
    if format_ not in ("csv", "xlsx", "pdf"):
        abort(404)
    jour = lire_date(request.args.get("date"), aujourdhui())
    rapport = construire("journalier", jour, jour, request.args.get("departement", type=int))
    journaliser("export", f"Présences du {jour:%d/%m/%Y} ({format_})")
    db.session.commit()
    return telecharger(rapport, format_, "presences")


@bp.post("/record-presence")
@admin_requis
@action("admin.presences")
def record_presence():
    """Enregistre ou corrige la presence d'une personne, avec un motif obligatoire."""
    u = User.query.filter_by(id=request.form.get("employee_id", type=int), role="employee").first()
    if u is None:
        raise v.Invalide("Choisissez un employé.")
    jour = v.date_requise(request.form.get("date"))
    motif = v.texte(request.form.get("motif"), "Motif de la correction", 255, minimum=5)
    depart = v.heure_requise(request.form["depart"], "Départ") if request.form.get("depart") else None
    presence, avant = saisir(u, jour, v.heure_requise(request.form.get("time"), "Arrivée"), depart,
                             v.nombre(request.form.get("pause") or 0, "Pause", 0, 600),
                             request.form.get("teletravail") == "1", motif, remplacer=request.form.get("remplacer") == "1",
                             admin=current_user._get_current_object())
    apres = f"{presence.check_in:%H:%M} – {presence.check_out.strftime('%H:%M') if presence.check_out else '…'}"
    journaliser("presence_correction", f"{u.nom_complet}, {jour:%d/%m/%Y} : {avant} → {apres}. Motif : {motif}", avant=avant, apres=apres)
    notifier(u, "presence", f"Présence du {jour:%d/%m/%Y} modifiée", f"Nouvel horaire : {apres}.", "/employee/presences")
    return "Présence enregistrée."


@bp.get("/bulk-attendance")
@admin_requis
def bulk_attendance():
    return render_template("admin/bulk_attendance.html", departements=departements_actifs())


@bp.post("/bulk-attendance")
@admin_requis
def bulk_attendance_enregistrer():
    """Pointage collectif : chaque personne est traitee separement, les refus sont detailles."""
    donnees = request.get_json(silent=True) or {}
    try:
        jour = v.date_requise(donnees.get("date"))
        mode = v.choix(donnees.get("mode"), ("presence", "absence"), "Type d'enregistrement")
        # Une presence normale n'a pas besoin de motif ; une absence ou une correction, si.
        motif = v.texte(donnees.get("motif"), "Motif", 200, requis=mode == "absence", minimum=5)
        commentaire = v.texte(donnees.get("commentaire"), "Commentaire", 200, requis=False)
        numeros = [int(n) for n in donnees.get("ids", []) if str(n).isdigit()][:500]
        if not numeros:
            raise v.Invalide("Sélectionnez au moins un employé.")
        arrivee = v.heure_requise(donnees.get("time"), "Heure d'arrivée") if mode == "presence" else None
        depart = v.heure_requise(donnees["depart"], "Heure de départ") if mode == "presence" and donnees.get("depart") else None
        if mode == "presence" and depart is None and jour == aujourdhui() and arrivee > maintenant().time():
            raise v.Invalide("L'heure d'arrivée est dans le futur.")
    except v.Invalide as erreur:
        return jsonify(success=False, message=str(erreur)), 400
    if mode == "presence" and not motif:
        ouvertes = Absence.query.filter(Absence.date == jour, Absence.user_id.in_(numeros)).count()
        if ouvertes:
            return jsonify(success=False, champ="motif", message=f"{ouvertes} absence(s) déjà constatée(s) dans la sélection : indiquez le motif de la correction."), 400
    moi = current_user._get_current_object()
    note = f"{motif} ({commentaire})" if motif and commentaire else motif or commentaire
    calendrier, reussis, refus, faits, dossiers = Calendrier(), 0, [], [], []
    for u in User.query.filter(User.id.in_(numeros), User.role == "employee", User.status == "active").order_by(User.prenom, User.nom):
        try:
            with db.session.begin_nested():
                if mode == "presence":
                    saisir(u, jour, arrivee, depart, motif=note, source="collectif", calendrier=calendrier, admin=moi)
                else:
                    dossiers.append(declarer(u, jour, note, "collectif", calendrier))
            reussis += 1
            faits.append(u.nom_complet)
        except v.Invalide as erreur:
            refus.append({"nom": u.nom_complet, "raison": str(erreur)})
    quoi = "présence(s)" if mode == "presence" else "absence(s)"
    if reussis:
        journaliser("pointage_collectif", f"{reussis} {quoi} le {jour:%d/%m/%Y}" + (f". Motif : {motif}" if motif else ""), employes=", ".join(faits))
    db.session.commit()
    for absence in dossiers:        # chaque rapport est enregistre a part : la base reste disponible pour les autres
        confirmer(absence, moi, motif)
        db.session.commit()
    return jsonify(success=reussis > 0, message=f"{reussis} {quoi} enregistrée(s)"
                   + (f", {len(refus)} refusée(s)." if refus else "."), reussis=reussis, refus=refus, faits=faits)


def _filtrer_absences():
    requete = Absence.query.join(User, Absence.user_id == User.id).join(EmployeeProfile) \
        .options(joinedload(Absence.user).joinedload(User.profile).joinedload(EmployeeProfile.department))
    if request.args.get("statut") in STATUTS_ABSENCE:
        requete = requete.filter(Absence.statut == request.args["statut"])
    debut, fin = lire_date(request.args.get("debut")), lire_date(request.args.get("fin"))
    if debut:
        requete = requete.filter(Absence.date >= debut)
    if fin:
        requete = requete.filter(Absence.date <= fin)
    if request.args.get("departement", type=int):
        requete = requete.filter(EmployeeProfile.department_id == request.args.get("departement", type=int))
    if request.args.get("employe", type=int):
        requete = requete.filter(Absence.user_id == request.args.get("employe", type=int))
    q = request.args.get("search", "").strip()[:60]
    if q:
        requete = requete.filter((User.prenom + " " + User.nom).ilike(f"%{q}%"))
    return requete


@bp.get("/absences")
@admin_requis
def absences():
    page = lister(_filtrer_absences(), {"date": Absence.date, "nom": (User.nom, User.prenom), "statut": Absence.statut},
                  "date", "desc")
    compteur = db.session.query(User, db.func.count(Absence.id)).join(Absence, Absence.user_id == User.id) \
        .filter(Absence.date >= bornes("annee")[0]).group_by(User.id).order_by(db.func.count(Absence.id).desc()).limit(5).all()
    return render_template("admin/absences.html", page=page, statuts=STATUTS_ABSENCE, departements=departements_actifs(),
                           equipe=employes_actifs(), compteur=compteur,
                           documents=derniers("absence", [a.id for a in page.items]),
                           en_attente=Absence.query.filter(Absence.statut.in_(["en_attente", "en_verification"])).count())


@bp.get("/absences/export.<format_>")
@admin_requis
def absences_export(format_):
    if format_ not in ("csv", "xlsx", "pdf"):
        abort(404)
    lignes = [[f"{a.date:%d/%m/%Y}", a.user.profile.matricule, a.user.nom_complet,
               a.user.profile.department.nom if a.user.profile.department else "–", a.libelle]
              for a in _filtrer_absences().order_by(Absence.date.desc())]
    debut, fin = lire_date(request.args.get("debut")), lire_date(request.args.get("fin"))
    periode = " ".join(filter(None, [f"Du {debut:%d/%m/%Y}" if debut else "", f"au {fin:%d/%m/%Y}" if fin else ""]))
    journaliser("export", f"Absences ({format_}, {len(lignes)} lignes)")
    db.session.commit()
    return telecharger({"titre": "Liste des absences", "periode": periode or "Toutes les dates", "cible": "",
                        "colonnes": ["Date", "Matricule", "Employé", "Département", "Statut"], "lignes": lignes,
                        "stats": [("Absences", len(lignes))]}, format_, "absences")


@bp.post("/record-absence")
@admin_requis
@action("admin.absences")
def record_absence():
    u = User.query.filter_by(id=request.form.get("employee_id", type=int), role="employee", status="active").first()
    if u is None:
        raise v.Invalide("Choisissez un employé.")
    jour = v.date_requise(request.form.get("date"))
    absence = declarer(u, jour, v.texte(request.form.get("motif"), "Motif", 255, minimum=5))
    journaliser("absence", f"Absence enregistrée : {u.nom_complet}, {jour:%d/%m/%Y}")
    document = confirmer(absence, current_user._get_current_object(), absence.motif)
    return f"Absence enregistrée. Rapport {document.reference} créé, justification demandée à l'employé."


@bp.post("/absences/<int:numero>/decision")
@admin_requis
@action("admin.absences")
def absence_decision(numero):
    a = db.get_or_404(Absence, numero)
    decision = v.choix(request.form.get("decision"), ("justifiee", "refusee", "non_justifiee", "en_verification"), "Décision")
    commentaire = v.texte(request.form.get("commentaire"), "Commentaire", 500, requis=decision in ("refusee", "non_justifiee"), minimum=5 if decision == "refusee" else 0)
    decider(a, decision, current_user._get_current_object(), commentaire)
    return {"justifiee": "Justification acceptée. Le rapport est envoyé à l'employé.", "refusee": "Justification refusée. Le rapport est envoyé à l'employé.",
            "non_justifiee": "Absence non justifiée. Le rapport est envoyé à l'employé.", "en_verification": "Dossier en cours de vérification."}[decision]


@bp.post("/absences/<int:numero>/annuler")
@admin_requis
@action("admin.absences")
def absence_annuler(numero):
    """Retire une absence saisie par erreur ; le motif reste dans le journal."""
    a = db.get_or_404(Absence, numero)
    motif = v.texte(request.form.get("motif"), "Motif de l'annulation", 200, minimum=5)
    if a.decide_le:
        raise v.Invalide("Une décision est enregistrée sur cette absence : elle ne peut plus être annulée.")
    if a.fichier:
        raise v.Invalide("Un justificatif est joint à cette absence : elle ne peut pas être annulée.")
    journaliser("absence", f"Absence annulée : {a.user.nom_complet}, {a.date:%d/%m/%Y}. Motif : {motif}")
    notifier(a.user, "absence", f"Absence du {a.date:%d/%m/%Y} annulée", "", "/employee/absences")
    noter_correction(a.user, a.date, "Absence annulée", "absence", "aucune", motif, current_user)
    controle = controle_du(a.user_id, a.date)
    if controle is not None:
        controle.decide_le = controle.decide_par_id = None      # la journee peut etre verifiee a nouveau
        db.session.delete(a)
        db.session.flush()
        actualiser(a.user, a.date)
    else:
        db.session.delete(a)
    return "Absence annulée.", url_for("admin.absences")
