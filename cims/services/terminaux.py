"""Terminaux biometriques. L'empreinte reste dans l'appareil : CIMS ne recoit que des identifiants et des heures.

- zkteco     : SDK officiel du fabricant (zkemkeeper.dll), a installer sur le PC Windows qui heberge CIMS ;
- fichier    : tout autre appareil, par l'import des pointages qu'il exporte ;
- simulateur : demonstration seulement, absent en production. Il ne reconnait aucune empreinte.
"""
import csv
import ipaddress
import json
import re
import sys
from collections import namedtuple
from datetime import datetime, timedelta
from io import BytesIO, StringIO

from flask import current_app

from ..extensions import db
from ..models import AttendanceEvent, BiometricCredential, BiometricDevice, User
from ..utils.temps import maintenant
from ..utils.validation import Invalide
from .horaires import Calendrier
from .journal import journaliser
from .reglages import reglage
from .verification import actualiser

Pointage = namedtuple("Pointage", "identifiant instant sens")
SENS_ZKTECO = {0: "arrivee", 1: "depart", 2: "autre", 3: "autre", 4: "arrivee", 5: "depart"}
MOTS_SENS = {"arrivee": ("arriv", "entr", "c/in", "checkin", "check in", "in"), "depart": ("depart", "départ", "sort", "c/out", "checkout", "check out", "out")}
IDENTIFIANT = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
LIGNES_MAX = 50000


class TerminalErreur(Exception):
    """Le terminal n'a pas repondu. Le message est affiche a l'administrateur."""


def adresse_locale(valeur):
    try:
        ip = ipaddress.ip_address((valeur or "").strip())
    except ValueError:
        raise Invalide("L'adresse IP du terminal n'est pas valide (exemple : 192.168.1.201).") from None
    if not ip.is_private or ip.is_multicast or ip.is_unspecified:
        raise Invalide("Le terminal doit avoir une adresse du réseau local.")
    return str(ip)


def simulateur_permis():
    return current_app.config["ENVIRONNEMENT"] != "production"


# --- Lecture des appareils -----------------------------------------------------------------------------------------

def _objet_zkteco():
    if sys.platform != "win32":
        raise TerminalErreur("Le SDK ZKTeco fonctionne seulement sous Windows. Utilisez l'import de fichier.")
    try:
        import comtypes
        import comtypes.client
    except ImportError:
        raise TerminalErreur("Le composant « comtypes » manque : relancez INSTALL_WINDOWS.bat.") from None
    comtypes.CoInitialize()
    try:
        return comtypes.client.CreateObject("zkemkeeper.ZKEM", dynamic=False)
    except OSError:
        raise TerminalErreur("Le SDK officiel ZKTeco (zkemkeeper.dll) n'est pas installé sur cet ordinateur. "
                             "Installez-le, ou importez le fichier exporté par le terminal.") from None


def _connecter(terminal, zk):
    if terminal.cle_communication:
        zk.SetCommPassword(terminal.cle_communication)
    if not zk.Connect_Net(terminal.adresse_ip, terminal.port):
        raise TerminalErreur(f"Le terminal {terminal.adresse_ip}:{terminal.port} ne répond pas. Vérifiez son alimentation, le réseau et la clé de communication.")


def _valeurs(reponse):
    """Le SDK renvoie les valeurs de sortie et l'indicateur de reussite dans un seul tuple."""
    reponse = list(reponse) if isinstance(reponse, (tuple, list)) else [reponse]
    return bool(reponse[-1]), reponse[:-1]


def _lire_zkteco(terminal, lire=True):
    zk = _objet_zkteco()
    try:
        _connecter(terminal, zk)
        try:
            ok, valeurs = _valeurs(zk.GetSerialNumber(1))
            serie = str(valeurs[0]) if ok and valeurs else ""
            if not lire:
                return serie, []
            pointages = []
            zk.EnableDevice(1, False)       # le terminal attend pendant la lecture
            try:
                if zk.ReadGeneralLogData(1):
                    while len(pointages) < LIGNES_MAX:
                        ok, x = _valeurs(zk.SSR_GetGeneralLogData(1))
                        if not ok:
                            break
                        # numero, mode de verification (ignore), sens, annee, mois, jour, heure, minute, seconde
                        pointages.append(Pointage(str(x[0]).strip(), datetime(*[int(n) for n in x[3:9]]), SENS_ZKTECO.get(int(x[2]), "inconnu")))
            finally:
                zk.EnableDevice(1, True)
            return serie, pointages
        finally:
            zk.Disconnect()
    except TerminalErreur:
        raise
    except Exception as cause:  # noqa: BLE001 - le SDK leve des erreurs COM variees
        current_app.logger.error("Terminal %s : %s", terminal.id, type(cause).__name__)
        raise TerminalErreur(f"Le SDK du terminal a renvoyé une erreur ({type(cause).__name__}).") from None


def _tampon(terminal):
    return json.loads(terminal.tampon or "{}")


def _lire_simulateur(terminal, lire=True):
    if not simulateur_permis():
        raise TerminalErreur("Le simulateur est désactivé en production.")
    t = _tampon(terminal)
    if t.get("panne"):
        raise TerminalErreur("Panne simulée : le terminal ne répond pas.")
    return "SIMULATEUR", [Pointage(i, datetime.fromisoformat(d), s) for i, d, s in t.get("pointages", [])] if lire else []


LECTEURS = {"zkteco": _lire_zkteco, "simulateur": _lire_simulateur}


def _echec(terminal, erreur, quoi):
    terminal.etat, terminal.derniere_erreur, terminal.dernier_essai = "erreur", str(erreur)[:300], maintenant()
    journaliser("biometrie", f"{quoi} impossible : {terminal.nom}. {erreur}", succes=False)


def tester(terminal):
    """Vrai si l'appareil repond. L'etat affiche vient toujours d'un essai reel."""
    if terminal.genre == "fichier":
        raise Invalide("Cet appareil fonctionne par import de fichier : il n'y a pas de connexion à tester.")
    try:
        serie, _ = LECTEURS[terminal.genre](terminal, False)
    except TerminalErreur as erreur:
        _echec(terminal, erreur, "Connexion")
        return False
    terminal.etat, terminal.derniere_erreur, terminal.dernier_essai, terminal.numero_serie = "connecte", "", maintenant(), serie[:60]
    journaliser("biometrie", f"Connexion réussie : {terminal.nom}")
    return True


def synchroniser(terminal, silencieux=False):
    if terminal.genre == "fichier":
        raise Invalide("Cet appareil fonctionne par import de fichier.")
    try:
        serie, pointages = LECTEURS[terminal.genre](terminal)
    except TerminalErreur as erreur:
        repetee = terminal.etat == "erreur" and terminal.derniere_erreur == str(erreur)[:300]
        if silencieux and repetee:      # une panne qui dure n'est notee qu'une fois
            terminal.dernier_essai = maintenant()
        else:
            _echec(terminal, erreur, "Synchronisation")
        return None
    bilan = enregistrer(terminal, pointages, "simulateur" if terminal.genre == "simulateur" else "terminal")
    terminal.numero_serie = serie[:60]
    if bilan["nouveaux"] or not silencieux:
        journaliser("biometrie", f"Synchronisation : {terminal.nom}, {bilan['nouveaux']} nouveau(x) pointage(s), {bilan['inconnus']} sans employé associé")
    return bilan


def enregistrer(terminal, pointages, source):
    """Ajoute les pointages encore inconnus, puis rapproche les journees concernees."""
    instant = maintenant()
    associes = {c.identifiant: c.user for c in terminal.identifiants}
    connues = {cle for (cle,) in db.session.query(AttendanceEvent.cle).filter(AttendanceEvent.device_id == terminal.id)}
    bilan, journees = {"nouveaux": 0, "doublons": 0, "inconnus": 0, "rejetes": 0}, set()
    for p in pointages:
        if not IDENTIFIANT.match(p.identifiant) or p.instant > instant + timedelta(minutes=5) or p.instant < instant - timedelta(days=366):
            bilan["rejetes"] += 1       # horloge du terminal dereglee ou ligne illisible
            continue
        cle = f"dev:{terminal.id}:{p.identifiant}:{p.instant.isoformat()}"
        if cle in connues:
            bilan["doublons"] += 1
            continue
        connues.add(cle)
        personne = associes.get(p.identifiant)
        db.session.add(AttendanceEvent(user_id=personne.id if personne else None, device_id=terminal.id, source=source,
                                       identifiant=p.identifiant, instant=p.instant, sens=p.sens, cle=cle))
        bilan["nouveaux"] += 1
        if personne is None:
            bilan["inconnus"] += 1
        elif personne.role == "employee":
            journees.add((personne, p.instant.date()))
    db.session.flush()
    _rapprocher(journees)
    terminal.etat, terminal.derniere_erreur = "connecte", ""
    terminal.dernier_essai = terminal.derniere_synchro = instant
    return bilan


def _rapprocher(journees):
    calendrier = Calendrier()
    for personne, jour in sorted(journees, key=lambda x: (x[1], x[0].id)):
        actualiser(personne, jour, calendrier)


def associer(terminal, personne, identifiant):
    """Rattache un identifiant a un employe, y compris ses pointages deja recus."""
    identifiant = (identifiant or "").strip()
    if not IDENTIFIANT.match(identifiant):
        raise Invalide("L'identifiant du terminal contient seulement des lettres, chiffres et tirets.")
    if personne is None or personne.role != "employee":
        raise Invalide("Choisissez un employé.")
    for c in terminal.identifiants:
        if c.identifiant == identifiant:
            raise Invalide(f"L'identifiant {identifiant} est déjà associé à {c.user.nom_complet}.")
        if c.user_id == personne.id:
            raise Invalide(f"{personne.nom_complet} a déjà un identifiant sur ce terminal.")
    db.session.add(BiometricCredential(user_id=personne.id, device=terminal, identifiant=identifiant, consentement_le=maintenant()))
    recus = AttendanceEvent.query.filter_by(device_id=terminal.id, identifiant=identifiant, user_id=None).all()
    for e in recus:
        e.user_id = personne.id
    db.session.flush()
    _rapprocher({(personne, e.instant.date()) for e in recus})
    return len(recus)


def orphelins(terminal):
    return db.session.query(AttendanceEvent.identifiant, db.func.count(AttendanceEvent.id)).filter_by(device_id=terminal.id, user_id=None) \
        .group_by(AttendanceEvent.identifiant).order_by(AttendanceEvent.identifiant).all()


# --- Import des pointages exportes ----------------------------------------------------------------------------------

DATE = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?|(\d{1,2})[-/](\d{1,2})[-/](\d{4})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?")


def _instant(texte):
    m = DATE.search(texte)
    if not m:
        return None
    g = [int(x) if x else 0 for x in m.groups()]
    try:
        return datetime(*g[:6]) if m[1] else datetime(g[8], g[7], g[6], *g[9:12])
    except ValueError:
        return None


def _sens(cellules):
    for c in cellules:
        c = c.strip().lower()
        for sens, mots in MOTS_SENS.items():
            if any(c == m or (len(m) > 3 and c.startswith(m)) for m in mots):
                return sens
    return "inconnu"


def analyser(envoi):
    """Lit un export attlog.dat, CSV, TXT ou Excel : identifiant, puis date et heure, puis sens facultatif."""
    if envoi is None or not envoi.filename:
        raise Invalide("Choisissez le fichier exporté par le terminal.")
    contenu = envoi.stream.read(current_app.config["TAILLE_MAX_FICHIER"] + 1)
    if len(contenu) > current_app.config["TAILLE_MAX_FICHIER"]:
        raise Invalide("Le fichier dépasse 5 Mo.")
    nom = envoi.filename.lower()
    if nom.endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            feuille = load_workbook(BytesIO(contenu), read_only=True, data_only=True).active
            tableau = [["" if c is None else str(c) for c in ligne] for ligne in feuille.iter_rows(max_row=LIGNES_MAX, max_col=12, values_only=True)]
        except Exception:  # noqa: BLE001
            raise Invalide("Ce fichier Excel est illisible.") from None
    elif nom.endswith((".dat", ".txt", ".csv")):
        try:
            texte = contenu.decode("utf-8-sig")
        except UnicodeDecodeError:
            texte = contenu.decode("cp1252", "replace")
        premiere = next((ligne for ligne in texte.splitlines() if ligne.strip()), "")
        separateur = max("\t;,", key=premiere.count)
        tableau = list(csv.reader(StringIO(texte), delimiter=separateur))[:LIGNES_MAX]
    else:
        raise Invalide("Formats acceptés : .dat, .txt, .csv et .xlsx.")
    pointages, ignorees = [], 0
    for ligne in tableau:
        cellules = [c.strip() for c in ligne if c is not None]
        if not any(cellules):
            continue
        identifiant = next((c for c in cellules if c), "")
        if re.fullmatch(r"\d+\.0", identifiant):
            identifiant = identifiant[:-2]
        reste = cellules[cellules.index(next(c for c in cellules if c)) + 1:]
        instant = _instant(" ".join(reste))
        if instant is None or not IDENTIFIANT.match(identifiant):
            ignorees += 1
            continue
        pointages.append(Pointage(identifiant, instant, _sens(reste)))
    if not pointages:
        raise Invalide("Aucun pointage reconnu dans ce fichier. Il faut un identifiant puis une date et une heure par ligne.")
    return pointages, ignorees


# --- Simulateur -----------------------------------------------------------------------------------------------------

def simuler(terminal, identifiant, instant, sens):
    """Prepare un passage fictif ; il n'arrive dans CIMS qu'a la synchronisation, comme avec un vrai appareil."""
    if terminal.genre != "simulateur" or not simulateur_permis():
        raise Invalide("Seul un simulateur peut recevoir un passage simulé.")
    if not any(c.identifiant == identifiant for c in terminal.identifiants):
        raise Invalide("Cet identifiant n'est associé à aucun employé.")
    if instant > maintenant():
        raise Invalide("Un passage ne peut pas être simulé dans le futur.")
    t = _tampon(terminal)
    t["pointages"] = (t.get("pointages", []) + [[identifiant, instant.isoformat(), sens]])[-500:]
    terminal.tampon = json.dumps(t)


def basculer_panne(terminal):
    if terminal.genre != "simulateur" or not simulateur_permis():
        raise Invalide("Seul un simulateur peut simuler une panne.")
    t = _tampon(terminal)
    t["panne"] = not t.get("panne")
    terminal.tampon = json.dumps(t)
    return t["panne"]


def en_panne_simulee(terminal):
    return bool(_tampon(terminal).get("panne"))


# --- Taches de fond -------------------------------------------------------------------------------------------------

def suivis():
    return BiometricDevice.query.filter(BiometricDevice.actif, BiometricDevice.genre != "fichier").all() if reglage("double_pointage") else []


def synchroniser_tous():
    limite = maintenant() - timedelta(minutes=reglage("synchro_minutes"))
    for terminal in suivis():
        if terminal.synchro_auto and (terminal.dernier_essai is None or terminal.dernier_essai <= limite):
            synchroniser(terminal, silencieux=True)
            db.session.commit()


def sans_donnees(limite):
    """Terminaux actifs dont les pointages n'ont pas ete recus depuis l'heure indiquee : panne ou retard de lecture."""
    return [t for t in suivis() if t.derniere_synchro is None or t.derniere_synchro < limite]


def personnes_associables(terminal):
    pris = {c.user_id for c in terminal.identifiants}
    return [u for u in User.query.filter(User.role == "employee", User.status != "archived").order_by(User.nom, User.prenom) if u.id not in pris]
