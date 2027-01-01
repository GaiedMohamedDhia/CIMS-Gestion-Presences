<div align="center">

<img src="static/images/logo-cims.png" alt="Logo CIMS" width="180">

# CIMS — Gestion intelligente des présences

**Centre Informatique du Ministère de la Santé**

![Version](https://img.shields.io/badge/Version-3.0-blue)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB)
![Flask](https://img.shields.io/badge/Flask-Backend-black)
![SQLite](https://img.shields.io/badge/SQLite-Database-003B57)
![Tests](https://img.shields.io/badge/Tests-260%20réussis-success)

Application web moderne de gestion des présences, des absences, des congés et des activités professionnelles.

</div>

---

## Présentation

CIMS — Gestion intelligente des présences est une application web centralisée permettant de digitaliser et de simplifier la gestion quotidienne des employés.

Elle propose deux espaces sécurisés et indépendants : un espace administrateur et un espace employé.

L'application utilise Python, Flask et SQLite, sans nécessiter de serveur MySQL ni de service cloud obligatoire.

## Fonctionnalités principales

### Espace administrateur

- Tableau de bord avec statistiques dynamiques.
- Gestion complète des employés.
- Gestion indépendante des administrateurs.
- Validation et refus des nouveaux comptes.
- Gestion des départements.
- Pointage individuel et collectif.
- Vérification des présences.
- Comparaison des pointages applicatifs et biométriques.
- Gestion des absences et des justificatifs.
- Gestion des retards.
- Suivi des pauses en temps réel.
- Gestion des congés et autorisations de sortie.
- Génération de rapports PDF.
- Signature des documents administratifs.
- Exportation Excel et CSV.
- Gestion des notifications et des emails.
- Journal d'audit.
- Sauvegarde et restauration de la base de données.

### Espace employé

- Tableau de bord personnalisé.
- Profil professionnel avec avatar et bannière.
- Pointage d'arrivée et de départ.
- Gestion des pauses avec motif et chronomètre.
- Consultation des présences et des retards.
- Justification des absences.
- Demande de congé.
- Demande d'autorisation de sortie.
- Calendrier personnel.
- Consultation des décisions administratives.
- Téléchargement des rapports PDF.
- Notifications et emails automatiques.
- Modification du profil et du mot de passe.

## Authentification et sécurité

L'application intègre un système d'authentification sécurisé :

- Vérification de l'adresse email par code OTP à six chiffres.
- Activation obligatoire des nouveaux comptes par l'administrateur.
- Acceptation ou refus des demandes d'inscription.
- Notification automatique des décisions.
- Récupération du mot de passe par email.
- Hachage sécurisé des mots de passe.
- Protection CSRF.
- Contrôle d'accès par rôle.
- Protection des fichiers confidentiels.
- Journalisation des opérations sensibles.

Les identifiants et mots de passe réels sont confidentiels et ne sont pas publiés dans ce dépôt.

Les comptes de démonstration sont exclusivement réservés à l'environnement de développement.

## Gestion intelligente du pointage

L'application permet de comparer deux sources de pointage :

1. Pointage effectué dans l'application.
2. Pointage effectué sur un terminal biométrique compatible.

Les anomalies peuvent être examinées et corrigées par un administrateur avec un motif obligatoire.

### Horaires de travail

| Période | Heure normale d'arrivée |
|---|---|
| Horaire normal | 08h30 |
| Ramadan | 09h00 |

Les retards sont calculés automatiquement selon les horaires configurés.

Les employés bénéficiant d'un congé approuvé sont exclus du calcul des absences pendant la période concernée.

## Gestion des absences et des congés

Chaque absence peut faire l'objet d'une justification et d'une décision administrative.

Le système permet :

- La déclaration des absences.
- L'envoi de justificatifs.
- La validation ou le refus des justificatifs.
- La gestion des demandes de congé.
- La notification automatique des employés.
- La génération de rapports administratifs.
- La conservation de l'historique des décisions.

## Rapports et signatures

L'application permet de générer des documents professionnels comprenant :

- Le logo CIMS.
- Les informations de l'employé.
- La décision administrative.
- Le motif de la décision.
- La signature de l'administrateur.
- Une référence unique.
- Un QR Code de vérification.

Les documents peuvent être protégés par une signature numérique utilisant un certificat auto-signé.

L'utilisation d'un certificat officiellement reconnu nécessite une autorité de certification externe.

## Technologies utilisées

| Technologie | Utilisation |
|---|---|
| Python | Développement backend |
| Flask | Framework web |
| SQLite | Base de données |
| SQLAlchemy | Gestion des données |
| Flask-Migrate | Migrations |
| Flask-Login | Authentification |
| Flask-Mail | Envoi des emails |
| Flask-WTF | Sécurité des formulaires |
| HTML5 | Structure des interfaces |
| CSS3 | Design personnalisé |
| JavaScript | Interactions dynamiques |
| Bootstrap | Interface responsive |
| Chart.js | Graphiques et statistiques |
| FullCalendar | Calendriers |
| Pillow | Traitement des images |
| ReportLab | Génération PDF |
| OpenPyXL | Export Excel |
| pyHanko | Signature numérique |
| Pytest | Tests automatisés |
| Playwright | Tests navigateur |

## Architecture du projet

```text
CIMS-Gestion-Presences/
│
├── app.py
├── config.py
├── requirements.txt
├── .env.example
├── .gitignore
│
├── cims/
│   ├── admin/
│   ├── auth/
│   ├── employee/
│   ├── api/
│   ├── models/
│   ├── services/
│   └── utils/
│
├── templates/
│   ├── admin/
│   ├── auth/
│   ├── employee/
│   ├── emails/
│   └── errors/
│
├── static/
│   ├── css/
│   ├── js/
│   ├── images/
│   └── vendor/
│
├── migrations/
├── scripts/
├── tests/
├── docs/
└── README.md
```

## Installation

### Prérequis

- Python 3.11 ou supérieur.
- Git.
- pip.



### Installation sous Windows

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### Installation sous Linux ou macOS

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
```

### Lancer l'application

```bash
python app.py
```

Ouvrir ensuite :

http://127.0.0.1:5000




#
## Interface utilisateur

- Design moderne et professionnel.
- Identité visuelle CIMS.
- Interface entièrement en français.
- Mode clair et mode sombre.
- Navigation responsive.
- Profils personnalisables.
- Graphiques interactifs.
- Notifications dynamiques.
- Compatibilité ordinateur, tablette et smartphone.

## Tests et validation

| Type de vérification | Résultat annoncé |
|---|---|
| Tests automatiques | 235/235 |
| Tests navigateur | 25/25 |
| Total | 260/260 |

Les tests couvrent notamment l'authentification, les permissions, les présences, les absences, les congés, les pauses, les rapports et la sécurité.

Pour exécuter les tests :

```bash
python -m pytest -v
```



## Confidentialité

Pour protéger les utilisateurs, les éléments suivants sont exclus du repository :

- Identifiants et mots de passe.
- Configuration SMTP privée.
- Base de données personnelle.
- Documents confidentiels.
- Justificatifs des employés.
- Signatures manuscrites privées.
- Certificats et clés privées.
- Sauvegardes contenant des données personnelles.

## Limitations actuelles

- Le pointage biométrique a été testé en simulation. Son utilisation réelle nécessite un terminal compatible.
- La signature numérique utilise actuellement un certificat auto-signé.
- Une connexion Internet est nécessaire pour l'envoi des emails.
- Le déploiement en production nécessite une configuration sécurisée et un stockage persistant.

## Auteur

**Mohamed Dhia Gaied**

Développement et conception de l'application CIMS — Gestion intelligente des présences.

GitHub : [GaiedMohamedDhia](https://github.com/GaiedMohamedDhia)

---

<div align="center">

**CIMS — Informatique, innovation et santé numérique**

Projet de digitalisation de la gestion des présences.

2026

</div>