"""Aides communes aux vues : tri, pagination, retour apres un formulaire."""
from functools import wraps
from urllib.parse import urlsplit

from flask import flash, jsonify, redirect, request, url_for

from ..extensions import attend_json, db
from .validation import Invalide

PAR_PAGE = 12


def adresse_sure(adresse):
    """N'accepte qu'un chemin interne, pour ne pas rediriger vers un autre site."""
    if not adresse or not adresse.startswith("/") or adresse.startswith(("//", "/\\")) or "\\" in adresse:
        return None
    morceaux = urlsplit(adresse)
    return adresse if not morceaux.scheme and not morceaux.netloc else None


def page_precedente(defaut, **valeurs):
    referent = urlsplit(request.referrer or "")
    if referent.netloc == request.host:
        chemin = adresse_sure(referent.path + (f"?{referent.query}" if referent.query else ""))
        if chemin:
            return chemin
    return url_for(defaut, **valeurs)


def lister(requete, tris, defaut, sens="asc", par_page=PAR_PAGE):
    """Trie sur une colonne autorisee puis pagine."""
    cle = request.args.get("tri", defaut)
    ordre = request.args.get("ordre", sens)
    if cle not in tris:
        cle, ordre = defaut, sens
    colonnes = tris[cle] if isinstance(tris[cle], tuple) else (tris[cle],)
    requete = requete.order_by(*[c.desc() if ordre == "desc" else c.asc() for c in colonnes])
    return requete.paginate(page=max(1, request.args.get("page", 1, int)), per_page=par_page, error_out=False)


def action(defaut):
    """Vue POST : commit et message en cas de succes, annulation et message d'erreur sinon.

    La vue renvoie un message, ou un couple (message, adresse de retour).
    """
    def decorateur(vue):
        @wraps(vue)
        def enveloppe(*args, **kwargs):
            retour = None
            try:
                resultat = vue(*args, **kwargs)
                message, retour = resultat if isinstance(resultat, tuple) else (resultat, None)
                db.session.commit()
            except Invalide as erreur:
                db.session.rollback()
                if attend_json():
                    return jsonify(success=False, message=str(erreur)), 400
                flash(str(erreur), "danger")
                return redirect(page_precedente(defaut))
            if attend_json():
                return jsonify(success=True, message=message)
            flash(message, "success")
            return redirect(retour or page_precedente(defaut))
        return enveloppe
    return decorateur
