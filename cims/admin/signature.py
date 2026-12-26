"""Signature electronique de l'administrateur connecte et documents produits."""
from flask import abort, current_app, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import or_
from sqlalchemy.orm import joinedload

from . import bp
from ..extensions import db
from ..models import Absence, LeaveRequest, SignedDocument, User
from ..models.controle import GENRES_DOCUMENT
from ..services import signatures
from ..services.documents import integrite, rapport_absence, rapport_conge
from ..utils import validation as v
from ..utils.acces import admin_requis
from ..utils.fichiers import servir
from ..utils.requetes import action, lister


@bp.get("/signature")
@admin_requis
def signature():
    ligne = signatures.signature_de(current_user)
    return render_template("admin/signature.html", s=ligne, sceau=signatures.etat_sceau(), url_publique=current_app.config["URL_PUBLIQUE"],
                           nombre=SignedDocument.query.filter_by(signataire_id=current_user.id, signe=True).count())


@bp.post("/signature/save")
@admin_requis
@action("admin.signature")
def signature_enregistrer():
    signatures.enregistrer(current_user._get_current_object(), request.form, request.files)
    return "Signature enregistrée.", url_for("admin.signature")


@bp.post("/signature/delete/<quoi>")
@admin_requis
@action("admin.signature")
def signature_retirer(quoi):
    if quoi not in ("signature", "cachet"):
        raise v.Invalide("Élément inconnu.")
    signatures.retirer(current_user, "fichier" if quoi == "signature" else "cachet")
    return "Signature supprimée." if quoi == "signature" else "Cachet supprimé.", url_for("admin.signature")


@bp.get("/signature/image/<quoi>")
@admin_requis
def signature_image(quoi):
    """Chacun ne voit que sa propre signature."""
    ligne = signatures.signature_de(current_user)
    if ligne is None or quoi not in ("signature", "cachet"):
        abort(404)
    reponse = servir("signatures", ligne.fichier if quoi == "signature" else ligne.cachet, piece_jointe=False)
    reponse.headers["Cache-Control"] = "no-store"
    return reponse


@bp.get("/documents")
@admin_requis
def documents():
    requete = SignedDocument.query.options(joinedload(SignedDocument.user))
    if request.args.get("genre") in GENRES_DOCUMENT:
        requete = requete.filter_by(genre=request.args["genre"])
    if request.args.get("signe") in ("1", "0"):
        requete = requete.filter_by(signe=request.args["signe"] == "1")
    q = request.args.get("search", "").strip()[:60]
    if q:
        requete = requete.outerjoin(User, SignedDocument.user_id == User.id).filter(or_(
            SignedDocument.reference.ilike(f"%{q}%"), SignedDocument.titre.ilike(f"%{q}%"), (User.prenom + " " + User.nom).ilike(f"%{q}%")))
    return render_template("admin/documents.html", page=lister(requete, {"date": SignedDocument.id}, "date", "desc", 15), genres=GENRES_DOCUMENT)


def _utilisable(document):
    if not integrite(document):
        current_app.logger.error("Document absent ou modifie : %s", document.reference)
        abort(404)


@bp.get("/documents/<int:numero>")
@admin_requis
def document(numero):
    d = db.get_or_404(SignedDocument, numero)
    _utilisable(d)
    return servir("documents", d.fichier, d.reference)


@bp.post("/documents/<int:numero>/sign")
@admin_requis
@action("admin.documents")
def document_signer(numero):
    """Produit une nouvelle version signee par l'administrateur connecte ; l'ancienne reste consultable."""
    d, moi = db.get_or_404(SignedDocument, numero), current_user._get_current_object()
    ligne = signatures.signature_de(moi)
    if ligne is None or not ligne.utilisable:
        raise v.Invalide("Configurez et autorisez d'abord votre signature électronique.")
    objet = db.session.get({"absence": Absence, "conge": LeaveRequest}.get(d.genre, Absence), d.objet_id or 0)
    if d.genre == "rapport" or objet is None or d.remplace:
        raise v.Invalide("Ce document ne peut pas être signé à nouveau : exportez le rapport une nouvelle fois.")
    neuf = rapport_absence(objet, moi) if d.genre == "absence" else rapport_conge(objet, moi)
    return f"Document signé : {neuf.reference}."
