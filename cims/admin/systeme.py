"""Rapports, journal d'audit, emails, parametres et sauvegardes."""
from flask import abort, current_app, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, logout_user

from . import bp
from .employes import departements_actifs
from ..extensions import db, limiter
from ..models import ActivityLog, EmailLog, EmployeeProfile, User, WorkSchedule
from ..models.controle import TYPES_PAUSE
from ..services import sauvegardes
from ..services.courriels import MODE_TEST, SMTP_ABSENT, MODELES_SECRETS, STATUTS_EMAIL, envoyer, renvoyer, smtp_actif
from ..services.exports import telecharger
from ..services.journal import ACTIONS, REGLAGES, journaliser, lisible
from ..services.horaires import Calendrier
from ..services.rapports import STATUTS, TYPES, construire
from ..services.reglages import definir, reglage
from ..utils import validation as v
from ..utils.acces import admin_requis
from ..utils.requetes import action, lister
from ..utils.temps import aujourdhui, bornes, lire_date


def _rapport_demande():
    genre = request.args.get("type", "mensuel")
    if genre not in TYPES:
        abort(404)
    debut, fin = bornes(TYPES[genre][1])
    debut = lire_date(request.args.get("debut"), debut)
    fin = lire_date(request.args.get("fin"), fin)
    if fin < debut:
        debut, fin = fin, debut
    if (fin - debut).days > 366:
        raise v.Invalide("Un rapport couvre un an au maximum.")
    employe = request.args.get("employe", type=int)
    if genre == "individuel" and not employe:
        raise v.Invalide("Choisissez un employé pour le rapport individuel.")
    return construire(genre, debut, fin, request.args.get("departement", type=int), employe, request.args.get("statut"))


@bp.get("/reports")
@admin_requis
def reports():
    rapport, erreur = None, None
    try:
        rapport = _rapport_demande()
    except v.Invalide as cause:
        erreur = str(cause)
    return render_template("admin/reports.html", rapport=rapport, erreur=erreur, types=TYPES, statuts=STATUTS, genre=request.args.get("type", "mensuel"),
                           departements=departements_actifs(),
                           equipe=User.query.filter(User.role == "employee", User.status != "pending").order_by(User.nom).all(),
                           periodes={k: bornes(p) for k, (_, p) in TYPES.items()})


@bp.get("/reports/export.<format_>")
@admin_requis
def reports_export(format_):
    if format_ not in ("csv", "xlsx", "pdf"):
        abort(404)
    try:
        rapport = _rapport_demande()
    except v.Invalide as cause:
        flash(str(cause), "danger")
        return redirect(url_for("admin.reports"))
    journaliser("export", f"{rapport['titre']}, {rapport['periode']} ({format_})")
    db.session.commit()
    return telecharger(rapport, format_, "rapport_" + rapport["genre"])


def _filtrer_audit():
    requete = ActivityLog.query
    if request.args.get("utilisateur", type=int):
        requete = requete.filter(ActivityLog.user_id == request.args.get("utilisateur", type=int))
    elif request.args.get("utilisateur") == "systeme":
        requete = requete.filter(ActivityLog.user_id.is_(None))
    if request.args.get("departement", type=int):
        requete = requete.join(EmployeeProfile, EmployeeProfile.user_id == ActivityLog.user_id) \
            .filter(EmployeeProfile.department_id == request.args.get("departement", type=int))
    if request.args.get("action") in ACTIONS:
        requete = requete.filter_by(action=request.args["action"])
    if request.args.get("resultat") in ("succes", "echec"):
        requete = requete.filter_by(resultat=request.args["resultat"])
    q = request.args.get("search", "").strip()[:60]
    if q:
        # Chaque mot doit apparaitre quelque part : utilisateur, detail, action ou adresse IP.
        for mot in q.split():
            actions = [k for k, nom in ACTIONS.items() if mot.lower() in nom.lower()]
            requete = requete.filter(ActivityLog.acteur.ilike(f"%{mot}%") | ActivityLog.detail.ilike(f"%{mot}%")
                                     | ActivityLog.ip.ilike(f"%{mot}%") | ActivityLog.action.in_(actions))
    debut, fin = lire_date(request.args.get("debut")), lire_date(request.args.get("fin"))
    if debut:
        requete = requete.filter(db.func.date(ActivityLog.created_at) >= debut.isoformat())
    if fin:
        requete = requete.filter(db.func.date(ActivityLog.created_at) <= fin.isoformat())
    return requete


@bp.get("/audit")
@admin_requis
def audit():
    return render_template("admin/audit.html", page=lister(_filtrer_audit(), {"date": ActivityLog.id}, "date", "desc", 20), departements=departements_actifs(),
                           utilisateurs=User.query.order_by(User.nom, User.prenom).all())


@bp.get("/audit/export.<format_>")
@admin_requis
def audit_export(format_):
    if format_ not in ("csv", "xlsx", "pdf"):
        abort(404)
    requete = _filtrer_audit()
    maximum, total = 3000 if format_ == "pdf" else 20000, requete.count()
    lignes = [[f"{a.created_at:%d/%m/%Y %H:%M:%S}", a.acteur, ACTIONS[a.action], lisible(a.detail), "Succès" if a.resultat == "succes" else "Échec", a.ip or "–"]
              for a in requete.order_by(ActivityLog.id.desc()).limit(maximum)]
    debut, fin = lire_date(request.args.get("debut")), lire_date(request.args.get("fin"))
    periode = " ".join(filter(None, [f"Du {debut:%d/%m/%Y}" if debut else "", f"au {fin:%d/%m/%Y}" if fin else ""])) or "Toutes les dates"
    if total > maximum:
        periode += f" (les {maximum} actions les plus récentes sur {total})"
    journaliser("export", f"Journal d'audit ({format_}, {len(lignes)} lignes)")
    db.session.commit()
    return telecharger({"titre": "Journal d'audit", "periode": periode, "cible": "", "colonnes": ["Date et heure", "Utilisateur", "Action", "Détail", "Résultat", "Adresse IP"],
                        "lignes": lignes, "stats": [("Actions", total)]}, format_, "journal_audit")


@bp.get("/emails")
@admin_requis
def emails():
    requete = EmailLog.query
    if request.args.get("statut") in STATUTS_EMAIL:
        requete = requete.filter_by(statut=request.args["statut"])
    q = request.args.get("search", "").strip()[:60]
    if q:
        requete = requete.filter(EmailLog.destinataire.ilike(f"%{q}%") | EmailLog.sujet.ilike(f"%{q}%"))
    compte = dict(db.session.query(EmailLog.statut, db.func.count(EmailLog.id)).group_by(EmailLog.statut).all())
    return render_template("admin/emails.html", page=lister(requete, {"date": EmailLog.id}, "date", "desc", 15), compte=compte,
                           secrets=MODELES_SECRETS)


@bp.get("/emails/<int:numero>/apercu")
@admin_requis
def email_apercu(numero):
    ligne = db.get_or_404(EmailLog, numero)
    # Un vrai lien d'acces n'est jamais montre, hors du mode local sans envoi.
    if not ligne.corps or (ligne.modele in MODELES_SECRETS and current_app.config["ENVIRONNEMENT"] == "production"):
        abort(404)
    corps = ligne.corps.replace("cid:logo-cims", url_for("static", filename="images/logo-cims-email.png"))
    return corps, 200, {"Content-Type": "text/html; charset=utf-8"}


@bp.post("/emails/<int:numero>/renvoyer")
@admin_requis
@action("admin.emails")
def email_renvoyer(numero):
    ligne = db.get_or_404(EmailLog, numero)
    if not smtp_actif():
        raise v.Invalide(SMTP_ABSENT)
    if ligne.statut != "echec" or not ligne.corps:
        raise v.Invalide("Cet email ne peut pas être renvoyé.")
    renvoyer(ligne)
    return "Nouvel envoi lancé."


TEXTES = {"etablissement_nom": ("Nom de l'établissement", 150, True), "etablissement_sigle": ("Sigle", 20, True),
          "etablissement_adresse": ("Adresse", 200, False),
          "rapport_pied": ("Pied de page", 110, False)}
SECTIONS = {
    "etablissement": ("etablissement_nom", "etablissement_sigle", "etablissement_adresse", "etablissement_telephone",
                      "etablissement_email"),
    "general": ("theme_defaut", "inscription_ouverte", "email_activations"),
    "presences": ("detection_absences", "heure_limite_absence", "conges_annuels", "rappel_justification_jours",
                  "delai_justification_jours", "double_pointage", "ecart_max_minutes", "synchro_minutes", "pauses_remunerees"),
    "notifications": ("email_pointage", "email_retard", "email_absence", "rapport_periodique"),
    "rapports": ("rapport_pied",),
}
NOMBRES = {"conges_annuels": ("Congés annuels", 0, 365), "rappel_justification_jours": ("Délai de rappel", 0, 30),
           "delai_justification_jours": ("Délai de justification", 1, 60), "ecart_max_minutes": ("Écart accepté", 0, 240),
           "synchro_minutes": ("Rythme de synchronisation", 5, 1440)}
CASES = {"double_pointage", "inscription_ouverte", "detection_absences", "email_pointage", "email_retard", "email_absence"}


def _valeur(cle):
    recu = request.form.get(cle)
    if cle in CASES:
        return recu == "1"
    if cle in TEXTES:
        nom, maximum, requis = TEXTES[cle]
        return v.texte(recu, nom, maximum, requis)
    if cle == "etablissement_telephone":
        return v.telephone(recu)
    if cle in ("etablissement_email", "email_activations"):
        return v.email(recu) if recu else ""
    if cle == "theme_defaut":
        return v.choix(recu, ("auto", "light", "dark"), "Thème")
    if cle == "heure_limite_absence":
        return f"{v.heure_requise(recu, 'Heure limite'):%H:%M}"
    if cle in NOMBRES:
        return v.nombre(recu, *NOMBRES[cle])
    if cle == "pauses_remunerees":
        return ",".join(g for g in TYPES_PAUSE if g in request.form.getlist("pauses_remunerees"))
    return v.choix(recu, ("aucun", "semaine", "mois"), "Rapport périodique")


@bp.get("/settings")
@admin_requis
def settings():
    onglet = request.args.get("onglet", "etablissement")
    c = current_app.config
    return render_template(
        "admin/settings.html", onglet=onglet if onglet in {*SECTIONS, "horaires", "email", "sauvegardes"} else "etablissement",
        TYPES_PAUSE=TYPES_PAUSE, normal=WorkSchedule.query.filter_by(par_defaut=True).first(),
        ramadan=WorkSchedule.query.filter_by(ramadan=True, archive=False).first(), mode_actuel="ramadan" if Calendrier().en_ramadan(aujourdhui()) else "normal",
        smtp={"serveur": c["MAIL_SERVER"], "port": c["MAIL_PORT"], "tls": c["MAIL_USE_TLS"],
              "expediteur": c["MAIL_DEFAULT_SENDER"], "identifiant": bool(c["MAIL_USERNAME"]), "secret": bool(c["MAIL_PASSWORD"])},
        archives=[{"nom": f.name, "taille": f.stat().st_size, "date": f.name[5:20]} for f in sauvegardes.lister()])


@bp.post("/settings/<section>")
@admin_requis
@action("admin.settings")
def settings_save(section):
    if section not in SECTIONS:
        abort(404)
    changes = [cle for cle in SECTIONS[section] if definir(cle, _valeur(cle))]
    if changes:
        if "double_pointage" in changes and reglage("double_pointage"):
            definir("double_pointage_depuis", aujourdhui().isoformat())     # les jours sans controle ne deviennent pas suspects
        journaliser("parametres", ". ".join(REGLAGES[c] for c in changes),
                    **{c: reglage(c) for c in changes if not c.endswith(("email", "telephone", "activations"))})
    return "Paramètres enregistrés." if changes else "Aucun changement.", url_for("admin.settings", onglet=section)


def _horaire(prefixe, h, nom):
    """Heures d'arrivee, de depart et tolerance d'un mode ; le reste de l'horaire ne change pas."""
    f = request.form
    debut, fin = v.heure_requise(f.get(prefixe + "_debut"), f"Arrivée ({nom})"), v.heure_requise(f.get(prefixe + "_fin"), f"Départ ({nom})")
    if fin <= debut:
        raise v.Invalide(f"Horaire {nom} : le départ doit suivre l'arrivée.")
    if h.pause_debut and not debut < h.pause_debut < fin:
        raise v.Invalide(f"Horaire {nom} : la pause prévue à {h.pause_debut:%H:%M} doit rester dans l'horaire. Modifiez-la depuis Horaires et fériés.")
    h.heure_debut, h.heure_fin = debut, fin
    h.tolerance_minutes = v.nombre(f.get(prefixe + "_tolerance") or 0, f"Tolérance ({nom})", 0, 120)


@bp.post("/settings/horaires/save")
@admin_requis
@action("admin.settings")
def horaires_enregistrer():
    mode = v.choix(request.form.get("mode_horaire"), ("auto", "normal", "ramadan"), "Mode horaire")
    normal = WorkSchedule.query.filter_by(par_defaut=True).first()
    if normal is None:
        raise v.Invalide("Aucun horaire par défaut : créez-le depuis Horaires et fériés.")
    _horaire("normal", normal, "normal")
    ramadan = WorkSchedule.query.filter_by(ramadan=True, archive=False).first()
    debut, fin = request.form.get("ramadan_du"), request.form.get("ramadan_au")
    if ramadan is None and (debut or fin or mode == "ramadan"):
        ramadan = WorkSchedule(nom="Ramadan", special=True, ramadan=True, pause_minutes=0, jours=normal.jours)
        if WorkSchedule.query.filter_by(nom="Ramadan").first():
            ramadan.nom = f"Ramadan {aujourdhui().year}"
        db.session.add(ramadan)
    if ramadan is not None:
        ramadan.date_debut, ramadan.date_fin = v.date_requise(debut, "Début du Ramadan"), v.date_requise(fin, "Fin du Ramadan")
        if ramadan.date_fin < ramadan.date_debut:
            raise v.Invalide("La fin du Ramadan doit suivre son début.")
        if (ramadan.date_fin - ramadan.date_debut).days > 31:
            raise v.Invalide("La période du Ramadan est limitée à 31 jours.")
        _horaire("ramadan", ramadan, "Ramadan")
    if definir("mode_horaire", mode):
        definir("mode_horaire_depuis", aujourdhui().isoformat())
    journaliser("organisation", "Modification des horaires normal et Ramadan", mode={"auto": "automatique", "normal": "normal", "ramadan": "Ramadan"}[mode],
                normal=f"{normal.heure_debut:%H:%M} – {normal.heure_fin:%H:%M}, tolérance {normal.tolerance_minutes} min",
                ramadan=f"{ramadan.heure_debut:%H:%M} – {ramadan.heure_fin:%H:%M}, du {ramadan.date_debut:%d/%m/%Y} au {ramadan.date_fin:%d/%m/%Y}" if ramadan else "non défini")
    return "Horaires enregistrés. Les journées déjà calculées ne changent pas.", url_for("admin.settings", onglet="horaires")


@bp.post("/settings/email/test")
@admin_requis
@limiter.limit("5 per 10 minutes")
@action("admin.settings")
def email_test():
    ligne = envoyer("message", current_user.email, "Email de test", utilisateur=current_user, expediteur="l'application",
                    texte="Si vous lisez ce message, la configuration des emails fonctionne.")
    journaliser("email", "Email de test")
    if ligne.statut == "apercu":
        return f"Rien n'a été envoyé. {ligne.erreur or MODE_TEST}", url_for("admin.emails")
    return "Envoi lancé. Le résultat apparaît dans le journal des emails.", url_for("admin.emails")


@bp.post("/backups/create")
@admin_requis
@action("admin.settings")
def backup_create():
    fichier = sauvegardes.sauvegarder()
    journaliser("sauvegarde", f"Sauvegarde créée : {fichier.name}")
    return "Sauvegarde créée.", url_for("admin.settings", onglet="sauvegardes")


@bp.get("/backups/<nom>")
@admin_requis
def backup_download(nom):
    try:
        fichier = sauvegardes.chemin(nom)
    except v.Invalide:
        abort(404)
    journaliser("sauvegarde", f"Sauvegarde téléchargée : {nom}")
    db.session.commit()
    return send_file(fichier, as_attachment=True, download_name=nom, max_age=0)


@bp.post("/backups/restore")
@admin_requis
@limiter.limit("10 per hour")
def backup_restore():
    """Demande le mot de passe et le mot RESTAURER, puis garde une copie de l'etat precedent."""
    acteur = f"{current_user.nom_complet} ({current_user.email})"
    try:
        if request.form.get("confirmation", "").strip() != "RESTAURER":
            raise v.Invalide("Saisissez RESTAURER pour confirmer.")
        if not current_user.verifier_mot_de_passe(request.form.get("password") or ""):
            raise v.Invalide("Mot de passe incorrect.")
        envoi = request.files.get("archive")
        if envoi and envoi.filename:
            origine, source = "fichier importé", envoi.stream
        else:
            origine = request.form.get("nom") or ""
            source = sauvegardes.chemin(origine)
        copie = sauvegardes.restaurer(source)
    except v.Invalide as erreur:
        db.session.rollback()
        journaliser("restauration", str(erreur), succes=False)
        db.session.commit()
        flash(str(erreur), "danger")
        return redirect(url_for("admin.settings", onglet="sauvegardes"))
    db.session.add(ActivityLog(acteur=acteur, action="restauration", ip=request.remote_addr or "",
                               detail=f"Base restaurée depuis : {origine}. Copie précédente : {copie.name}"))
    db.session.commit()
    logout_user()
    flash("Base restaurée. Une copie de l'état précédent a été conservée. Reconnectez-vous.", "success")
    return redirect(url_for("auth.login"))
