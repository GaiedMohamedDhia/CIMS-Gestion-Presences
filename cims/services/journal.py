"""Journal d'audit. Ne jamais y ecrire de mot de passe, de lien secret ni de motif medical."""
import json

from flask import has_request_context, request
from flask_login import current_user

from ..extensions import db
from ..models import ActivityLog

ACTIONS = {
    "connexion": "Connexion", "deconnexion": "Déconnexion", "inscription": "Inscription", "activation": "Demande d'activation",
    "compte_creation": "Création de compte", "compte_modification": "Modification de compte",
    "compte_statut": "Statut de compte", "compte_archivage": "Archivage", "role": "Changement de rôle",
    "mot_de_passe": "Mot de passe", "code": "Code de sécurité", "pointage": "Pointage", "presence_correction": "Correction de présence",
    "pointage_collectif": "Pointage collectif", "pause": "Pause", "verification": "Vérification de présence",
    "biometrie": "Terminal biométrique", "document": "Création de document", "signature": "Signature électronique", "absence": "Absence", "absence_decision": "Décision sur absence",
    "autorisation": "Autorisation de sortie", "conge": "Congé", "organisation": "Départements et horaires",
    "parametres": "Paramètres", "sauvegarde": "Sauvegarde", "restauration": "Restauration",
    "export": "Export", "import": "Import", "email": "Email",
}


# Ancienne ecriture des reglages (« Modifiés : rapport_signataire ») et phrases affichees a la place.
REGLAGES = {
    "etablissement_nom": "Modification du nom de l'établissement", "etablissement_sigle": "Modification du sigle",
    "etablissement_adresse": "Modification de l'adresse de l'établissement", "etablissement_telephone": "Modification du téléphone de l'établissement",
    "etablissement_email": "Modification de l'email de contact", "theme_defaut": "Modification du thème par défaut",
    "inscription_ouverte": "Ouverture ou fermeture des inscriptions", "activation_admin": "Modification de la règle d'activation des comptes",
    "email_activations": "Modification de l'adresse prévenue des demandes de compte", "detection_absences": "Modification de la détection automatique des absences",
    "heure_limite_absence": "Modification de l'heure limite de pointage", "conges_annuels": "Modification des jours de congé des nouveaux comptes",
    "rappel_justification_jours": "Modification du rappel de justification", "delai_justification_jours": "Modification du délai de justification des absences",
    "double_pointage": "Activation ou désactivation du double pointage", "ecart_max_minutes": "Modification de l'écart accepté entre les deux pointages",
    "synchro_minutes": "Modification du rythme de synchronisation des terminaux", "pauses_remunerees": "Modification des pauses rémunérées",
    "mode_horaire": "Changement du mode horaire", "email_pointage": "Modification des emails de pointage", "email_retard": "Modification des emails de retard",
    "email_absence": "Modification des emails d'absence", "rapport_periodique": "Modification du rapport périodique",
    "rapport_signataire": "Modification du signataire des rapports administratifs", "rapport_pied": "Modification du pied de page des rapports",
}


def lisible(detail):
    """Remplace les noms techniques des anciennes entrees, sans modifier le journal."""
    if detail.startswith("Modifiés : "):
        return ". ".join(REGLAGES.get(c.strip(), c.strip()) for c in detail[11:].split(","))
    return detail


def journaliser(action, detail="", succes=True, acteur=None, **donnees):
    """Les donnees supplementaires (avant, apres...) sont visibles dans la fenetre de detail du journal."""
    assert action in ACTIONS, action
    if acteur is None and has_request_context() and current_user.is_authenticated:
        acteur = current_user._get_current_object()
    db.session.add(ActivityLog(
        user_id=getattr(acteur, "id", None),
        acteur=f"{acteur.nom_complet} ({acteur.email})" if acteur is not None else "Système",
        action=action, detail=detail[:400], resultat="succes" if succes else "echec",
        donnees=json.dumps(donnees, ensure_ascii=False, default=str) if donnees else "",
        ip=(request.remote_addr or "") if has_request_context() else ""))
