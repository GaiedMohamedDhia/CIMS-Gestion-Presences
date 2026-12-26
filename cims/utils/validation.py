"""Controles cote serveur. Chaque fonction renvoie la valeur propre ou leve Invalide."""
import re

from .temps import lire_date, lire_heure

EMAIL = re.compile(r"^[a-z0-9._%+-]{1,64}@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$")
TELEPHONE = re.compile(r"^\+?[0-9][0-9 .-]{6,18}[0-9]$")
MOTS_COURANTS = {"password", "motdepasse", "admin123", "azerty", "qwerty", "123456"}


class Invalide(ValueError):
    """Saisie refusee ; le message est destine a l'utilisateur."""


def texte(valeur, champ, maximum, requis=True, minimum=0):
    valeur = re.sub(r"[\x00-\x08\x0b-\x1f]", "", str(valeur or "")).strip()
    if requis and not valeur:
        raise Invalide(f"Le champ « {champ} » est obligatoire.")
    if valeur and len(valeur) < minimum:
        raise Invalide(f"Le champ « {champ} » doit contenir au moins {minimum} caractères.")
    if len(valeur) > maximum:
        raise Invalide(f"Le champ « {champ} » est limité à {maximum} caractères.")
    return valeur


def email(valeur):
    valeur = str(valeur or "").strip().lower()
    if len(valeur) > 150 or not EMAIL.match(valeur):
        raise Invalide("L'adresse email n'est pas valide.")
    return valeur


def telephone(valeur, requis=False):
    valeur = str(valeur or "").strip()
    if not valeur and not requis:
        return ""
    if not TELEPHONE.match(valeur):
        raise Invalide("Le numéro de téléphone n'est pas valide (exemple : +216 71 000 000).")
    return valeur


def choix(valeur, autorises, champ):
    if valeur not in autorises:
        raise Invalide(f"Choisissez une valeur pour « {champ} ».")
    return valeur


def nombre(valeur, champ, minimum, maximum, entier=True):
    try:
        n = int(valeur) if entier else float(str(valeur).replace(",", "."))
    except (TypeError, ValueError):
        raise Invalide(f"Le champ « {champ} » doit être un nombre.") from None
    if not minimum <= n <= maximum:
        raise Invalide(f"Le champ « {champ} » doit être compris entre {minimum} et {maximum}.")
    return n


def date_requise(valeur, champ="Date"):
    jour = lire_date(valeur)
    if jour is None or not 1950 <= jour.year <= 2100:
        raise Invalide(f"Le champ « {champ} » doit être une date valide.")
    return jour


def heure_requise(valeur, champ="Heure"):
    heure = lire_heure(valeur)
    if heure is None:
        raise Invalide(f"Le champ « {champ} » doit être une heure valide.")
    return heure


def mot_de_passe_valide(valeur, confirmation=None):
    valeur = valeur or ""
    if confirmation is not None and valeur != confirmation:
        raise Invalide("Les deux mots de passe sont différents.")
    if len(valeur) < 10 or len(valeur) > 128:
        raise Invalide("Le mot de passe doit contenir entre 10 et 128 caractères.")
    if not (re.search(r"[a-z]", valeur) and re.search(r"[A-Z]", valeur) and re.search(r"\d", valeur)
            and re.search(r"[^A-Za-z0-9]", valeur)):
        raise Invalide("Le mot de passe doit contenir une minuscule, une majuscule, un chiffre et un caractère spécial.")
    if any(m in valeur.lower() for m in MOTS_COURANTS):
        raise Invalide("Ce mot de passe contient une suite trop courante.")
    return valeur
