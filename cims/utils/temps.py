"""Dates et durees. Toutes les heures sont celles de Tunis, prises sur le serveur."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

FUSEAU = ZoneInfo("Africa/Tunis")
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]
MOIS_COURTS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def maintenant():
    return datetime.now(FUSEAU).replace(tzinfo=None, microsecond=0)


def aujourdhui():
    return maintenant().date()


def lire_date(texte, defaut=None):
    try:
        return date.fromisoformat((texte or "").strip())
    except ValueError:
        return defaut


def lire_heure(texte, defaut=None):
    try:
        return time.fromisoformat((texte or "").strip()[:5])
    except ValueError:
        return defaut


def jours_entre(debut, fin):
    for n in range((fin - debut).days + 1):
        yield debut + timedelta(days=n)


def duree(minutes):
    minutes = int(minutes or 0)
    return f"{minutes // 60} h {minutes % 60:02d}"


def date_longue(jour):
    return f"{JOURS[jour.weekday()]} {jour.day} {MOIS[jour.month - 1]} {jour.year}"


def bornes(periode, reference=None):
    """Premier et dernier jour de la periode qui contient la date de reference."""
    r = reference or aujourdhui()
    if periode == "jour":
        return r, r
    if periode == "semaine":
        lundi = r - timedelta(days=r.weekday())
        return lundi, lundi + timedelta(days=6)
    if periode == "annee":
        return date(r.year, 1, 1), date(r.year, 12, 31)
    debut = r.replace(day=1)
    return debut, (debut + timedelta(days=32)).replace(day=1) - timedelta(days=1)
