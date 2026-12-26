"""Import d'employes depuis CSV ou Excel : analyse, apercu, puis creation apres confirmation."""
import csv
import json
import re
import unicodedata
import uuid
from datetime import date, datetime
from io import BytesIO, StringIO

from flask import current_app
from openpyxl import load_workbook

from ..models import Department, EmployeeProfile, User
from ..utils import validation as v
from ..utils.temps import maintenant
from .comptes import GENRES, creer_utilisateur

COLONNES = ["prenom", "nom", "email", "genre", "telephone", "matricule", "departement", "poste", "date_embauche"]
REQUISES = {"prenom", "nom", "email", "genre"}
LIGNES_MAX = 500


def _cle(texte):
    sans = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode().lower().strip()
    return re.sub(r"[^a-z]+", "_", sans).strip("_")


def _tableau(nom, contenu):
    if nom.lower().endswith(".xlsx"):
        try:
            classeur = load_workbook(BytesIO(contenu), read_only=True, data_only=True)
            feuille = classeur.active
            lignes = []
            for n, ligne in enumerate(feuille.iter_rows(values_only=True, max_col=30)):
                if n > LIGNES_MAX + 1:
                    break
                lignes.append(ligne)
            return lignes
        except Exception:
            raise v.Invalide("Ce fichier Excel est illisible.") from None
    if nom.lower().endswith(".csv"):
        try:
            texte = contenu.decode("utf-8-sig")
        except UnicodeDecodeError:
            texte = contenu.decode("cp1252", "replace")
        entete = texte.split("\n", 1)[0]
        return list(csv.reader(StringIO(texte), delimiter=";" if entete.count(";") >= entete.count(",") else ","))
    raise v.Invalide("Choisissez un fichier .csv ou .xlsx.")


def analyser(envoi):
    if envoi is None or not envoi.filename:
        raise v.Invalide("Choisissez un fichier à importer.")
    limite = current_app.config["TAILLE_MAX_FICHIER"]
    contenu = envoi.stream.read(limite + 1)
    if len(contenu) > limite:
        raise v.Invalide("Le fichier est trop volumineux.")
    tableau = [ligne for ligne in _tableau(envoi.filename, contenu) if any(c not in (None, "") for c in ligne)]
    if len(tableau) < 2:
        raise v.Invalide("Le fichier ne contient aucune ligne à importer.")
    if len(tableau) > LIGNES_MAX + 1:
        raise v.Invalide(f"Un import est limité à {LIGNES_MAX} lignes.")
    entetes = [_cle(c) for c in tableau[0]]
    manquantes = REQUISES - set(entetes)
    if manquantes:
        raise v.Invalide("Colonnes manquantes : " + ", ".join(sorted(manquantes)) + ".")
    departements = {_cle(d.nom): d for d in Department.query.filter_by(archive=False)}
    departements |= {_cle(d.code): d for d in Department.query.filter_by(archive=False)}
    emails = {e for (e,) in User.query.with_entities(User.email)}
    matricules = {m for (m,) in EmployeeProfile.query.with_entities(EmployeeProfile.matricule)}
    resultat = []
    for numero, ligne in enumerate(tableau[1:], start=2):
        brut = {k: (c.date().isoformat() if isinstance(c, datetime) else c.isoformat() if isinstance(c, date)
                    else str(c if c is not None else "").strip()) for k, c in zip(entetes, ligne) if k in COLONNES}
        erreurs = []

        def controler(fonction, *args, **kw):
            try:
                return fonction(*args, **kw)
            except v.Invalide as e:
                erreurs.append(str(e))
                return ""
        donnees = {
            "prenom": controler(v.texte, brut.get("prenom"), "Prénom", 80),
            "nom": controler(v.texte, brut.get("nom"), "Nom", 80),
            "email": controler(v.email, brut.get("email")),
            "genre": controler(v.choix, (brut.get("genre") or "").capitalize(), GENRES, "Genre"),
            "telephone": controler(v.telephone, brut.get("telephone")),
            "poste": controler(v.texte, brut.get("poste"), "Poste", 100, requis=False),
            "matricule": brut.get("matricule", ""), "department_id": "", "date_embauche": "",
        }
        if donnees["matricule"] and not re.fullmatch(r"[A-Za-z0-9/_-]{1,20}", donnees["matricule"]):
            erreurs.append("Matricule invalide.")
        if brut.get("date_embauche"):
            texte = re.sub(r"^(\d{2})/(\d{2})/(\d{4})$", r"\3-\2-\1", brut["date_embauche"])
            jour = controler(v.date_requise, texte, "Date d'embauche")
            donnees["date_embauche"] = jour.isoformat() if jour else ""
        if brut.get("departement"):
            trouve = departements.get(_cle(brut["departement"]))
            if trouve:
                donnees["department_id"] = str(trouve.id)
            else:
                erreurs.append(f"Département inconnu : {brut['departement'][:40]}.")
        if donnees["email"] in emails:
            erreurs.append("Email déjà utilisé.")
        if donnees["matricule"] and donnees["matricule"] in matricules:
            erreurs.append("Matricule déjà attribué.")
        emails.add(donnees["email"])
        matricules.add(donnees["matricule"])
        resultat.append({"numero": numero, "donnees": donnees, "departement": brut.get("departement", ""),
                         "erreurs": erreurs})
    return resultat


def _dossier():
    dossier = current_app.config["DOSSIER_INSTANCE"] / "imports"
    dossier.mkdir(exist_ok=True)
    for ancien in dossier.glob("*.json"):       # un apercu abandonne ne reste pas
        if maintenant().timestamp() - ancien.stat().st_mtime > 3600:
            ancien.unlink(missing_ok=True)
    return dossier


def mettre_en_attente(lignes):
    cle = uuid.uuid4().hex
    valides = [ligne["donnees"] for ligne in lignes if not ligne["erreurs"]]
    (_dossier() / f"{cle}.json").write_text(json.dumps(valides), encoding="utf-8")
    return cle


def confirmer(cle, avertir):
    if not re.fullmatch(r"[0-9a-f]{32}", cle or ""):
        raise v.Invalide("Import introuvable.")
    fichier = _dossier() / f"{cle}.json"
    if not fichier.is_file():
        raise v.Invalide("Cet aperçu a expiré. Envoyez de nouveau le fichier.")
    crees = [creer_utilisateur(d, avertir=avertir) for d in json.loads(fichier.read_text(encoding="utf-8"))]
    fichier.unlink()
    return crees
