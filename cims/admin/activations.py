"""Demandes d'activation des comptes crees par inscription."""
from flask import render_template, request
from sqlalchemy import or_
from sqlalchemy.orm import joinedload, selectinload

from . import bp
from .employes import departements_actifs
from ..extensions import db
from ..models import EmployeeProfile, User
from ..services import activation
from ..utils.acces import admin_requis
from ..utils.requetes import action, lister


@bp.get("/activations")
@admin_requis
def activations():
    demande, etat = request.args.get("demande", type=int), request.args.get("statut", "a_traiter")
    requete = activation.filtrer("" if demande else etat).join(EmployeeProfile) \
        .options(joinedload(User.profile).joinedload(EmployeeProfile.department), selectinload(User.decisions))
    if demande:
        requete = requete.filter(User.id == demande)
    q = request.args.get("search", "").strip()[:60]
    if q:
        motif = f"%{q}%"
        requete = requete.filter(or_((User.prenom + " " + User.nom).ilike(motif), User.email.ilike(motif), User.telephone.ilike(motif)))
    if request.args.get("departement", type=int):
        requete = requete.filter(EmployeeProfile.department_id == request.args.get("departement", type=int))
    return render_template(
        "admin/activations.html", page=lister(requete, {"date": User.created_at}, "date", "desc", 9), etat=etat, demande=demande,
        etats=activation.ETATS, compte={e: activation.filtrer(e).count() for e in activation.ETATS},
        departements=departements_actifs(), sans_destinataire=activation.sans_destinataire())


@bp.post("/activations/<int:numero>/accepter")
@admin_requis
@action("admin.activations")
def activation_accepter(numero):
    u = db.get_or_404(User, numero)
    ligne = activation.decider(u, True)
    return f"Le compte de {u.nom_complet} est activé. {activation.suite_email(ligne)}"


@bp.post("/activations/<int:numero>/refuser")
@admin_requis
@action("admin.activations")
def activation_refuser(numero):
    u = db.get_or_404(User, numero)
    ligne = activation.decider(u, False, request.form.get("motif"))
    return f"La demande de {u.nom_complet} est refusée. {activation.suite_email(ligne)}"
