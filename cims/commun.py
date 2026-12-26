"""Pages partagees par les deux roles : accueil, profil, notifications, fichiers prives."""
import hashlib

from flask import Blueprint, abort, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user

from .extensions import attend_json, db, limiter
from .models import Absence, ActivityLog, Authorization, LeaveRequest, Notification, SignedDocument, User
from .models.compte import PERMISSIONS, PREFERENCES
from .auth.vues import code_exige
from .services import codes
from .services.comptes import appliquer_identite
from .services.courriels import SMTP_ABSENT, smtp_actif
from .services.demandes import solde
from .services.documents import integrite
from .services.horaires import Calendrier
from .services.journal import journaliser
from .services.signatures import sceau_intact, signature_de
from .services.statistiques import resume
from .utils import validation as v
from .utils.fichiers import enregistrer_avatar, enregistrer_banniere, servir, supprimer
from .utils.requetes import action
from .utils.temps import bornes, aujourdhui

bp = Blueprint("commun", __name__)
ONGLETS = ("profil", "informations", "securite", "notifications", "activite")


@bp.get("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("admin.dashboard" if current_user.est_admin else "employee.dashboard"))
    return redirect(url_for("auth.login"))


@bp.get("/profil")
@login_required
def profil():
    onglet = request.args.get("onglet", "profil")
    debut, fin = bornes("annee")
    return render_template(
        "profil.html", onglet=onglet if onglet in ONGLETS else "profil",
        code_exige=code_exige(current_user), PERMISSIONS=PERMISSIONS, signature=signature_de(current_user) if current_user.est_admin else None,
        horaire=Calendrier().horaire(current_user, aujourdhui()),
        stats=None if current_user.est_admin else resume(debut, fin, user_id=current_user.id),
        solde=None if current_user.est_admin else solde(current_user),
        traitements=None if not current_user.est_admin else {
            "Demandes de congé traitées": LeaveRequest.query.filter_by(decide_par_id=current_user.id).count(),
            "Autorisations traitées": Authorization.query.filter_by(decide_par_id=current_user.id).count(),
            "Absences traitées": Absence.query.filter_by(decide_par_id=current_user.id).count(),
            "Actions enregistrées": ActivityLog.query.filter_by(user_id=current_user.id).count()},
        activites=ActivityLog.query.filter_by(user_id=current_user.id).order_by(ActivityLog.id.desc())
        .paginate(page=max(1, request.args.get("page", 1, int)), per_page=12, error_out=False))


@bp.post("/profil/modifier")
@login_required
@action("commun.profil")
def profil_modifier():
    appliquer_identite(current_user, request.form)
    journaliser("compte_modification", "Informations personnelles mises à jour")
    return "Votre profil est à jour.", url_for("commun.profil", onglet="informations")


@bp.post("/profil/avatar")
@login_required
@action("commun.profil")
def avatar_modifier():
    fichier = request.files.get("avatar")
    if fichier is None or not fichier.filename:
        raise v.Invalide("Choisissez une photo.")
    ancien, current_user.avatar = current_user.avatar, enregistrer_avatar(fichier)
    journaliser("compte_modification", "Photo de profil modifiée")
    db.session.commit()
    supprimer("avatars", ancien)
    return "Votre photo est à jour."


@bp.post("/profil/avatar/supprimer")
@login_required
@action("commun.profil")
def avatar_supprimer():
    if not current_user.avatar:
        raise v.Invalide("Vous n'avez pas de photo de profil.")
    ancien, current_user.avatar = current_user.avatar, None
    journaliser("compte_modification", "Photo de profil supprimée")
    db.session.commit()
    supprimer("avatars", ancien)
    return "Votre photo est supprimée."


@bp.post("/profil/banniere")
@login_required
@action("commun.profil")
def banniere_modifier():
    fichier = request.files.get("banniere")
    if fichier is None or not fichier.filename:
        raise v.Invalide("Choisissez une image.")
    ancien, current_user.banniere = current_user.banniere, enregistrer_banniere(fichier)
    journaliser("compte_modification", "Bannière du profil modifiée")
    db.session.commit()
    supprimer("bannieres", ancien)
    return "Votre bannière est à jour."


@bp.post("/profil/banniere/supprimer")
@login_required
@action("commun.profil")
def banniere_supprimer():
    if not current_user.banniere:
        raise v.Invalide("Vous n'avez pas de bannière.")
    ancien, current_user.banniere = current_user.banniere, None
    journaliser("compte_modification", "Bannière du profil supprimée")
    db.session.commit()
    supprimer("bannieres", ancien)
    return "Votre bannière est supprimée."


@bp.get("/profil/banniere/image")
@login_required
def banniere():
    return servir("bannieres", current_user.banniere, piece_jointe=False)


@bp.post("/profil/deux-etapes")
@login_required
@limiter.limit("10 per hour")
@action("commun.profil")
def deux_etapes():
    """Active ou coupe le code a la connexion ; le mot de passe est redemande."""
    activer = request.form.get("double_facteur") == "1"
    if not current_user.verifier_mot_de_passe(request.form.get("motdepasse") or ""):
        raise v.Invalide("Le mot de passe est incorrect.")
    if activer and current_user.is_demo:
        raise v.Invalide("Indisponible pour un compte de démonstration : aucun email ne lui est envoyé.")
    if activer and not smtp_actif():
        raise v.Invalide(SMTP_ABSENT)
    if activer == current_user.double_facteur:
        raise v.Invalide("Ce réglage est déjà en place.")
    current_user.double_facteur = activer
    etat = "activée" if activer else "désactivée"
    journaliser("compte_modification", f"Vérification en deux étapes {etat}")
    codes.alerter(current_user, f"La vérification en deux étapes vient d'être {etat} sur votre compte.")
    return f"Vérification en deux étapes {etat}.", url_for("commun.profil", onglet="securite")


@bp.post("/profil/mot-de-passe")
@login_required
@limiter.limit("10 per hour")
@action("commun.profil")
def mot_de_passe():
    if not current_user.verifier_mot_de_passe(request.form.get("actuel") or ""):
        raise v.Invalide("Le mot de passe actuel est incorrect.")
    nouveau = v.mot_de_passe_valide(request.form.get("password"), request.form.get("confirm_password") or "")
    if current_user.verifier_mot_de_passe(nouveau):
        raise v.Invalide("Choisissez un mot de passe différent de l'actuel.")
    utilisateur = current_user._get_current_object()
    utilisateur.definir_mot_de_passe(nouveau)
    codes.annuler_codes(utilisateur)
    journaliser("mot_de_passe", "Mot de passe modifié")
    codes.alerter(utilisateur, "Votre mot de passe vient d'être modifié.")
    db.session.commit()
    login_user(utilisateur)     # cette session reste ouverte, les autres sont fermees
    return "Mot de passe modifié. Vos autres sessions sont fermées.", url_for("commun.profil", onglet="securite")


@bp.post("/profil/preferences")
@login_required
@action("commun.profil")
def preferences():
    acceptes = set(request.form.getlist("emails"))
    current_user.emails_coupes = ",".join(c for c in PREFERENCES if c not in acceptes)
    return "Préférences enregistrées.", url_for("commun.profil", onglet="notifications")


@bp.post("/profil/theme")
@login_required
@action("commun.profil")
def theme():
    current_user.theme = v.choix(request.form.get("theme") or (request.get_json(silent=True) or {}).get("theme"),
                                 ("light", "dark", "auto"), "Thème")
    return "Thème enregistré."


@bp.get("/avatar/<int:utilisateur_id>")
@login_required
def avatar(utilisateur_id):
    # Un employe ne voit que sa photo ; l'administrateur voit toutes les photos.
    if not current_user.est_admin and utilisateur_id != current_user.id:
        abort(404)
    utilisateur = db.get_or_404(User, utilisateur_id)
    return servir("avatars", utilisateur.avatar, piece_jointe=False)


@bp.get("/mes-documents/<int:numero>")
@login_required
def document(numero):
    """Rapport de l'employe connecte ; un administrateur passe par sa propre page."""
    d = SignedDocument.query.filter_by(id=numero, user_id=current_user.id).first_or_404()
    if not integrite(d):
        abort(404)
    return servir("documents", d.fichier, d.reference)


@bp.route("/verifier/<jeton>", methods=["GET", "POST"])
@limiter.limit("30 per minute")
def verifier(jeton):
    """Page publique du QR code : ni nom d'employe, ni contenu. Le fichier recu est compare puis oublie."""
    d = SignedDocument.query.filter_by(jeton=jeton).first()
    resultat = None
    if request.method == "POST" and d is not None:
        fichier = request.files.get("fichier")
        contenu = fichier.stream.read(16 * 1024 * 1024) if fichier else b""
        if contenu:
            resultat = {"identique": hashlib.sha256(contenu).hexdigest() == d.empreinte, "sceau": sceau_intact(contenu)}
    return render_template("verifier.html", d=d, resultat=resultat), 200 if d else 404


PIECES = {"absences": Absence, "autorisations": Authorization, "conges": LeaveRequest}


@bp.get("/pieces/<genre>/<int:numero>")
@login_required
def piece(genre, numero):
    if genre not in PIECES:
        abort(404)
    ligne = db.get_or_404(PIECES[genre], numero)
    if not current_user.est_admin and ligne.user_id != current_user.id:
        abort(404)
    return servir(genre, ligne.fichier, ligne.fichier_nom)


@bp.get("/notifications")
@login_required
def notifications():
    requete = Notification.query.filter_by(user_id=current_user.id)
    if request.args.get("filtre") == "non_lues":
        requete = requete.filter_by(lu=False)
    if request.args.get("categorie") in PREFERENCES:
        requete = requete.filter_by(categorie=request.args["categorie"])
    page = requete.order_by(Notification.id.desc()).paginate(page=max(1, request.args.get("page", 1, int)),
                                                            per_page=15, error_out=False)
    return render_template("notifications.html", page=page)


@bp.post("/notifications/<int:numero>/lire")
@login_required
def notification_lire(numero):
    ligne = Notification.query.filter_by(id=numero, user_id=current_user.id).first_or_404()
    ligne.lu = True
    db.session.commit()
    if attend_json():
        return jsonify(success=True)
    return redirect(ligne.lien if ligne.lien.startswith("/") else url_for("commun.notifications"))


@bp.post("/notifications/tout-lire")
@login_required
@action("commun.notifications")
def notifications_lire():
    Notification.query.filter_by(user_id=current_user.id, lu=False).update({"lu": True})
    return "Toutes les notifications sont lues."
