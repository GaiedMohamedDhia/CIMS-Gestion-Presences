"""Suivi des autorisations de sortie et des conges."""
from flask import render_template, request
from flask_login import current_user
from sqlalchemy.orm import joinedload

from . import bp
from .employes import departements_actifs
from ..extensions import db
from ..models import Authorization, EmployeeProfile, LeaveRequest, LeaveType, User
from ..models.temps import STATUTS_DEMANDE
from ..services.demandes import decider, solde
from ..services.documents import derniers
from ..utils.acces import admin_requis
from ..utils.requetes import action, lister


def _liste(modele, tris):
    requete = modele.query.join(User, modele.user_id == User.id).join(EmployeeProfile).options(
        joinedload(modele.user).joinedload(User.profile).joinedload(EmployeeProfile.department))
    statut = request.args.get("statut", "en_attente")
    if statut in STATUTS_DEMANDE:
        requete = requete.filter(modele.statut == statut)
    if request.args.get("departement", type=int):
        requete = requete.filter(EmployeeProfile.department_id == request.args.get("departement", type=int))
    q = request.args.get("search", "").strip()[:60]
    if q:
        requete = requete.filter((User.prenom + " " + User.nom).ilike(f"%{q}%"))
    compte = dict(db.session.query(modele.statut, db.func.count(modele.id)).group_by(modele.statut).all())
    return {"page": lister(requete, tris, "depot", "desc"), "statut": statut, "compte": compte, "statuts": STATUTS_DEMANDE,
            "departements": departements_actifs()}


@bp.get("/authorizations")
@admin_requis
def authorizations():
    return render_template("admin/authorizations.html", **_liste(
        Authorization, {"depot": Authorization.id, "date": Authorization.date, "nom": (User.nom, User.prenom)}))


@bp.get("/leaves")
@admin_requis
def leaves():
    contexte = _liste(LeaveRequest, {"depot": LeaveRequest.id, "date": LeaveRequest.date_debut, "nom": (User.nom, User.prenom)})
    soldes = {c.id: solde(c.user, c.date_debut.year)["restant"] for c in contexte["page"].items if c.type.deductible}
    return render_template("admin/leaves.html", soldes=soldes, documents=derniers("conge", [c.id for c in contexte["page"].items]), types=LeaveType.query.order_by(LeaveType.id).all(), **contexte)


def _repondre(demande):
    accepter = request.form.get("action") == "acceptee"
    decider(demande, accepter, request.form.get("commentaire"), current_user)
    return "Demande acceptée." if accepter else "Demande refusée."


@bp.post("/authorization/<int:numero>/respond")
@admin_requis
@action("admin.authorizations")
def autorisation_repondre(numero):
    return _repondre(db.get_or_404(Authorization, numero))


@bp.post("/leave/<int:numero>/respond")
@admin_requis
@action("admin.leaves")
def conge_repondre(numero):
    return _repondre(db.get_or_404(LeaveRequest, numero))
