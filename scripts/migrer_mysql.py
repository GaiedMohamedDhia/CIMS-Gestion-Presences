"""Reprend les donnees de l'ancienne version MySQL dans la base SQLite.

1. Exporter l'ancienne base (XAMPP, MySQL demarre) :
     C:\\xampp\\mysql\\bin\\mysqldump.exe -u root --result-file=export.sql gestion_presence
2. Verifier sans rien ecrire :   python scripts/migrer_mysql.py export.sql --simulation
3. Importer :                    python scripts/migrer_mysql.py export.sql

Rien n'est supprime : une sauvegarde est creee avant l'import, une ligne deja presente est ignoree
et chaque ligne ecartee est expliquee. Relancer la commande ne cree pas de doublon.
"""
import argparse
import re
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ECHAPPEMENTS = {"n": "\n", "r": "\r", "t": "\t", "0": "", "Z": ""}
TABLES = ("administrateur", "employe", "presence", "absence", "autorisation")


def _instructions(texte):
    """Decoupe le fichier SQL sur les points-virgules, sans se tromper dans les textes ni les commentaires."""
    debut, i, n = 0, 0, len(texte)
    morceaux = []
    while i < n:
        c = texte[i]
        if c in "'\"`":
            i += 1
            while i < n and texte[i] != c:
                i += 2 if texte[i] == "\\" and c != "`" else 1
        elif texte.startswith("-- ", i) or texte.startswith("--\n", i) or c == "#":
            fin = texte.find("\n", i)
            morceaux.append(texte[debut:i])
            i = debut = n if fin < 0 else fin
            continue
        elif texte.startswith("/*", i):
            fin = texte.find("*/", i)
            morceaux.append(texte[debut:i])
            i = debut = n if fin < 0 else fin + 2
            continue
        elif c == ";":
            morceaux.append(texte[debut:i])
            yield "".join(morceaux).strip()
            morceaux, debut = [], i + 1
        i += 1
    reste = "".join(morceaux) + texte[debut:]
    if reste.strip():
        yield reste.strip()


def _valeurs(texte):
    """Lit (1,'a',NULL),(2,'b',3.5) et renvoie une liste de listes."""
    lignes, ligne, i, n = [], None, 0, len(texte)
    while i < n:
        c = texte[i]
        if ligne is None:
            if c == "(":
                ligne = []
            i += 1
        elif c in "'\"":
            i, sortie = i + 1, []
            while i < n:
                if texte[i] == "\\":
                    sortie.append(ECHAPPEMENTS.get(texte[i + 1], texte[i + 1]))
                    i += 2
                elif texte[i] == c and texte[i + 1:i + 2] == c:
                    sortie.append(c)
                    i += 2
                elif texte[i] == c:
                    break
                else:
                    sortie.append(texte[i])
                    i += 1
            ligne.append("".join(sortie))
            i += 1
        elif c == ")":
            lignes.append(ligne)
            ligne = None
            i += 1
        elif c in ", \r\n\t":
            i += 1
        else:
            fin = re.compile(r"[,)]").search(texte, i)
            if fin is None:
                break
            brut = texte[i:fin.start()].strip()
            ligne.append(None if brut.upper() == "NULL" else brut)
            i = fin.start()
    return lignes


def lire_export(texte):
    """Renvoie {table: [dictionnaires]}. Les colonnes viennent de l'INSERT, sinon du CREATE TABLE."""
    colonnes, donnees = {}, {t: [] for t in TABLES}
    for ordre in _instructions(texte):
        creation = re.match(r"CREATE TABLE (?:IF NOT EXISTS )?`?(\w+)`?\s*\((.*)\)", ordre, re.S | re.I)
        if creation:
            noms = []
            for ligne in creation.group(2).split("\n"):
                m = re.match(r"\s*`?(\w+)`?\s+(?:int|varchar|text|date|time|timestamp|datetime|enum|tinyint|bigint)", ligne, re.I)
                if m and m.group(1).upper() not in {"PRIMARY", "UNIQUE", "KEY", "CONSTRAINT", "FOREIGN", "INDEX"}:
                    noms.append(m.group(1).lower())
            colonnes[creation.group(1).lower()] = noms
            continue
        insertion = re.match(r"INSERT (?:IGNORE )?INTO `?(\w+)`?\s*(?:\(([^)]*)\))?\s*VALUES\s*(.*)", ordre, re.S | re.I)
        if insertion and insertion.group(1).lower() in donnees:
            table = insertion.group(1).lower()
            noms = [c.strip(" `\n\r\t").lower() for c in insertion.group(2).split(",")] if insertion.group(2) else colonnes.get(table, [])
            for ligne in _valeurs(insertion.group(3)):
                if len(ligne) != len(noms):
                    raise ValueError(f"Table {table} : {len(ligne)} valeurs pour {len(noms)} colonnes.")
                donnees[table].append(dict(zip(noms, ligne)))
    # Sans identifiant dans l'INSERT, MySQL numerote a partir de 1.
    cles = {"administrateur": "idadministrateur", "employe": "idemploye"}
    for table, cle in cles.items():
        for n, ligne in enumerate(donnees[table], 1):
            ligne.setdefault(cle, str(n))
    return donnees


def _instant(texte, defaut):
    try:
        return datetime.fromisoformat((texte or "")[:19])
    except ValueError:
        return defaut


def importer(donnees):
    """Ecrit dans la session en cours, sans valider. Renvoie (compteurs, lignes ecartees)."""
    from cims.extensions import db
    from cims.models import Absence, Attendance, Authorization, User
    from cims.services.comptes import creer_utilisateur
    from cims.services.horaires import Calendrier
    from cims.services.journal import journaliser
    from cims.services.presences import recalculer
    from cims.utils.temps import lire_date, lire_heure, maintenant
    from cims.utils.validation import Invalide

    nb = dict.fromkeys(TABLES, 0)
    ecartes, employes = [], {}

    def compte(ligne, role, cle):
        table = "administrateur" if role == "admin" else "employe"
        adresse = (ligne.get("email") or "").strip().lower()
        existant = User.query.filter_by(email=adresse).first()
        if existant:
            if existant.role != role:
                ecartes.append(f"{table} {ligne[cle]} : l'email existe deja avec un autre role")
                return None
            return existant
        nom, prenom = (ligne.get("nom") or "").strip(), (ligne.get("prenom") or "").strip()
        if not prenom and " " in nom:       # l'ancien schema n'avait qu'un seul champ
            prenom, nom = nom.split(" ", 1)
        try:
            with db.session.begin_nested():
                u = creer_utilisateur({"prenom": prenom or "-", "nom": nom, "email": adresse,
                                       "genre": ligne.get("genre") or "Homme"}, role=role)
                u.prenom = prenom
        except Invalide as erreur:
            ecartes.append(f"{table} {ligne[cle]} : {erreur}")
            return None
        # Une vraie empreinte Werkzeug reste valable ; les autres imposent « mot de passe oublie ».
        ancienne = ligne.get("mot_de_passe") or ""
        if re.match(r"^(scrypt:\d+:\d+:\d+|pbkdf2:sha256:\d+)\$[^$]{8,}\$[0-9a-f]{64,}$", ancienne):
            u.password_hash = ancienne
        u.created_at = _instant(ligne.get("date_creation"), maintenant())
        nb[table] += 1
        return u

    for ligne in donnees["administrateur"]:
        compte(ligne, "admin", "idadministrateur")
    for ligne in donnees["employe"]:
        u = compte(ligne, "employee", "idemploye")
        if u:
            employes[ligne["idemploye"]] = u
    db.session.flush()

    calendrier = Calendrier()
    for table in ("presence", "absence", "autorisation"):
        for ligne in donnees[table]:
            u, jour = employes.get(ligne.get("idemploye")), lire_date(ligne.get("date"))
            repere = f"{table} {ligne.get('id' + table, '?')}"
            if u is None or jour is None:
                ecartes.append(f"{repere} : employe ou date introuvable")
                continue
            presente = Attendance.query.filter_by(user_id=u.id, date=jour).first()
            if table == "presence":
                heure = lire_heure((ligne.get("heure") or "").zfill(8))
                if presente:
                    continue
                if heure is None:
                    ecartes.append(f"{repere} : heure illisible")
                    continue
                p = Attendance(user_id=u.id, date=jour, check_in=datetime.combine(jour, heure), pause_minutes=0,
                               teletravail=False, source="import", motif="Reprise de l'ancienne base")
                p.user = u
                db.session.add(p)
                recalculer(p, calendrier)
            elif table == "absence":
                if Absence.query.filter_by(user_id=u.id, date=jour).first():
                    continue
                if presente:
                    ecartes.append(f"{repere} : une presence existe le meme jour, elle est conservee")
                    continue
                db.session.add(Absence(user_id=u.id, date=jour, motif=(ligne.get("motif") or "")[:255], source="import",
                                       rappel_le=maintenant()))
            else:
                motif = (ligne.get("motif") or "Non precise")[:500]
                if Authorization.query.filter_by(user_id=u.id, date=jour, motif=motif).first():
                    continue
                horaire = calendrier.horaire(u, jour)
                statut = {"acceptee": "acceptee", "refusee": "refusee"}.get(ligne.get("statut"), "en_attente")
                # L'ancienne base ne connaissait pas les heures : la demande couvre toute la journee.
                db.session.add(Authorization(user_id=u.id, date=jour, motif=motif, statut=statut,
                                             heure_debut=horaire.heure_debut, heure_fin=horaire.heure_fin,
                                             created_at=_instant(ligne.get("date_creation"), maintenant())))
            nb[table] += 1
        db.session.flush()
    journaliser("import", "Reprise MySQL : " + ", ".join(f"{v} {k}" for k, v in nb.items()))
    return nb, ecartes


def main():
    analyse = argparse.ArgumentParser(description="Import de l'ancienne base MySQL")
    analyse.add_argument("fichier", type=Path)
    analyse.add_argument("--simulation", action="store_true", help="compte les lignes sans rien enregistrer")
    analyse.add_argument("--avec-demo", action="store_true", help="autorise l'import a cote des comptes de demonstration")
    options = analyse.parse_args()
    contenu = options.fichier.read_bytes()
    texte = contenu.decode("utf-16" if contenu[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    donnees = lire_export(texte)
    if not any(donnees.values()):
        sys.exit("Aucune donnee reconnue dans ce fichier.")

    from cims import create_app
    from cims.extensions import db
    from cims.models import User
    from cims.services.demarrage import initialiser_base
    from cims.services.sauvegardes import sauvegarder
    app = create_app()
    with app.app_context():
        app.config["MODE_DEMO"] = False     # l'import ne doit pas creer de donnees fictives
        initialiser_base()
        if User.query.filter_by(is_demo=True).first() and not options.avec_demo:
            sys.exit("La base contient les comptes de demonstration. Mettez DEMO_MODE=false dans .env, rangez "
                     "instance/gestion_presences.db ailleurs, puis relancez ; ou ajoutez --avec-demo.")
        if not options.simulation and User.query.count():
            print("Sauvegarde :", sauvegarder("avant-import").name)
        nb, ecartes = importer(donnees)
        for table, total in nb.items():
            print(f"  {table:15} {total} ligne(s) importee(s) sur {len(donnees[table])} lue(s)")
        for ligne in ecartes:
            print("  ecartee :", ligne)
        if options.simulation:
            db.session.rollback()
            print("Simulation : rien n'a ete enregistre.")
        else:
            db.session.commit()
            print("Import termine. Les anciens mots de passe illisibles se remplacent par « Mot de passe oublie »,\n"
                  "ou par : python app.py mot-de-passe adresse@email")


if __name__ == "__main__":
    main()
