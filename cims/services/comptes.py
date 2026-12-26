import re
import secrets

from ..extensions import db
from ..models import Department, EmployeeProfile, User, WorkSchedule
from ..utils import validation as v
from .activation import signaler
from .jetons import creer_jeton
from .courriels import adresse_application, envoyer
from .reglages import reglage

GENRES = ("Homme", "Femme")


def prochain_matricule():
    plus_grand = 0
    for (matricule,) in db.session.query(EmployeeProfile.matricule):
        trouve = re.fullmatch(r"CIMS-(\d+)", matricule)
        if trouve:
            plus_grand = max(plus_grand, int(trouve.group(1)))
    return f"CIMS-{plus_grand + 1:04d}"


def _reference(modele, valeur, champ):
    if valeur in (None, ""):
        return None
    ligne = db.session.get(modele, int(valeur)) if str(valeur).isdigit() else None
    if ligne is None or ligne.archive:
        raise v.Invalide(f"Le champ « {champ} » contient une valeur inconnue.")
    return ligne.id


def appliquer_identite(utilisateur, donnees):
    """Champs que chacun peut modifier sur son propre profil."""
    utilisateur.prenom = v.texte(donnees.get("prenom"), "Prénom", 80)
    utilisateur.nom = v.texte(donnees.get("nom"), "Nom", 80)
    utilisateur.genre = v.choix(donnees.get("genre"), GENRES, "Genre")
    utilisateur.telephone = v.telephone(donnees.get("telephone"))
    if "biographie" in donnees:
        utilisateur.biographie = v.texte(donnees.get("biographie"), "Présentation", 500, requis=False)


def appliquer_dossier(utilisateur, donnees):
    """Champs professionnels, reserves a l'administrateur."""
    adresse = v.email(donnees.get("email"))
    with db.session.no_autoflush:
        if User.query.filter(User.email == adresse, User.id != (utilisateur.id or 0)).first():
            raise v.Invalide("Cette adresse email est déjà utilisée.")
        profil = utilisateur.profile
        matricule = v.texte(donnees.get("matricule"), "Matricule", 20, requis=False) or profil.matricule \
            or prochain_matricule()
        if not re.fullmatch(r"[A-Za-z0-9/_-]+", matricule):
            raise v.Invalide("Le matricule ne peut contenir que des lettres, chiffres, tirets et barres.")
        if EmployeeProfile.query.filter(EmployeeProfile.matricule == matricule,
                                        EmployeeProfile.id != (profil.id or 0)).first():
            raise v.Invalide("Ce matricule est déjà attribué.")
        utilisateur.email = adresse
        profil.matricule = matricule
        profil.poste = v.texte(donnees.get("poste"), "Poste", 100, requis=False)
        profil.department_id = _reference(Department, donnees.get("department_id"), "Département")
        profil.schedule_id = _reference(WorkSchedule, donnees.get("schedule_id"), "Horaire")
        profil.date_embauche = v.date_requise(donnees["date_embauche"], "Date d'embauche") \
            if donnees.get("date_embauche") else None
        if donnees.get("solde_annuel") not in (None, ""):
            profil.solde_annuel = v.nombre(donnees["solde_annuel"], "Solde annuel de congés", 0, 365, entier=False)


def creer_utilisateur(donnees, role="employee", statut="active", mot_de_passe=None, verifie=True, demo=False,
                      avertir=False):
    utilisateur = User(role=role, status=statut, email_verified=verifie, is_demo=demo, session_version=0)
    utilisateur.profile = EmployeeProfile(solde_annuel=reglage("conges_annuels"))
    appliquer_identite(utilisateur, donnees)
    appliquer_dossier(utilisateur, donnees)
    if mot_de_passe and not demo:
        v.mot_de_passe_valide(mot_de_passe)
    utilisateur.definir_mot_de_passe(mot_de_passe or secrets.token_urlsafe(32))
    db.session.add(utilisateur)
    db.session.flush()
    if avertir:
        jeton = creer_jeton(utilisateur, "reset", 60 * 72)
        envoyer("bienvenue", utilisateur.email, "Bienvenue sur la gestion des présences du CIMS",
                utilisateur=utilisateur, url=f"{adresse_application()}/reset-password/{jeton}")
    return utilisateur


def confirmer_adresse(utilisateur):
    """Adresse prouvee par un code. N'active jamais le compte : seul un administrateur le fait."""
    nouvelle = not utilisateur.email_verified
    utilisateur.email_verified = True
    if nouvelle and utilisateur.status == "pending":
        signaler(utilisateur)


def envoyer_reinitialisation(utilisateur):
    jeton = creer_jeton(utilisateur, "reset", 30)
    envoyer("reinitialisation", utilisateur.email, "Réinitialisation de votre mot de passe", utilisateur=utilisateur,
            url=f"{adresse_application()}/reset-password/{jeton}")


def dernier_admin(utilisateur):
    return utilisateur.role == "admin" and utilisateur.status == "active" and \
        User.query.filter(User.role == "admin", User.status == "active", User.id != utilisateur.id).count() == 0
