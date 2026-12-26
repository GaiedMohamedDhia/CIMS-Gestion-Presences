"""Execute les tests automatiques et ecrit TEST_REPORT.md a partir des resultats reels.

    python scripts/rapport_tests.py [resultats_navigateur.json ...]

Les fichiers JSON viennent de scripts/essais_navigateur.py. Sans eux, les essais en navigateur sont
notes « non executes ».
"""
import json
import platform
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
EXIGENCES = """Création automatique de SQLite|Connexion administrateur|Connexion employé|Déconnexion|Inscription|Modification du profil
Upload d'un avatar|Suppression d'un avatar|Modification du mot de passe|Réinitialisation du mot de passe|Ajout d'un employé
Modification d'un employé|Archivage d'un employé|Pointage d'arrivée|Pointage de départ|Double pointage refusé|Calcul des retards
Calcul des heures travaillées|Pointage collectif|Déclaration d'une absence|Upload d'un justificatif|Validation d'une absence
Demande d'autorisation|Acceptation d'une autorisation|Refus d'une autorisation|Demande de congé|Validation d'un congé|Notifications
Emails en mode développement|Export PDF|Export Excel|Recherche et filtres|Protection des routes administrateur
Isolation des données entre employés|Protection CSRF|Mode sombre|Interface responsive|Pages 404 et 500|Sauvegarde|Restauration"""
EXIGENCES = [t.strip() for t in EXIGENCES.replace("\n", "|").split("|")]
V3 = ["Double pointage", "Vérification et fausses déclarations", "Terminaux biométriques (SDK imité, fichiers, simulateur)", "Pauses", "Horaire normal et Ramadan",
      "Dossier d'absence", "Congés : exclusion et rapports", "Pointage collectif", "Signature et documents", "Droits, comptes, administrateurs séparés", "Journal d'audit",
      "Filtre des départements"]
OBLIGATOIRES = {        # liste « Tests obligatoires » de la V3 : intitule -> debut du nom des tests
    "Pointage collectif présent sans motif": ["test_collectif_present_sans_motif"], "Pointage collectif absent avec motif": ["test_collectif_un_rapport_par_absence"],
    "Pointage normal à 08h30": ["test_retard_et_tolerance[8-30"], "Retard à 08h31": ["test_retard_et_tolerance[8-31"],
    "Pointage Ramadan à 09h00": ["test_horaire_du_ramadan[9-0"], "Retard Ramadan à 09h01": ["test_horaire_du_ramadan[9-1"],
    "Début et fin de pause": ["test_pause_complete"], "Calcul de la durée d'une pause": ["test_pause_complete", "test_pause_remuneree", "test_pauses_pointees"],
    "Affichage des pauses chez l'administrateur": ["test_pause_complete"], "Acceptation d'un congé": ["test_validation_conge", "test_rapport_de_conge[acceptee"],
    "Refus avec motif obligatoire": ["test_rapport_de_conge[refusee", "test_refus_conge"], "Exclusion des employés en congé": ["test_conge_exclu"],
    "Notification d'absence": ["test_dossier_d_absence", "test_notifications"], "Email d'absence": ["test_dossier_d_absence"],
    "Email d'acceptation de congé": ["test_rapport_de_conge[acceptee"], "Email de refus de congé": ["test_rapport_de_conge[refusee"],
    "Génération du rapport de congé": ["test_rapport_de_conge"], "Affichage réel de la signature dans le PDF": ["test_fausse_declaration", "test_document_non_signe", "test_rapport_de_conge"],
    "Vérification des documents": ["test_sceau_numerique", "test_verification_publique"], "Export du journal d'audit": ["test_journal_filtre"],
    "Filtrage de tous les départements": ["test_filtre_des_departements"], "Séparation des administrateurs et employés": ["test_administrateurs_separes"],
    "Sécurité et permissions": ["test_droits_toutes", "test_administrateur_aux_droits", "test_chaque_route", "test_isolation", "test_csrf"],
    "Persistance après redémarrage": ["test_donnees_conservees"]}
FICHIERS = ["comptes", "temps", "administration", "systeme", "securite", "demarrage", "v3"]


def lancer():
    """Un processus par fichier : les bases de test sont separees, l'ordre n'a pas d'importance."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        lances = [(nom, subprocess.Popen(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={tmp}/{nom}", f"--junitxml={tmp}/{nom}.xml",
             f"tests/test_{nom}.py"], cwd=RACINE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)) for nom in FICHIERS]
        cas = []
        for nom, processus in lances:
            sortie = processus.communicate()[0].decode("utf-8", "replace")
            rapport = Path(tmp, nom + ".xml")
            if not rapport.exists():
                sys.exit(f"Les tests « {nom} » n'ont pas pu demarrer :\n{sortie}")
            for c in ET.parse(rapport).iter("testcase"):
                echec = c.find("failure") if c.find("failure") is not None else c.find("error")
                etat = "echec" if echec is not None else "ignore" if c.find("skipped") is not None else "reussi"
                cas.append({"fichier": nom, "nom": c.get("name"), "duree": float(c.get("time", 0)), "etat": etat,
                            "erreur": (echec.get("message") or "")[:300].replace("\n", " ").replace("|", "/") if echec is not None else "",
                            "exigences": [int(p.get("value")) for p in c.iter("property") if p.get("name") == "exigence"]})
        return cas


def main():
    navigateur = []
    for f in sys.argv[1:]:
        navigateur += json.loads(Path(f).read_text(encoding="utf-8"))
    # Le controle de la console est repete dans chaque groupe d'essais : une seule ligne, en echec si un groupe echoue.
    uniques = {}
    for e in navigateur:
        if e["titre"] not in uniques or not e["reussi"]:
            uniques[e["titre"]] = e
    navigateur = list(uniques.values())
    cas = lancer()
    reussis = sum(c["etat"] == "reussi" for c in cas)
    echecs = [c for c in cas if c["etat"] == "echec"]
    nav_ok = sum(r["reussi"] for r in navigateur)
    lignes = [
        "# Rapport de tests", "",
        f"Généré le {datetime.now():%d/%m/%Y à %H:%M} par `scripts/rapport_tests.py`, à partir des résultats réels.", "",
        f"- Système : {platform.system()} {platform.release()}, Python {platform.python_version()}",
        f"- Tests automatiques : **{reussis} réussis**, {len(echecs)} en échec, {len(cas) - reussis - len(echecs)} ignorés, sur {len(cas)}",
        f"- Essais dans le navigateur Chromium : **{nav_ok} réussis** sur {len(navigateur)}" if navigateur else "- Essais dans un navigateur : non exécutés", "",
        "## Les 40 tests demandés", "",
        "Un même test peut couvrir plusieurs exigences ; les variantes invalides comptent chacune pour un cas.", "",
        "| N° | Exigence | Tests automatiques | Navigateur | Résultat |", "|---|---|---|---|---|"]
    for n, titre in enumerate(EXIGENCES, 1):
        auto = [c for c in cas if n in c["exigences"]]
        nav = [r for r in navigateur if r["exigence"] == n]
        tout = [c["etat"] == "reussi" for c in auto] + [r["reussi"] for r in nav]
        etat = "Non exécuté" if not tout else "Réussi" if all(tout) else "**Échec**"
        lignes.append(f"| {n} | {titre} | {sum(c['etat'] == 'reussi' for c in auto)}/{len(auto)} | "
                      f"{str(sum(r['reussi'] for r in nav)) + '/' + str(len(nav)) if nav else '–'} | {etat} |")
    lignes += ["", "## Tests obligatoires de la V3", "", "| Demande | Tests automatiques | Résultat |", "|---|---|---|"]
    for titre, noms in OBLIGATOIRES.items():
        etats = [c["etat"] == "reussi" for c in cas if c["nom"].startswith(tuple(noms))]
        lignes.append(f"| {titre} | {sum(etats)}/{len(etats)} | {'Non exécuté' if not etats else 'Réussi' if all(etats) else '**Échec**'} |")
    lignes += ["| Pointage biométrique sur un appareil réel | – | Non exécuté : aucun appareil disponible |", "", "Par thème :", "",
               "| Thème | Tests automatiques | Navigateur | Résultat |", "|---|---|---|---|"]
    for n, titre in enumerate(V3, 41):
        auto = [c["etat"] == "reussi" for c in cas if n in c["exigences"]]
        nav = [r["reussi"] for r in navigateur if r["exigence"] == n]
        lignes.append(f"| {titre} | {sum(auto)}/{len(auto)} | {f'{sum(nav)}/{len(nav)}' if nav else '–'} | {'Réussi' if all(auto + nav) and auto + nav else '**Échec**'} |")
    if navigateur:
        lignes += ["", "## Essais dans le navigateur", "", "| Essai | Durée | Résultat |", "|---|---|---|"]
        lignes += [f"| {r['titre']} | {r['duree']} s | {'Réussi' if r['reussi'] else '**Échec** : ' + r['erreur'].replace(chr(10), ' ')[:250]} |" for r in navigateur]
    lignes += ["", "## Non testé", "",
               "- **Terminal biométrique réel** : aucun appareil n'était disponible. La lecture ZKTeco est testée avec un SDK imité, les fichiers avec des exports fabriqués, "
               "et le reste avec le simulateur, qui ne reconnaît aucune empreinte.",
               "- **Arrivée des emails dans la boîte du destinataire** : un essai séparé avec Gmail, le 26/12/2026, a envoyé quatre emails de la V3 (absence, justification refusée, "
               "congé accepté, congé refusé, les trois derniers avec leur PDF joint). Gmail les a tous acceptés ; leur arrivée doit être confirmée par le titulaire de la boîte.",
               "- **Certificat délivré par une autorité de certification** : seul le certificat interne de CIMS a été essayé.",
               "- **QR code lu avec un téléphone** : l'adresse 127.0.0.1 n'est pas joignable depuis un téléphone ; il faut renseigner `URL_PUBLIQUE`.",
               "- **Reprise de votre base MySQL réelle** : testée avec un export fabriqué et avec l'ancien `database.sql` (1 administrateur et 3 employés repris), pas avec le contenu de votre MySQL.",
               "- **Installation sous Linux** : les scripts `.sh` ont été relus, pas exécutés sur une machine Linux.",
               "- **Navigateurs autres que Chromium** (Firefox, Safari) et charge avec de nombreux utilisateurs simultanés.", "",
               "## Détail des tests automatiques", ""]
    for nom in FICHIERS:
        groupe = [c for c in cas if c["fichier"] == nom]
        lignes += [f"### tests/test_{nom}.py ({sum(c['etat'] == 'reussi' for c in groupe)}/{len(groupe)})", "", "| Test | Durée | Résultat |", "|---|---|---|"]
        lignes += [f"| `{c['nom'].replace('|', '/')}` | {c['duree']:.2f} s | {'Réussi' if c['etat'] == 'reussi' else '**Échec** : ' + c['erreur'] if c['erreur'] else c['etat']} |" for c in groupe] + [""]
    (RACINE / "TEST_REPORT.md").write_text("\n".join(lignes), encoding="utf-8")
    print(f"{reussis}/{len(cas)} tests automatiques, {nav_ok}/{len(navigateur)} essais en navigateur")
    manquantes = [n for n in range(1, 41) if not any(n in c["exigences"] for c in cas) and not any(r["exigence"] == n for r in navigateur)]
    if manquantes:
        print("Exigences sans test execute :", manquantes)
    sys.exit(1 if echecs or nav_ok < len(navigateur) else 0)


if __name__ == "__main__":
    main()
