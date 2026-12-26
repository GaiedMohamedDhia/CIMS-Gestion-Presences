"""Application CIMS - Gestion intelligente des presences."""
from flask import Flask, jsonify, render_template, request, session
from flask_login import current_user, logout_user
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException

from config import RACINE, configuration_active
from .extensions import attend_json, csrf, db, limiter, login_manager, mail, migrate

VERSION = "3.0.0"

MESSAGES_ERREUR = {
    400: ("Demande invalide", "La demande n'a pas pu être comprise. Revenez en arrière puis réessayez."),
    403: ("Accès refusé", "Vous n'avez pas l'autorisation de consulter cette page."),
    404: ("Page introuvable", "Cette page n'existe pas ou a été déplacée."),
    405: ("Action non autorisée", "Cette action doit être lancée depuis l'application."),
    413: ("Fichier trop volumineux", "Le fichier envoyé dépasse la taille autorisée."),
    429: ("Trop de tentatives", "Patientez quelques minutes avant de réessayer."),
    500: ("Erreur interne", "Un problème est survenu. L'incident a été enregistré dans le journal du serveur."),
}


def create_app(configuration=None):
    configuration = configuration or configuration_active()
    configuration.verifier()
    app = Flask("cims", root_path=str(RACINE / "cims"), instance_path=str(configuration.DOSSIER_INSTANCE),
                template_folder=str(RACINE / "templates"), static_folder=str(RACINE / "static"))
    app.config.from_object(configuration)
    for dossier in ("DOSSIER_INSTANCE", "DOSSIER_PRIVE", "DOSSIER_SAUVEGARDES"):
        app.config[dossier].mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    migrate.init_app(app, db, directory=str(RACINE / "migrations"))
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Veuillez vous connecter pour continuer."
    login_manager.login_message_category = "info"
    csrf.init_app(app)
    limiter.init_app(app)
    mail.init_app(app)

    from .admin import bp as admin
    from .api import bp as api
    from .auth import bp as auth
    from .commun import bp as commun
    from .employee import bp as employee
    for bp in (auth, commun, admin, employee, api):
        app.register_blueprint(bp)

    from .utils.gabarits import enregistrer
    enregistrer(app)
    _securite(app)
    _erreurs(app)
    return app


def _securite(app):
    from .models import User
    from .services.reglages import reglage

    @login_manager.user_loader
    def charger(identifiant):
        numero, _, version = identifiant.partition(":")
        if not numero.isdigit():
            return None
        utilisateur = db.session.get(User, int(numero))
        # La version change avec le mot de passe : les autres sessions tombent.
        if utilisateur is None or str(utilisateur.session_version) != version:
            return None
        return utilisateur

    @login_manager.unauthorized_handler
    def non_connecte():
        from flask import flash, redirect, url_for
        if attend_json():
            return jsonify(success=False, message="Session expirée. Reconnectez-vous."), 401
        flash(login_manager.login_message, "info")
        suite = request.full_path.rstrip("?") if request.method == "GET" else None
        return redirect(url_for("auth.login", next=suite))

    @app.before_request
    def controler_session():
        if request.endpoint == "static":
            return
        if current_user.is_authenticated:
            session.permanent = True
            # Une restauration de la base invalide toutes les sessions ouvertes.
            epoque = reglage("epoque_sessions")
            if session.setdefault("epoque", epoque) != epoque or not current_user.is_active:
                logout_user()
                session.clear()

    @app.after_request
    def entetes(reponse):
        reponse.headers.setdefault("X-Content-Type-Options", "nosniff")
        reponse.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        reponse.headers.setdefault("Referrer-Policy", "same-origin")
        reponse.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        reponse.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; font-src 'self' data:; object-src 'none'; "
            "base-uri 'self'; form-action 'self'; frame-ancestors 'self'")
        if app.config["SESSION_COOKIE_SECURE"]:
            reponse.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        if request.endpoint != "static" and "Cache-Control" not in reponse.headers:
            reponse.headers["Cache-Control"] = "no-store"
        return reponse


def _erreurs(app):
    def repondre(code, detail=None):
        titre, message = MESSAGES_ERREUR.get(code, MESSAGES_ERREUR[400])
        message = detail or message
        if attend_json():
            return jsonify(success=False, message=message), code
        return render_template(f"errors/{code if code in (404, 500) else 'erreur'}.html",
                               code=code, titre=titre, message=message), code

    @app.errorhandler(CSRFError)
    def csrf_invalide(_):
        return repondre(400, "Le formulaire a expiré ou n'est pas authentique. Rechargez la page puis réessayez.")

    @app.errorhandler(HTTPException)
    def erreur_http(erreur):
        if erreur.code and erreur.code < 400:
            return erreur
        return repondre(erreur.code or 500)

    @app.errorhandler(Exception)
    def erreur_interne(erreur):
        db.session.rollback()
        app.logger.exception("Erreur non prevue sur %s", request.path)
        if app.config.get("PROPAGATE_EXCEPTIONS"):
            raise erreur
        return repondre(500)
