"""Tableau de bord et gestion des comptes."""
from io import BytesIO

from flask import abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user
from openpyxl import Workbook
from sqlalchemy import or_
from sqlalchemy.orm import joinedload

from . import bp
from ..extensions import db
from ..models import (Absence, ActivityLog, Attendance, Authorization, Department, EmployeeProfile, LeaveRequest,
                      User, WorkSchedule)
from ..models.compte import ROLES, STATUTS_COMPTE
from ..services import activation, imports
from ..services.comptes import (appliquer_dossier, appliquer_identite, creer_utilisateur, dernier_admin,
                                envoyer_reinitialisation, prochain_matricule)
from ..services.courriels import envoyer
from ..services.demandes import solde
from ..services.exports import telecharger
from ..services.horaires import Calendrier
from ..services.journal import journaliser
from ..services.statistiques import aujourd_hui, controles, demandes_en_attente, resume
from ..utils import validation as v
from ..utils.acces import admin_requis
from ..utils.requetes import action, lister
from ..utils.temps import aujourdhui, bornes, lire_date


FILTRES_STATUT = {"verification": "En attente de vérification", "pending": "En attente d'activation", "active": "Actif", "disabled": "Inactif",
                  "suspended": "Suspendu", "archived": "Archivé"}


def departements_actifs():
    return Department.query.filter_by(archive=False).order_by(Department.nom).all()


@bp.get("/dashboard")
@admin_requis
def dashboard():
    departement = request.args.get("departement", type=int)
    debut, fin = bornes("mois")
    debut, fin = lire_date(request.args.get("debut"), debut), lire_date(request.args.get("fin"), fin)
    if fin < debut:
        debut, fin = fin, debut
    return render_template(
        "admin/dashboard.html", jour=aujourd_hui(departement), attente=demandes_en_attente(), debut=debut, fin=fin,
        stats=resume(debut, fin, departement), controle=controles(debut, fin, departement), departements=departements_actifs(), departement=departement,
        activites=ActivityLog.query.order_by(ActivityLog.id.desc()).limit(8).all())


def _filtrer_employes():
    """Employes seulement : les administrateurs ont leur propre page."""
    requete = User.query.filter(User.role == "employee").join(EmployeeProfile).outerjoin(Department, EmployeeProfile.department_id == Department.id) \
        .options(joinedload(User.profile).joinedload(EmployeeProfile.department))
    q = request.args.get("search", "").strip()[:60]
    if q:
        motif = f"%{q}%"
        requete = requete.filter(or_(User.nom.ilike(motif), User.prenom.ilike(motif), User.email.ilike(motif),
                                     (User.prenom + " " + User.nom).ilike(motif), EmployeeProfile.poste.ilike(motif),
                                     EmployeeProfile.matricule.ilike(motif)))
    statut = request.args.get("statut", "")
    if statut in ("suspended", "disabled"):
        requete = requete.filter(User.status == "disabled", User.suspendu.is_(statut == "suspended"))
    elif statut in ("pending", "verification"):
        requete = requete.filter(User.status == "pending", User.email_verified.is_(statut == "pending"))
    elif statut in STATUTS_COMPTE:
        requete = requete.filter(User.status == statut)
    elif statut != "tous":
        requete = requete.filter(User.status != "archived")
    if request.args.get("departement", type=int):
        requete = requete.filter(EmployeeProfile.department_id == request.args.get("departement", type=int))
    if request.args.get("genre") in ("Homme", "Femme"):
        requete = requete.filter(User.genre == request.args["genre"])
    return requete


@bp.get("/employees")
@admin_requis
def employees():
    page = lister(_filtrer_employes(), {
        "nom": (User.nom, User.prenom), "matricule": EmployeeProfile.matricule, "departement": Department.nom,
        "embauche": EmployeeProfile.date_embauche, "connexion": User.last_login}, "nom", par_page=10)
    return render_template("admin/employees.html", page=page, departements=departements_actifs(),
                           statuts=FILTRES_STATUT)


@bp.get("/employees/export.<format_>")
@admin_requis
def employees_export(format_):
    if format_ not in ("csv", "xlsx", "pdf"):
        abort(404)
    lignes = [[u.profile.matricule, u.nom_complet, u.email, u.telephone or "–",
               u.profile.department.nom if u.profile.department else "–", u.profile.poste or "–", u.libelle_statut]
              for u in _filtrer_employes().order_by(User.nom, User.prenom)]
    journaliser("export", f"Liste des employés ({format_}, {len(lignes)} lignes)")
    db.session.commit()
    return telecharger({"titre": "Liste des employés", "periode": f"Situation au {aujourdhui():%d/%m/%Y}", "cible": "",
                        "colonnes": ["Matricule", "Nom", "Email", "Téléphone", "Département", "Poste", "Statut"],
                        "lignes": lignes, "stats": [("Comptes", len(lignes))]}, format_, "employes")


def _peut_nommer(role):
    """Creer ou modifier un administrateur demande la gestion des administrateurs."""
    if role == "admin" and "administrateurs" not in current_user.droits:
        raise v.Invalide("Vous n'avez pas le droit de gérer les administrateurs.")


def _formulaire(utilisateur, valeurs, erreur=None):
    return render_template(
        "admin/employee_form.html", utilisateur=utilisateur, valeurs=valeurs, erreur=erreur,
        departements=departements_actifs(), prochain=prochain_matricule(),
        horaires=WorkSchedule.query.filter_by(archive=False, special=False).order_by(WorkSchedule.nom).all())


@bp.route("/employee/add", methods=["GET", "POST"])
@admin_requis
def employee_add():
    if request.method == "GET":
        return _formulaire(None, {"role": "admin"} if request.args.get("role") == "admin" else {})
    try:
        role = v.choix(request.form.get("role"), ROLES, "Rôle")
        _peut_nommer(role)
        mdp = request.form.get("password") or None
        u = creer_utilisateur(request.form, role=role, mot_de_passe=mdp, avertir=True)
        journaliser("compte_creation", f"{u.nom_complet} ({u.email}), {u.libelle_role.lower()}")
        db.session.commit()
    except v.Invalide as erreur:
        db.session.rollback()
        return _formulaire(None, request.form, str(erreur)), 400
    flash(f"Le compte de {u.nom_complet} est créé.", "success")
    return redirect(url_for("admin.employee_detail", numero=u.id))


@bp.route("/employee/<int:numero>/edit", methods=["GET", "POST"])
@admin_requis
def employee_edit(numero):
    u = db.get_or_404(User, numero)
    if request.method == "GET":
        p = u.profile
        return _formulaire(u, {
            "prenom": u.prenom, "nom": u.nom, "email": u.email, "genre": u.genre, "telephone": u.telephone, "role": u.role,
            "matricule": p.matricule, "poste": p.poste, "department_id": str(p.department_id or ""),
            "schedule_id": str(p.schedule_id or ""), "solde_annuel": f"{p.solde_annuel:g}",
            "date_embauche": p.date_embauche.isoformat() if p.date_embauche else ""})
    try:
        role = v.choix(request.form.get("role"), ROLES, "Rôle")
        _peut_nommer(role)
        _peut_nommer(u.role)
        if role != u.role:
            if u.id == current_user.id:
                raise v.Invalide("Vous ne pouvez pas changer votre propre rôle.")
            if dernier_admin(u):
                raise v.Invalide("Il doit rester au moins un administrateur actif.")
            journaliser("role", f"{u.nom_complet} : {u.libelle_role} → {ROLES[role]}")
            u.role, u.permissions = role, "*"
            u.session_version += 1
        appliquer_identite(u, request.form)
        appliquer_dossier(u, request.form)
        journaliser("compte_modification", f"{u.nom_complet} ({u.email})")
        db.session.commit()
    except v.Invalide as erreur:
        db.session.rollback()
        return _formulaire(u, request.form, str(erreur)), 400
    flash("Le compte est à jour.", "success")
    return redirect(url_for("admin.employee_detail", numero=u.id))


@bp.get("/employee/<int:numero>")
@admin_requis
def employee_detail(numero):
    u = db.get_or_404(User, numero)
    if u.est_admin:
        return redirect(url_for("admin.administrateur", numero=u.id))
    debut, fin = bornes("annee")

    def derniers(modele, colonne):
        return modele.query.filter_by(user_id=u.id).order_by(colonne.desc()).limit(8).all()
    return render_template(
        "admin/employee_detail.html", u=u, stats=resume(debut, fin, user_id=u.id), solde=solde(u),
        horaire=Calendrier().horaire(u, aujourdhui()), presences=derniers(Attendance, Attendance.date),
        absences=derniers(Absence, Absence.date), autorisations=derniers(Authorization, Authorization.id),
        conges=derniers(LeaveRequest, LeaveRequest.id))


def changer_statut(u, statut):
    if u.id == current_user.id:
        raise v.Invalide("Vous ne pouvez pas modifier le statut de votre propre compte.")
    if statut != "active" and dernier_admin(u):
        raise v.Invalide("Il doit rester au moins un administrateur actif.")
    if u.est_admin:
        _peut_nommer("admin")
    if u.cle_statut == statut:
        return False
    if statut == "active" and (u.status == "pending" or u.demande_refusee):
        activation.decider(u, True, garant=True)
        return True
    if u.status == "pending" and u.email_verified:
        raise v.Invalide(f"La demande de {u.nom_complet} attend une décision : acceptez-la ou refusez-la avec un motif.")
    ancien = u.libelle_statut
    u.status, u.suspendu = "disabled" if statut == "suspended" else statut, statut == "suspended"
    if statut != "active":
        u.session_version += 1      # ferme ses sessions et ses connexions memorisees
    elif not u.email_verified:
        u.email_verified = True     # l'administrateur se porte garant de l'adresse
    journaliser("compte_archivage" if statut == "archived" else "compte_statut",
                f"{u.nom_complet} : {ancien} → {STATUTS_COMPTE[statut]}")
    return True


@bp.post("/employee/<int:numero>/statut")
@admin_requis
@action("admin.employees")
def employee_statut(numero):
    u = db.get_or_404(User, numero)
    statut = v.choix(request.form.get("statut"), ("active", "disabled", "suspended", "archived"), "Statut")
    if not changer_statut(u, statut):
        raise v.Invalide("Le compte a déjà ce statut.")
    return f"{u.nom_complet} : compte {u.libelle_statut.lower()}."


@bp.post("/employees/actions")
@admin_requis
@action("admin.employees")
def employees_actions():
    numeros = {int(n) for n in request.form.getlist("ids") if n.isdigit()}
    if not numeros:
        raise v.Invalide("Sélectionnez au moins un employé.")
    geste = v.choix(request.form.get("geste"), ("active", "disabled", "suspended", "archived", "departement"), "Action")
    equipe = User.query.filter(User.id.in_(numeros), User.role == "employee").all()
    if not equipe:
        raise v.Invalide("Sélectionnez au moins un employé.")
    if geste == "departement":
        d = db.session.get(Department, request.form.get("department_id", type=int) or 0)
        if d is None or d.archive:
            raise v.Invalide("Choisissez un département.")
        for u in equipe:
            u.profile.department_id = d.id
        journaliser("compte_modification", f"{len(equipe)} compte(s) affecté(s) à {d.nom}")
        return f"{len(equipe)} compte(s) affecté(s) à {d.nom}."
    nb = sum(changer_statut(u, geste) for u in equipe)
    return f"{nb} compte(s) modifié(s)."


@bp.post("/employee/<int:numero>/email")
@admin_requis
@action("admin.employees")
def employee_email(numero):
    u = db.get_or_404(User, numero)
    if u.est_admin:
        _peut_nommer("admin")
    sujet = v.texte(request.form.get("sujet"), "Sujet", 150, minimum=3).replace("\n", " ").replace("\r", " ")
    message = v.texte(request.form.get("message"), "Message", 4000, minimum=5)
    ligne = envoyer("message", u.email, sujet, utilisateur=u, texte=message, expediteur=current_user.nom_complet)
    journaliser("email", f"Message adressé à {u.nom_complet}")
    return "Email mis en file d'envoi." if ligne.statut == "en_attente" else \
        f"Email conservé en aperçu, non envoyé. {ligne.erreur}".strip()


@bp.post("/employee/<int:numero>/reset")
@admin_requis
@action("admin.employees")
def employee_reset(numero):
    u = db.get_or_404(User, numero)
    if u.est_admin:
        _peut_nommer("admin")
    if u.status != "active":
        raise v.Invalide("Activez d'abord ce compte.")
    envoyer_reinitialisation(u)
    journaliser("mot_de_passe", f"Lien de réinitialisation préparé pour {u.nom_complet}")
    return "Lien de réinitialisation préparé (valable 30 minutes)."


@bp.route("/employees/import", methods=["GET", "POST"])
@admin_requis
def importer():
    lignes, cle, erreur = None, None, None
    if request.method == "POST":
        try:
            lignes = imports.analyser(request.files.get("fichier"))
            cle = imports.mettre_en_attente(lignes)
        except v.Invalide as cause:
            erreur = str(cause)
    return render_template("admin/import.html", lignes=lignes, cle=cle, erreur=erreur, colonnes=imports.COLONNES)


@bp.post("/employees/import/confirm")
@admin_requis
@action("admin.importer")
def importer_confirmer():
    crees = imports.confirmer(request.form.get("cle"), request.form.get("avertir") == "1")
    journaliser("import", f"{len(crees)} compte(s) employé créé(s) par import")
    return f"{len(crees)} compte(s) créé(s).", url_for("admin.employees")


@bp.get("/employees/import/modele.<format_>")
@admin_requis
def importer_modele(format_):
    if format_ not in ("csv", "xlsx"):
        abort(404)
    exemple = ["Prenom", "Nom", "prenom.nom@exemple.tn", "Femme", "71 000 000", "", "SI", "Technicienne", "2026-01-05"]
    if format_ == "csv":
        return telecharger({"colonnes": imports.COLONNES, "lignes": [exemple]}, "csv", "modele_import")
    classeur, sortie = Workbook(), BytesIO()
    classeur.active.append(imports.COLONNES)
    classeur.active.append(exemple)
    classeur.save(sortie)
    sortie.seek(0)
    return send_file(sortie, as_attachment=True, download_name="cims_modele_import.xlsx")
