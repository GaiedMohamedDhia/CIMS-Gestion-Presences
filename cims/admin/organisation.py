"""Departements, horaires, jours feries et types de conge."""
from flask import render_template, request
from sqlalchemy.orm import joinedload

from . import bp
from ..extensions import db
from ..models import Department, EmployeeProfile, Holiday, LeaveRequest, LeaveType, WorkSchedule
from ..services.journal import journaliser
from ..utils import validation as v
from ..utils.acces import admin_requis
from ..utils.requetes import action


def _unique(modele, colonne, valeur, sauf, message):
    if modele.query.filter(db.func.lower(colonne) == valeur.lower(), modele.id != (sauf or 0)).first():
        raise v.Invalide(message)


def _ligne(modele):
    numero = request.form.get("id", type=int)
    return db.get_or_404(modele, numero) if numero else None


@bp.get("/departments")
@admin_requis
def departments():
    archives = request.args.get("archives") == "1"
    liste = Department.query.options(joinedload(Department.profils).joinedload(EmployeeProfile.user)) \
        .filter_by(archive=archives).order_by(Department.nom).all()
    return render_template("admin/departments.html", liste=liste, archives=archives,
                           horaires=WorkSchedule.query.filter_by(archive=False, special=False).order_by(WorkSchedule.nom).all())


@bp.post("/departments/save")
@admin_requis
@action("admin.departments")
def department_save():
    d = _ligne(Department)
    nom, code = v.texte(request.form.get("nom"), "Nom", 100, minimum=2), v.texte(request.form.get("code"), "Code", 12).upper()
    with db.session.no_autoflush:
        _unique(Department, Department.nom, nom, d and d.id, "Un département porte déjà ce nom.")
        _unique(Department, Department.code, code, d and d.id, "Ce code est déjà utilisé.")
    nouveau = d is None
    if nouveau:
        d = Department()
        db.session.add(d)
    d.nom, d.code = nom, code
    d.description = v.texte(request.form.get("description"), "Description", 255, requis=False)
    horaire = db.session.get(WorkSchedule, request.form.get("schedule_id", type=int) or 0)
    d.schedule_id = horaire.id if horaire else None
    journaliser("organisation", f"Département {'ajouté' if nouveau else 'modifié'} : {nom}")
    return f"Département « {nom} » enregistré."


@bp.post("/departments/<int:numero>/archive")
@admin_requis
@action("admin.departments")
def department_archive(numero):
    d = db.get_or_404(Department, numero)
    if not d.archive and d.effectif:
        raise v.Invalide(f"{d.effectif} employé(s) sont encore affectés à ce département.")
    d.archive = not d.archive
    journaliser("organisation", f"Département {'archivé' if d.archive else 'réactivé'} : {d.nom}")
    return f"Département {'archivé' if d.archive else 'réactivé'}."


@bp.get("/schedules")
@admin_requis
def schedules():
    return render_template(
        "admin/schedules.html", horaires=WorkSchedule.query.order_by(WorkSchedule.archive, WorkSchedule.special, WorkSchedule.nom).all(),
        feries=sorted(Holiday.query.all(), key=lambda f: ((0, f.date.month, f.date.day) if f.annuel else (1, f.date.toordinal(), 0))),
        types=LeaveType.query.order_by(LeaveType.id).all())


@bp.post("/schedules/save")
@admin_requis
@action("admin.schedules")
def schedule_save():
    h, f = _ligne(WorkSchedule), request.form
    nom = v.texte(f.get("nom"), "Nom", 80, minimum=2)
    debut, fin = v.heure_requise(f.get("heure_debut"), "Début"), v.heure_requise(f.get("heure_fin"), "Fin")
    pause_debut = v.heure_requise(f["pause_debut"], "Début de pause") if f.get("pause_debut") else None
    pause = v.nombre(f.get("pause_minutes") or 0, "Durée de pause", 0, 240)
    tolerance = v.nombre(f.get("tolerance_minutes") or 0, "Tolérance", 0, 120)
    jours = sorted({int(j) for j in f.getlist("jours") if j in "0123456" and len(j) == 1})
    special = f.get("special") == "1"
    if fin <= debut:
        raise v.Invalide("L'heure de fin doit suivre l'heure de début.")
    if not jours:
        raise v.Invalide("Choisissez au moins un jour ouvrable.")
    if pause and not pause_debut:
        raise v.Invalide("Indiquez l'heure de début de la pause.")
    if pause_debut and not debut < pause_debut < fin:
        raise v.Invalide("La pause doit se trouver pendant l'horaire de travail.")
    d_debut = d_fin = None
    if special:
        d_debut, d_fin = v.date_requise(f.get("date_debut"), "Début de période"), v.date_requise(f.get("date_fin"), "Fin de période")
        if d_fin < d_debut:
            raise v.Invalide("La période spéciale est inversée.")
        if WorkSchedule.query.filter(WorkSchedule.special, ~WorkSchedule.archive, WorkSchedule.id != (h.id if h else 0),
                                     WorkSchedule.date_debut <= d_fin, WorkSchedule.date_fin >= d_debut).first():
            raise v.Invalide("Un autre horaire spécial couvre déjà cette période.")
    if h and h.par_defaut and special:
        raise v.Invalide("L'horaire par défaut ne peut pas devenir un horaire spécial.")
    with db.session.no_autoflush:
        _unique(WorkSchedule, WorkSchedule.nom, nom, h and h.id, "Un horaire porte déjà ce nom.")
    nouveau = h is None
    if nouveau:
        h = WorkSchedule()
        db.session.add(h)
    h.nom, h.heure_debut, h.heure_fin, h.pause_debut, h.pause_minutes = nom, debut, fin, pause_debut, pause
    h.tolerance_minutes, h.jours, h.special = tolerance, ",".join(map(str, jours)), special
    h.date_debut, h.date_fin = d_debut, d_fin
    h.ramadan = special and f.get("ramadan") == "1"
    if h.ramadan:
        WorkSchedule.query.filter(WorkSchedule.id != (h.id or 0)).update({"ramadan": False}, synchronize_session="fetch")
    if f.get("par_defaut") == "1" and not special:
        WorkSchedule.query.update({"par_defaut": False})
        h.par_defaut = True
    journaliser("organisation", f"Horaire {'ajouté' if nouveau else 'modifié'} : {nom}")
    return f"Horaire « {nom} » enregistré. Les journées déjà calculées ne changent pas."


@bp.post("/schedules/<int:numero>/archive")
@admin_requis
@action("admin.schedules")
def schedule_archive(numero):
    h = db.get_or_404(WorkSchedule, numero)
    if h.par_defaut:
        raise v.Invalide("L'horaire par défaut ne peut pas être archivé.")
    h.archive = not h.archive
    journaliser("organisation", f"Horaire {'archivé' if h.archive else 'réactivé'} : {h.nom}")
    return f"Horaire {'archivé' if h.archive else 'réactivé'}."


@bp.post("/holidays/save")
@admin_requis
@action("admin.schedules")
def holiday_save():
    f = _ligne(Holiday)
    jour, nom = v.date_requise(request.form.get("date")), v.texte(request.form.get("nom"), "Nom", 100, minimum=2)
    if Holiday.query.filter(Holiday.date == jour, Holiday.id != (f.id if f else 0)).first():
        raise v.Invalide("Un jour férié existe déjà à cette date.")
    if f is None:
        f = Holiday()
        db.session.add(f)
    f.date, f.nom, f.annuel = jour, nom, request.form.get("annuel") == "1"
    journaliser("organisation", f"Jour férié enregistré : {nom}, {jour:%d/%m/%Y}")
    return f"« {nom} » enregistré."


@bp.post("/holidays/<int:numero>/delete")
@admin_requis
@action("admin.schedules")
def holiday_delete(numero):
    f = db.get_or_404(Holiday, numero)
    journaliser("organisation", f"Jour férié supprimé : {f.nom}, {f.date:%d/%m/%Y}")
    db.session.delete(f)
    return "Jour férié supprimé."


@bp.post("/leave-types/save")
@admin_requis
@action("admin.schedules")
def leave_type_save():
    t = _ligne(LeaveType)
    nom = v.texte(request.form.get("nom"), "Nom", 80, minimum=2)
    with db.session.no_autoflush:
        _unique(LeaveType, LeaveType.nom, nom, t and t.id, "Ce type de congé existe déjà.")
    deductible = request.form.get("deductible") == "1"
    if t and t.deductible != deductible and LeaveRequest.query.filter_by(type_id=t.id).first():
        raise v.Invalide("Ce type est déjà utilisé : son effet sur le solde ne peut plus changer.")
    if t is None:
        t = LeaveType()
        db.session.add(t)
    t.nom, t.deductible, t.justificatif_requis = nom, deductible, request.form.get("justificatif_requis") == "1"
    journaliser("organisation", f"Type de congé enregistré : {nom}")
    return f"Type « {nom} » enregistré."


@bp.post("/leave-types/<int:numero>/archive")
@admin_requis
@action("admin.schedules")
def leave_type_archive(numero):
    t = db.get_or_404(LeaveType, numero)
    if not t.archive and LeaveType.query.filter_by(archive=False).count() == 1:
        raise v.Invalide("Il doit rester au moins un type de congé.")
    t.archive = not t.archive
    journaliser("organisation", f"Type de congé {'archivé' if t.archive else 'réactivé'} : {t.nom}")
    return f"Type {'archivé' if t.archive else 'réactivé'}."
