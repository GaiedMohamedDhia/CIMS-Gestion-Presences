"""Filtres et fonctions disponibles dans tous les gabarits."""
import hashlib
import json
from pathlib import Path

from flask import current_app, has_request_context, request, url_for
from flask_login import current_user
from flask_wtf.csrf import generate_csrf
from markupsafe import Markup, escape

from ..models import Notification
from ..models.compte import PREFERENCES
from ..services.activation import nombre_a_traiter
from ..services.courriels import STATUTS_EMAIL, smtp_actif
from ..services.journal import ACTIONS, lisible
from ..services.presences import STATUTS_JOUR
from ..services.reglages import reglage
from ..services.statistiques import demandes_en_attente
from .temps import JOURS, MOIS, aujourdhui, date_longue, duree, maintenant

# Couleur de badge par statut, toujours accompagnee d'un texte.
TONS = {
    "confirmee": "succes", "validee_manuellement": "succes", "terminee": "succes", "connecte": "succes", "signe": "succes",
    "biometrique_seul": "alerte", "a_justifier": "alerte", "en_verification": "info", "en_cours": "info", "en_pause": "info", "suspended": "alerte",
    "verification": "alerte", "anomalie": "danger", "absence_confirmee": "danger", "declaration_refusee": "danger", "erreur": "danger",
    "present": "succes", "active": "succes", "acceptee": "succes", "justifiee": "succes", "envoye": "succes",
    "absence_justifiee": "info", "teletravail": "info", "autorise": "info", "conge": "info", "apercu": "info",
    "en_retard": "alerte", "depart_anticipe": "alerte", "en_attente": "alerte", "pending": "alerte", "a_traiter": "alerte",
    "absent": "danger", "non_justifiee": "danger", "absence_non_justifiee": "danger", "refusee": "danger",
    "echec": "danger", "disabled": "danger", "succes": "succes",
}
_empreintes = {}


def icone(nom, classe=""):
    return Markup('<svg class="ic {}" aria-hidden="true"><use href="{}#{}"></use></svg>').format(
        classe, statique("vendor/lucide/icones.svg"), nom)


def statique(fichier):
    """Adresse d'un fichier statique avec son empreinte, pour ne pas garder une vieille version en cache."""
    if fichier not in _empreintes or current_app.debug:
        chemin = Path(current_app.static_folder) / fichier
        _empreintes[fichier] = hashlib.md5(chemin.read_bytes()).hexdigest()[:8] if chemin.is_file() else "0"
    return url_for("static", filename=fichier, v=_empreintes[fichier])


def badge(statut, libelle):
    return Markup('<span class="badge-cims ton-{}">{}</span>').format(TONS.get(statut, "neutre"), libelle)


def avatar(utilisateur, taille="", classe=""):
    if utilisateur is None:
        return Markup('<span class="avatar {} {}">?</span>').format(taille, classe)
    if utilisateur.avatar:
        contenu = Markup('<img src="{}" alt="" loading="lazy">').format(
            url_for("commun.avatar", utilisateur_id=utilisateur.id, v=utilisateur.avatar[:8]))
    else:
        contenu = escape(utilisateur.initiales)
    return Markup('<span class="avatar teinte-{} {} {}" aria-hidden="true">{}</span>').format(
        utilisateur.id % 6, taille, classe, contenu)


def options(lignes, champ="nom"):
    """Couples (numero, libelle) pour une liste deroulante."""
    return [(ligne.id, getattr(ligne, champ)) for ligne in lignes]


def url_page(**changements):
    """Adresse de la page courante avec quelques parametres remplaces (tri, page, filtres)."""
    parametres = {**request.args.to_dict(), **changements}
    return url_for(request.endpoint, **{**(request.view_args or {}), **{k: v for k, v in parametres.items() if v not in (None, "")}})


def _accessible(point):
    from ..admin import accessible      # le paquet admin charge lui-meme les services
    return accessible(point)


def enregistrer(app):
    app.jinja_env.filters.update(
        lisible=lisible, depuis_json=lambda t: json.loads(t) if t else {}, duree=duree, date_longue=date_longue, date_fr=lambda d: f"{d:%d/%m/%Y}" if d else "–",
        heure=lambda h: f"{h:%H:%M}" if h else "–", horodatage=lambda d: f"{d:%d/%m/%Y %H:%M}" if d else "–")
    app.jinja_env.globals.update(icone=icone, badge=badge, avatar=avatar, url_page=url_page, options=options, statique=statique, accessible=_accessible,
                                 csrf_token=generate_csrf, JOURS=JOURS, MOIS=MOIS, ACTIONS=ACTIONS,
                                 PREFERENCES=PREFERENCES, STATUTS_EMAIL=STATUTS_EMAIL, STATUTS_JOUR=STATUTS_JOUR)

    @app.context_processor
    def commun():
        if not has_request_context():      # email prepare par une tache de fond
            return {"reglage": reglage}
        connecte = current_user.is_authenticated
        theme = current_user.theme if connecte else request.cookies.get("cims_theme", "")
        return {
            "reglage": reglage, "MODE_DEMO": app.config["MODE_DEMO"], "SMTP_ACTIF": smtp_actif(), "MODE_TEST_EMAIL": app.config["MAIL_MODE_APERCU"],
            "ENVIRONNEMENT": app.config["ENVIRONNEMENT"], "aujourdhui": aujourdhui(), "maintenant": maintenant(),
            "theme": theme if theme in ("light", "dark", "auto") else reglage("theme_defaut"),
            "sidebar_reduite": request.cookies.get("cims_menu") == "reduit",
            "non_lues": Notification.query.filter_by(user_id=current_user.id, lu=False).count() if connecte else 0,
            "a_verifier": demandes_en_attente()["verifications"] if connecte and current_user.est_admin else 0,
            "activations": nombre_a_traiter() if connecte and current_user.est_admin else 0,
        }
