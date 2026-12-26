"""Inscription, connexion, codes par email et recuperation : meme parcours que PixelDesk.

- Une reponse ne revele jamais si un compte existe.
- Entre le mot de passe et le code, la personne n'est pas connectee : la session ne garde qu'une attente de 15 minutes.
"""
import time
from datetime import datetime, timedelta

from flask import abort, current_app, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from . import bp
from ..extensions import db, limiter
from ..models import Department, User
from ..services import codes
from ..services.codes import CodeRefuse
from ..services.comptes import confirmer_adresse, creer_utilisateur
from ..services.courriels import EnvoiError, smtp_actif, verifier_service
from ..services.jetons import consommer_jeton, trouver_jeton
from ..services.journal import journaliser
from ..services.reglages import reglage
from ..utils import validation as v
from ..utils.fichiers import enregistrer_avatar, servir, supprimer
from ..utils.requetes import adresse_sure
from ..utils.temps import maintenant

ESSAIS_MAX, BLOCAGE_MINUTES = 5, 15
ATTENTE_MAX = timedelta(minutes=15)
IDENTIFIANTS_REFUSES = "Email ou mot de passe incorrect."
RECUPERATION = ("Si un compte correspond à cette adresse, un code vient d'être envoyé. "
                "Vérifiez votre boîte de réception et les indésirables.")


def accueil(utilisateur):
    return url_for("admin.dashboard" if utilisateur.est_admin else "employee.dashboard")


def _poser_attente(motif, **donnees):
    session["attente_" + motif] = {**donnees, "depuis": maintenant().isoformat()}


def _attente(motif):
    """Donnees de l'etape en cours, avec son age en secondes ; None si elle est absente ou expiree."""
    donnees = session.get("attente_" + motif)
    try:
        age = maintenant() - datetime.fromisoformat(donnees["depuis"])
    except (KeyError, TypeError, ValueError):
        return None
    if age > ATTENTE_MAX:
        session.pop("attente_" + motif)
        return None
    return {**donnees, "age": int(age.total_seconds())}


def _compte_en_attente(motif):
    donnees = _attente(motif)
    if donnees is None:
        return None
    if motif == codes.REINITIALISATION:
        # La session est lisible par le navigateur : elle ne contient que l'adresse saisie, jamais « compte trouve ».
        return _compte_recuperable(donnees["email"])
    utilisateur = db.session.get(User, donnees["uid"])
    return utilisateur if utilisateur and utilisateur.status in ("active", "pending") else None


def _compte_recuperable(adresse):
    utilisateur = User.query.filter_by(email=adresse).first()
    if utilisateur is None or (utilisateur.is_demo and not current_app.config["MODE_DEMO"]):
        return None
    return utilisateur if utilisateur.status in ("active", "pending") else None


def _suivre_demande(utilisateur):
    """Ouvre la page d'attente : la personne a prouve son identite, mais elle n'est pas connectee."""
    utilisateur.failed_logins, utilisateur.locked_until = 0, None
    db.session.commit()
    session["demande"] = {"uid": utilisateur.id, "version": utilisateur.session_version}
    return redirect(url_for("auth.activation"))


def _demandeur():
    donnees = session.get("demande") or {}
    utilisateur = db.session.get(User, donnees.get("uid", 0))
    if utilisateur is None or utilisateur.session_version != donnees.get("version") or not utilisateur.email_verified:
        return None
    return utilisateur if utilisateur.status in ("pending", "active") or utilisateur.demande_refusee else None


def _envoyer(utilisateur, motif):
    """Demande un code. La cause d'un echec est gardee pour la page de saisie, qui n'annonce alors aucun envoi."""
    session.pop("echec_envoi", None)
    try:
        codes.demander(utilisateur, motif)
        return True
    except CodeRefuse as cause:
        flash(str(cause), "warning")
    except EnvoiError as cause:
        session["echec_envoi"] = {"motif": motif, "cause": str(cause)}
    return False


def _page_code(utilisateur, motif, erreur=None, **textes):
    echec = session.get("echec_envoi") or {}
    contexte = {"echec_envoi": echec.get("cause", "") if echec.get("motif") == motif else "",
                "adresse": codes.adresse_masquee(utilisateur) if utilisateur else "",
                "sans_code": motif != codes.REINITIALISATION and not codes.code_en_attente(utilisateur, motif),
                "attente_renvoi": codes.secondes_avant_renvoi(utilisateur, motif) if utilisateur else 0,
                "minutes": max(1, current_app.config["OTP_VALIDITE"] // 60), "longueur": current_app.config["OTP_LONGUEUR"],
                "motif": motif, "erreur": erreur, "compte_demo": bool(utilisateur and utilisateur.is_demo)}
    return render_template("auth/code.html", **{**contexte, **textes}), 400 if erreur else 200


def _ouvrir_session(utilisateur, message, souvenir=False, suite=None):
    utilisateur.failed_logins, utilisateur.locked_until, utilisateur.last_login = 0, None, maintenant()
    journaliser("connexion", "Connexion réussie", acteur=utilisateur)
    db.session.commit()
    session.clear()
    login_user(utilisateur, remember=souvenir)
    flash(message, "success")
    return redirect(suite or accueil(utilisateur))


def code_exige(utilisateur):
    """Second facteur : choisi par la personne, et toujours actif pour un administrateur des que l'envoi fonctionne."""
    return not utilisateur.is_demo and (utilisateur.double_facteur or utilisateur.est_admin and smtp_actif())


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("15 per minute; 100 per hour", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(accueil(current_user))
    if request.method == "GET":
        return render_template("auth/login.html", email="", erreur=None)

    adresse, mot_de_passe = (request.form.get("email") or "").strip().lower(), request.form.get("password") or ""
    erreur, utilisateur = None, None
    if not adresse or not mot_de_passe:
        erreur = "Saisissez votre email et votre mot de passe."
    else:
        utilisateur = User.query.filter_by(email=adresse[:150]).first()
        if utilisateur and utilisateur.locked_until and utilisateur.locked_until > maintenant():
            erreur = f"Trop de tentatives. Ce compte est bloqué jusqu'à {utilisateur.locked_until:%H:%M}."
        elif utilisateur is None:
            # Meme temps de calcul que pour un compte existant.
            User(password_hash=_empreinte_leurre()).verifier_mot_de_passe(mot_de_passe)
            erreur = IDENTIFIANTS_REFUSES
        elif not utilisateur.verifier_mot_de_passe(mot_de_passe):
            erreur = IDENTIFIANTS_REFUSES
            utilisateur.failed_logins += 1
            if utilisateur.failed_logins >= ESSAIS_MAX:
                utilisateur.failed_logins = 0
                utilisateur.locked_until = maintenant() + timedelta(minutes=BLOCAGE_MINUTES)
                erreur = f"Trop de tentatives. Ce compte est bloqué pendant {BLOCAGE_MINUTES} minutes."
        elif utilisateur.is_demo and not current_app.config["MODE_DEMO"]:
            erreur = "Les comptes de démonstration sont désactivés."
        elif utilisateur.status == "pending":
            if not utilisateur.email_verified:
                # Bon mot de passe, adresse jamais confirmee : on reprend l'inscription la ou elle s'est arretee.
                utilisateur.failed_logins = 0
                db.session.commit()
                _poser_attente(codes.VERIFICATION, uid=utilisateur.id)
                if not codes.code_en_attente(utilisateur, codes.VERIFICATION):
                    _envoyer(utilisateur, codes.VERIFICATION)
                flash("Confirmez votre adresse email pour envoyer votre demande.", "info")
                return redirect(url_for("auth.verifier_email"))
            return _suivre_demande(utilisateur)
        elif utilisateur.demande_refusee:
            return _suivre_demande(utilisateur)
        elif utilisateur.status != "active":
            erreur = f"Ce compte est {'suspendu' if utilisateur.suspendu else 'désactivé'}. Contactez l'administrateur."
    if erreur:
        journaliser("connexion", "Connexion refusée", succes=False, acteur=utilisateur)
        db.session.commit()
        return render_template("auth/login.html", email=adresse, erreur=erreur), 401

    suite, souvenir = adresse_sure(request.args.get("next")), request.form.get("remember") == "1"
    if code_exige(utilisateur):
        utilisateur.failed_logins, utilisateur.locked_until = 0, None
        db.session.commit()
        _poser_attente(codes.CONNEXION, uid=utilisateur.id, suite=suite, souvenir=souvenir)
        if not codes.secondes_avant_renvoi(utilisateur, codes.CONNEXION):
            _envoyer(utilisateur, codes.CONNEXION)
        return redirect(url_for("auth.verifier_connexion"))
    return _ouvrir_session(utilisateur, f"Bienvenue {utilisateur.prenom or utilisateur.nom} !", souvenir, suite)


@bp.route("/login/code", methods=["GET", "POST"])
@limiter.limit("40 per 10 minutes", methods=["POST"])
def verifier_connexion():
    donnees, utilisateur = _attente(codes.CONNEXION), _compte_en_attente(codes.CONNEXION)
    if utilisateur is None or utilisateur.status != "active":
        flash("Votre demande de connexion a expiré. Recommencez.", "info")
        return redirect(url_for("auth.login"))
    erreur = None
    if request.method == "POST":
        try:
            codes.valider(utilisateur, codes.CONNEXION, request.form.get("code"))
            return _ouvrir_session(utilisateur, "Connexion confirmée.", donnees["souvenir"], donnees["suite"])
        except CodeRefuse as cause:
            erreur = str(cause)
    return _page_code(utilisateur, codes.CONNEXION, erreur, titre="Vérification en deux étapes",
                      intro="Saisissez le code que nous venons d'envoyer pour terminer la connexion.",
                      retour=url_for("auth.login"), libelle_retour="Revenir à la connexion")


_leurre = None


def _empreinte_leurre():
    global _leurre
    if _leurre is None:
        from werkzeug.security import generate_password_hash
        _leurre = generate_password_hash("compte inexistant")
    return _leurre


@bp.post("/logout")
@login_required
def logout():
    journaliser("deconnexion", "Déconnexion")
    db.session.commit()
    logout_user()
    epargne = session.pop("_remember", None)      # demande d'effacement du cookie de souvenir
    session.clear()
    if epargne:
        session["_remember"] = epargne
    flash("Vous êtes déconnecté.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def register():
    if current_user.is_authenticated:
        return redirect(accueil(current_user))
    if not reglage("inscription_ouverte"):
        flash("Les inscriptions sont fermées. Contactez l'administrateur.", "info")
        return redirect(url_for("auth.login"))
    departements = Department.query.filter_by(archive=False).order_by(Department.nom).all()
    if request.method == "GET":
        return render_template("auth/register.html", valeurs={}, erreur=None, departements=departements)

    photo, erreur = None, None
    try:
        # Seuls ces champs sont lus : un role envoye par le navigateur est ignore.
        donnees = {k: request.form.get(k) for k in ("prenom", "nom", "email", "genre", "telephone", "department_id")}
        v.telephone(donnees["telephone"], requis=True)
        if departements and not donnees["department_id"]:
            raise v.Invalide("Choisissez votre département.")
        mot_de_passe = v.mot_de_passe_valide(request.form.get("password"), request.form.get("confirm_password") or "")
        utilisateur = creer_utilisateur(donnees, role="employee", statut="pending", mot_de_passe=mot_de_passe,
                                        verifie=False)
        fichier = request.files.get("avatar")
        if fichier and fichier.filename:
            photo = utilisateur.avatar = enregistrer_avatar(fichier)
        journaliser("inscription", "Demande de compte employé", acteur=utilisateur)
        db.session.commit()
    except v.Invalide as cause:
        db.session.rollback()
        supprimer("avatars", photo)
        erreur = str(cause)
        return render_template("auth/register.html", valeurs=request.form, erreur=erreur, departements=departements), 400
    _poser_attente(codes.VERIFICATION, uid=utilisateur.id)
    if _envoyer(utilisateur, codes.VERIFICATION) and not utilisateur.is_demo:
        flash(f"Bienvenue {utilisateur.prenom}. Un code de confirmation a été envoyé à votre adresse.", "success")
    return redirect(url_for("auth.verifier_email"))


@bp.route("/verify-email", methods=["GET", "POST"])
@limiter.limit("40 per 10 minutes", methods=["POST"])
def verifier_email():
    """Confirme l'adresse a l'aide du code. Le compte attend ensuite la decision de l'administrateur."""
    connecte = current_user.is_authenticated
    utilisateur = current_user._get_current_object() if connecte else _compte_en_attente(codes.VERIFICATION)
    if utilisateur is None:
        flash("Connectez-vous pour confirmer votre adresse email.", "info")
        return redirect(url_for("auth.login"))
    if utilisateur.email_verified:
        flash("Votre adresse est déjà confirmée.", "info")
        return redirect(url_for("commun.profil", onglet="securite") if connecte else url_for("auth.activation"))
    erreur = None
    if request.method == "POST":
        try:
            codes.valider(utilisateur, codes.VERIFICATION, request.form.get("code"))
            confirmer_adresse(utilisateur)
            journaliser("inscription", "Adresse email confirmée", acteur=utilisateur)
            db.session.commit()
            session.pop("attente_" + codes.VERIFICATION, None)
            if connecte:
                flash("Adresse confirmée. Merci.", "success")
                return redirect(url_for("commun.profil", onglet="securite"))
            flash("Adresse confirmée. Votre demande est transmise à l'administrateur.", "success")
            return _suivre_demande(utilisateur)
        except CodeRefuse as cause:
            erreur = str(cause)
    return _page_code(utilisateur, codes.VERIFICATION, erreur, titre="Confirmez votre adresse",
                      intro="Saisissez le code que nous venons d'envoyer pour confirmer votre adresse.",
                      retour=accueil(utilisateur) if connecte else url_for("auth.login"), libelle_retour="Plus tard")


@bp.get("/activation")
def activation():
    """Suivi de la demande de compte : en attente, acceptee ou refusee."""
    if current_user.is_authenticated:
        return redirect(accueil(current_user))
    utilisateur = _demandeur()
    if utilisateur is None:
        return redirect(url_for("auth.login"))
    return render_template("auth/activation.html", u=utilisateur, etat=_etat_demande(utilisateur),
                           decision=utilisateur.decisions[0] if utilisateur.decisions else None)


def _etat_demande(utilisateur):
    return {"pending": "attente", "active": "acceptee"}.get(utilisateur.status, "refusee")


@bp.get("/activation/statut")
@limiter.limit("60 per minute")
def activation_statut():
    utilisateur = _demandeur()
    if utilisateur is None:
        return jsonify(success=False, message="Votre demande n'est plus suivie ici. Connectez-vous."), 401
    return jsonify(etat=_etat_demande(utilisateur), heure=f"{maintenant():%H:%M:%S}")


@bp.get("/activation/photo")
def activation_photo():
    utilisateur = _demandeur()
    return servir("avatars", utilisateur.avatar if utilisateur else None, piece_jointe=False)


@bp.post("/activation/quitter")
def activation_quitter():
    session.pop("demande", None)
    flash("Vous êtes déconnecté.", "info")
    return redirect(url_for("auth.login"))


@bp.post("/resend-code")
@limiter.limit("20 per 10 minutes")
def renvoyer_code():
    motif = request.form.get("motif", "")
    if motif not in codes.MOTIFS:
        abort(404)
    if motif == codes.REINITIALISATION:
        donnees = _attente(motif)
        if donnees is None:
            flash("Votre demande a expiré. Recommencez.", "info")
            return redirect(url_for("auth.mot_de_passe_oublie"))
        if donnees["age"] >= current_app.config["OTP_DELAI_RENVOI"]:
            _demander_recuperation(donnees["email"])
        return redirect(url_for("auth.recuperation_code"))
    utilisateur = _compte_en_attente(motif)
    if utilisateur is None and motif == codes.VERIFICATION and current_user.is_authenticated:
        utilisateur = current_user._get_current_object()
    if utilisateur is None:
        flash("Votre demande a expiré. Recommencez.", "info")
        return redirect(url_for("auth.login"))
    if motif == codes.VERIFICATION and utilisateur.email_verified:
        return redirect(url_for("auth.verifier_email"))
    if _envoyer(utilisateur, motif):
        flash("Un nouveau code vient d'être envoyé." if not utilisateur.is_demo else "Un nouveau code est prêt.", "success")
    return redirect(url_for("auth.verifier_email" if motif == codes.VERIFICATION else "auth.verifier_connexion"))


# ------------------------------------------------------- Mot de passe oublie
def _demander_recuperation(adresse):
    """Meme message et meme delai, que le compte existe ou non. Une panne du serveur d'email est annoncee avant toute recherche."""
    try:
        verifier_service()
    except EnvoiError as cause:
        flash(f"Aucun code envoyé. {cause}", "danger")
        return False
    debut = time.monotonic()
    utilisateur = _compte_recuperable(adresse)
    if utilisateur is not None:
        try:
            codes.demander(utilisateur, codes.REINITIALISATION, en_arriere_plan=True)
        except (CodeRefuse, EnvoiError):
            pass        # l'annoncer revelerait que le compte existe ; la cause est dans le journal
    if not current_app.testing:
        time.sleep(max(0, .6 - (time.monotonic() - debut)))
    _poser_attente(codes.REINITIALISATION, email=adresse)
    flash(RECUPERATION, "info")
    return True


@bp.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("8 per 15 minutes", methods=["POST"])
def mot_de_passe_oublie():
    if current_user.is_authenticated:
        return redirect(url_for("commun.profil", onglet="securite"))
    adresse = (request.form.get("email") or "").strip().lower()[:150]
    if request.method == "POST":
        try:
            adresse = v.email(adresse)
        except v.Invalide as cause:
            return render_template("auth/forgot.html", adresse=adresse, erreur=str(cause)), 400
        session.pop("recuperation_validee", None)
        if _demander_recuperation(adresse):
            return redirect(url_for("auth.recuperation_code"))
    return render_template("auth/forgot.html", adresse=adresse, erreur=None)


@bp.route("/forgot-password/code", methods=["GET", "POST"])
@limiter.limit("40 per 10 minutes", methods=["POST"])
def recuperation_code():
    donnees = _attente(codes.REINITIALISATION)
    if donnees is None:
        flash("Votre demande a expiré. Recommencez.", "info")
        return redirect(url_for("auth.mot_de_passe_oublie"))
    erreur = None
    if request.method == "POST":
        utilisateur = _compte_en_attente(codes.REINITIALISATION)
        try:
            if utilisateur is None:
                User(password_hash=_empreinte_leurre()).verifier_mot_de_passe(request.form.get("code") or "")
                raise CodeRefuse
            codes.valider(utilisateur, codes.REINITIALISATION, request.form.get("code"))
            session["recuperation_validee"] = {"uid": utilisateur.id, "version": utilisateur.session_version,
                                               "depuis": maintenant().isoformat()}
            return redirect(url_for("auth.recuperation_mot_de_passe"))
        except CodeRefuse:
            erreur = "Code incorrect ou expiré. Vérifiez-le ou demandez un nouvel envoi."
    return _page_code(None, codes.REINITIALISATION, erreur, titre="Code de récupération",
                      intro="Saisissez le code envoyé à l'adresse enregistrée sur ce compte.",
                      adresse="l'adresse indiquée, si un compte existe",
                      attente_renvoi=max(0, current_app.config["OTP_DELAI_RENVOI"] - donnees["age"]),
                      retour=url_for("auth.mot_de_passe_oublie"), libelle_retour="Recommencer")


@bp.route("/forgot-password/new", methods=["GET", "POST"])
@limiter.limit("30 per hour", methods=["POST"])
def recuperation_mot_de_passe():
    valide = session.get("recuperation_validee") or {}
    utilisateur = db.session.get(User, valide.get("uid", 0))
    # La version change avec le mot de passe : cette autorisation ne sert qu'une fois, meme si le cookie est rejoue.
    if utilisateur is None or utilisateur.session_version != valide["version"] \
            or maintenant() - datetime.fromisoformat(valide["depuis"]) > ATTENTE_MAX:
        session.pop("recuperation_validee", None)
        flash("Votre demande a expiré. Recommencez.", "info")
        return redirect(url_for("auth.mot_de_passe_oublie"))
    return _choisir_mot_de_passe(utilisateur)


def _choisir_mot_de_passe(utilisateur, ligne=None):
    """Nouveau mot de passe apres un code valide, ou depuis le lien envoye par l'administrateur."""
    erreur = None
    if request.method == "POST":
        try:
            nouveau = v.mot_de_passe_valide(request.form.get("password"), request.form.get("confirm_password") or "")
            if ligne is not None and not consommer_jeton(ligne):
                raise v.Invalide("Ce lien a déjà été utilisé.")
            utilisateur.definir_mot_de_passe(nouveau)
            utilisateur.failed_logins, utilisateur.locked_until = 0, None
            confirmer_adresse(utilisateur)
            codes.annuler_codes(utilisateur)
            journaliser("mot_de_passe", "Mot de passe réinitialisé", acteur=utilisateur)
            codes.alerter(utilisateur, "Votre mot de passe vient d'être réinitialisé.")
            db.session.commit()
            for cle in ("recuperation_validee", "attente_" + codes.REINITIALISATION):
                session.pop(cle, None)
            flash("Mot de passe modifié. Vous pouvez maintenant vous connecter.", "success")
            return redirect(url_for("auth.login"))
        except v.Invalide as cause:
            db.session.rollback()
            erreur = str(cause)
    return render_template("auth/reset.html", erreur=erreur, par_code=ligne is None), 400 if erreur else 200


@bp.route("/reset-password/<jeton>", methods=["GET", "POST"])
@limiter.limit("30 per hour")
def reinitialiser(jeton):
    """Lien d'invitation ou de reinitialisation envoye par l'administrateur."""
    ligne = trouver_jeton(jeton, "reset")
    if ligne is None or ligne.user.status != "active":
        return render_template("auth/lien_invalide.html"), 410
    return _choisir_mot_de_passe(ligne.user, ligne)
