"""Parametres modifiables depuis l'application, avec leurs valeurs initiales."""
from flask import g

from ..extensions import db
from ..models import ApplicationSettings

DEFAUTS = {
    "etablissement_nom": "Centre Informatique du Ministère de la Santé",
    "etablissement_sigle": "CIMS",
    "etablissement_adresse": "",
    "etablissement_telephone": "",
    "etablissement_email": "",
    "theme_defaut": "auto",
    "inscription_ouverte": True,
    "email_activations": "",
    "detection_absences": True,
    "heure_limite_absence": "10:30",
    "conges_annuels": 26,
    "email_pointage": False,
    "email_retard": True,
    "email_absence": True,
    "rappel_justification_jours": 2,
    "delai_justification_jours": 3,
    "double_pointage": True,
    "ecart_max_minutes": 15,
    "synchro_minutes": 10,
    "pauses_remunerees": "",
    "mode_horaire": "auto",
    "rapport_periodique": "aucun",
    "rapport_signataire": "",
    "rapport_pied": "Document interne – diffusion restreinte",
    # Valeurs tenues par l'application, absentes de la page Parametres.
    "mode_horaire_depuis": "",
    "double_pointage_depuis": "",
    "version_donnees": 0,
    "panne_signalee": "",
    "epoque_sessions": "0",
    "derniere_detection": "",
    "dernier_rapport": "",
}


def _tous():
    if "reglages" not in g:
        g.reglages = {r.cle: r.valeur for r in ApplicationSettings.query.all()}
    return g.reglages


def reglage(cle):
    defaut = DEFAUTS[cle]
    valeur = _tous().get(cle)
    if valeur is None:
        return defaut
    if isinstance(defaut, bool):
        return valeur == "1"
    if isinstance(defaut, int):
        return int(valeur)
    return valeur


def definir(cle, valeur):
    """Enregistre un reglage ; renvoie vrai s'il a change. Le commit reste a l'appelant."""
    if cle not in DEFAUTS:
        raise KeyError(cle)
    if reglage(cle) == valeur:
        return False
    brut = ("1" if valeur else "0") if isinstance(valeur, bool) else str(valeur)
    ligne = db.session.get(ApplicationSettings, cle)
    if ligne is None:
        db.session.add(ApplicationSettings(cle=cle, valeur=brut))
    else:
        ligne.valeur = brut
    _tous()[cle] = brut
    return True
