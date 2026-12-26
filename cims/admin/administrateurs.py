"""Comptes administrateurs, separes des employes."""
from flask import render_template, request
from flask_login import current_user
from sqlalchemy.orm import joinedload

from . import bp
from .employes import changer_statut
from ..extensions import db
from ..models import ActivityLog, EmployeeProfile, User
from ..models.compte import PERMISSIONS
from ..services.journal import journaliser
from ..services.signatures import signature_de
from ..utils import validation as v
from ..utils.acces import admin_requis
from ..utils.requetes import action


def _admin(numero):
    return User.query.filter_by(id=numero, role="admin").first_or_404()


def autre_responsable(u):
    """Un autre administrateur actif peut-il encore gerer les droits ?"""
    return any("administrateurs" in a.droits for a in User.query.filter(User.role == "admin", User.status == "active", User.id != u.id))


@bp.get("/administrators")
@admin_requis
def administrateurs():
    requete = User.query.options(joinedload(User.profile).joinedload(EmployeeProfile.department)).filter_by(role="admin")
    if request.args.get("archives") != "1":
        requete = requete.filter(User.status != "archived")
    return render_template("admin/administrateurs.html", liste=requete.order_by(User.nom, User.prenom).all(), PERMISSIONS=PERMISSIONS)


@bp.get("/administrators/<int:numero>")
@admin_requis
def administrateur(numero):
    u = _admin(numero)
    return render_template("admin/administrateur.html", u=u, PERMISSIONS=PERMISSIONS, signature=signature_de(u), connexions=ActivityLog.query.filter(
        ActivityLog.user_id == u.id, ActivityLog.action.in_(["connexion", "deconnexion"])).order_by(ActivityLog.id.desc()).limit(15).all())


@bp.post("/administrators/<int:numero>/permissions")
@admin_requis
@action("admin.administrateurs")
def administrateur_droits(numero):
    u = _admin(numero)
    if u.id == current_user.id:
        raise v.Invalide("Vous ne pouvez pas modifier vos propres droits.")
    choisis = [p for p in PERMISSIONS if p in request.form.getlist("droits")]
    if not choisis:
        raise v.Invalide("Choisissez au moins une rubrique.")
    if "administrateurs" not in choisis and not autre_responsable(u):
        raise v.Invalide("Un administrateur actif doit garder la gestion des administrateurs.")
    u.permissions = "*" if len(choisis) == len(PERMISSIONS) else ",".join(choisis)
    noms = "toutes les rubriques" if u.permissions == "*" else ", ".join(PERMISSIONS[p][0] for p in choisis)
    journaliser("role", f"Droits de {u.nom_complet} : {noms}")
    return f"Droits de {u.nom_complet} enregistrés."


@bp.post("/administrators/<int:numero>/statut")
@admin_requis
@action("admin.administrateurs")
def administrateur_statut(numero):
    u = _admin(numero)
    statut = v.choix(request.form.get("statut"), ("active", "disabled", "suspended", "archived"), "Statut")
    if statut != "active" and u.id != current_user.id and not autre_responsable(u):
        raise v.Invalide("Un administrateur actif doit garder la gestion des administrateurs.")
    if not changer_statut(u, statut):
        raise v.Invalide("Le compte a déjà ce statut.")
    return f"{u.nom_complet} : compte {u.libelle_statut.lower()}."
