# CIMS – Gestion intelligente des présences (V3)

![Connexion](docs/captures/01_connexion.png)

Application web du Centre Informatique du Ministère de la Santé pour suivre les présences, les absences, les autorisations de sortie et les congés. Python, Flask et SQLite : aucun serveur MySQL, aucun Node.js, aucun service en ligne.

## Démarrer

**Windows** : double-cliquez sur `INSTALL_WINDOWS.bat`, puis sur `START_WINDOWS.bat`.
**Linux** : `./INSTALL_LINUX.sh`, puis `./START_LINUX.sh`.

Ouvrez http://127.0.0.1:5000. La base est créée au premier lancement. Internet n'est nécessaire que pour l'installation.

### Comptes de démonstration

| Rôle | Email |
|---|---|
| Administrateur | admin@cims.tn |
| Employés | fatima@cims.tn, ali@cims.tn, leila@cims.tn |

Mot de passe : `admin123`. Ces comptes et leurs données fictives n'existent qu'en développement ; ils sont refusés en production.

## Ce que fait l'application

| Employé | Administrateur |
|---|---|
| Pointer arrivée, pauses et départ | Suivre la journée et les pauses en direct |
| Consulter ses heures et son calendrier | Gérer, importer et exporter les employés |
| Justifier une absence | Comparer application et terminal, corriger avec motif |
| Retrouver ses rapports PDF | Signer les rapports d'absence et de congé |
| Demander une sortie ou un congé | Décider des demandes et des justificatifs |
| Gérer son profil, sa photo, sa bannière, ses emails | Départements, horaires, jours fériés |
| Recevoir des notifications | Rapports, audit, emails, sauvegardes |

## Activer les emails

L'inscription et le mot de passe oublié envoient un code par email. Enregistrez une fois le compte expéditeur, puis redémarrez :

```bat
venv\Scripts\python app.py configurer-email
```

Détails : [EMAIL_CONFIG.md](EMAIL_CONFIG.md).

## Documentation

- [Installation](INSTALLATION_GUIDE.md) · [Emails](EMAIL_CONFIG.md) · [Présentation technique](PROJECT_SUMMARY.md)
- [Guide administrateur](docs/GUIDE_ADMINISTRATEUR.md) · [Guide employé](docs/GUIDE_EMPLOYE.md)
- [Terminaux biométriques](docs/BIOMETRIE.md) · [Signature et documents](docs/SIGNATURE.md) · [Rapport V3](docs/RAPPORT_V3.md)
- [Sécurité](docs/SECURITE.md) · [Sauvegardes](docs/SAUVEGARDES.md)
- [Modèle de données](docs/MODELE_DONNEES.md) · [Routes](docs/ROUTES.md) · [Captures](docs/CAPTURES.md)
- [Résultats des tests](TEST_REPORT.md) · [Changements](CHANGELOG.md)
