# Modèle de données

Base SQLite `instance/gestion_presences.db`. Clés étrangères activées à chaque connexion, contraintes d'unicité et index créés par la migration.

![Diagramme de classes](schemas/classes.png)

## user

Comptes de connexion (administrateurs et employés).

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| email | VARCHAR(150) | unique, index, obligatoire |
| password_hash | VARCHAR(255) | obligatoire |
| role | VARCHAR(12) | index, obligatoire |
| status | VARCHAR(12) | index, obligatoire |
| nom | VARCHAR(80) | index, obligatoire |
| prenom | VARCHAR(80) | obligatoire |
| genre | VARCHAR(10) | obligatoire |
| telephone | VARCHAR(25) | obligatoire |
| avatar | VARCHAR(60) |  |
| banniere | VARCHAR(60) |  |
| biographie | VARCHAR(500) | obligatoire |
| theme | VARCHAR(8) | obligatoire |
| emails_coupes | VARCHAR(120) | obligatoire |
| email_verified | BOOLEAN | obligatoire |
| double_facteur | BOOLEAN | obligatoire |
| suspendu | BOOLEAN | obligatoire |
| permissions | VARCHAR(120) | obligatoire |
| is_demo | BOOLEAN | obligatoire |
| session_version | INTEGER | obligatoire |
| failed_logins | INTEGER | obligatoire |
| locked_until | DATETIME |  |
| last_login | DATETIME |  |
| created_at | DATETIME | obligatoire |

## account_decision

Décisions des administrateurs sur les demandes de compte.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (cascade), index, obligatoire |
| admin_id | INTEGER | → `user.id` (set null) |
| admin_nom | VARCHAR(160) | obligatoire |
| decision | VARCHAR(10) | obligatoire |
| motif | VARCHAR(250) | obligatoire |
| created_at | DATETIME | obligatoire |

## employee_profile

Dossier professionnel, un par compte.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (cascade), unique, obligatoire |
| matricule | VARCHAR(20) | unique, obligatoire |
| department_id | INTEGER | → `department.id` (set null), index |
| schedule_id | INTEGER | → `work_schedule.id` (set null) |
| poste | VARCHAR(100) | obligatoire |
| date_embauche | DATE |  |
| solde_annuel | FLOAT | obligatoire |

## notification

Notifications internes.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (cascade), obligatoire |
| categorie | VARCHAR(20) | obligatoire |
| titre | VARCHAR(120) | obligatoire |
| message | VARCHAR(300) | obligatoire |
| lien | VARCHAR(200) | obligatoire |
| lu | BOOLEAN | obligatoire |
| created_at | DATETIME | obligatoire |

## activity_log

Journal d'audit.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (set null), index |
| acteur | VARCHAR(160) | obligatoire |
| action | VARCHAR(40) | index, obligatoire |
| detail | VARCHAR(400) | obligatoire |
| resultat | VARCHAR(10) | obligatoire |
| donnees | TEXT | obligatoire |
| ip | VARCHAR(45) | obligatoire |
| created_at | DATETIME | index, obligatoire |

## email_log

Emails envoyés, en échec ou en aperçu.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| destinataire | VARCHAR(150) | obligatoire |
| sujet | VARCHAR(200) | obligatoire |
| modele | VARCHAR(40) | obligatoire |
| statut | VARCHAR(12) | index, obligatoire |
| erreur | VARCHAR(300) | obligatoire |
| corps | TEXT | obligatoire |
| created_at | DATETIME | index, obligatoire |
| sent_at | DATETIME |  |
| document_id | INTEGER | → `signed_document.id` (set null) |

## otp_code

Empreintes des codes envoyés par email.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (cascade), obligatoire |
| motif | VARCHAR(20) | obligatoire |
| empreinte | VARCHAR(255) | obligatoire |
| essais | INTEGER | obligatoire |
| invalide | BOOLEAN | obligatoire |
| expire_le | DATETIME | obligatoire |
| consomme_le | DATETIME |  |
| created_at | DATETIME | obligatoire |

## password_reset_token

Empreintes des liens d’invitation.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (cascade), index, obligatoire |
| empreinte | VARCHAR(64) | unique, obligatoire |
| usage | VARCHAR(12) | obligatoire |
| expire_le | DATETIME | obligatoire |
| utilise_le | DATETIME |  |
| created_at | DATETIME | obligatoire |

## break

Pauses pointées, avec motif et durée.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (cascade), obligatoire |
| date | DATE | index, obligatoire |
| debut | DATETIME | obligatoire |
| fin | DATETIME |  |
| minutes | INTEGER | obligatoire |
| genre | VARCHAR(16) | obligatoire |
| motif | VARCHAR(200) | obligatoire |
| remuneree | BOOLEAN | obligatoire |
| statut | VARCHAR(12) | index, obligatoire |

## biometric_device

Terminaux de pointage. `cle_communication` est la clé réseau de l’appareil, pas une empreinte.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| nom | VARCHAR(80) | unique, obligatoire |
| genre | VARCHAR(12) | obligatoire |
| emplacement | VARCHAR(120) | obligatoire |
| adresse_ip | VARCHAR(45) | obligatoire |
| port | INTEGER | obligatoire |
| cle_communication | INTEGER | obligatoire |
| synchro_auto | BOOLEAN | obligatoire |
| actif | BOOLEAN | obligatoire |
| etat | VARCHAR(12) | obligatoire |
| numero_serie | VARCHAR(60) | obligatoire |
| derniere_erreur | VARCHAR(300) | obligatoire |
| dernier_essai | DATETIME |  |
| derniere_synchro | DATETIME |  |
| tampon | TEXT | obligatoire |
| created_at | DATETIME | obligatoire |

## biometric_credential

Identifiant de chaque employé dans un terminal, avec la date de son accord. Aucune empreinte.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (cascade), obligatoire |
| device_id | INTEGER | → `biometric_device.id` (cascade), obligatoire |
| identifiant | VARCHAR(40) | obligatoire |
| consentement_le | DATETIME | obligatoire |
| created_at | DATETIME | obligatoire |

## attendance_event

Pointages d’origine, application et terminal ; jamais modifiés.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (cascade), index |
| device_id | INTEGER | → `biometric_device.id` (set null), index |
| source | VARCHAR(12) | obligatoire |
| identifiant | VARCHAR(40) | obligatoire |
| instant | DATETIME | index, obligatoire |
| sens | VARCHAR(10) | obligatoire |
| cle | VARCHAR(120) | unique, obligatoire |
| created_at | DATETIME | obligatoire |

## attendance_check

Comparaison du jour et décision de l’administrateur.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (cascade), obligatoire |
| date | DATE | index, obligatoire |
| app_arrivee | DATETIME |  |
| app_depart | DATETIME |  |
| bio_arrivee | DATETIME |  |
| bio_depart | DATETIME |  |
| ecart_minutes | INTEGER |  |
| simule | BOOLEAN | obligatoire |
| statut | VARCHAR(24) | index, obligatoire |
| note | VARCHAR(300) | obligatoire |
| motif | VARCHAR(300) | obligatoire |
| commentaire | VARCHAR(500) | obligatoire |
| decide_par_id | INTEGER | → `user.id` (set null) |
| decide_le | DATETIME |  |
| a_revoir | BOOLEAN | obligatoire |

## attendance_correction

Historique des corrections.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (cascade), index, obligatoire |
| date | DATE | index, obligatoire |
| geste | VARCHAR(60) | obligatoire |
| avant | VARCHAR(200) | obligatoire |
| apres | VARCHAR(200) | obligatoire |
| motif | VARCHAR(300) | obligatoire |
| auteur_id | INTEGER | → `user.id` (set null) |
| auteur | VARCHAR(160) | obligatoire |
| created_at | DATETIME | obligatoire |

## admin_signature

Signature visuelle et cachet d’un administrateur.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (cascade), unique, obligatoire |
| nom | VARCHAR(120) | obligatoire |
| fonction | VARCHAR(120) | obligatoire |
| fichier | VARCHAR(60) |  |
| cachet | VARCHAR(60) |  |
| autorisee_le | DATETIME |  |
| modifiee_le | DATETIME | obligatoire |

## signed_document

Documents PDF produits, avec leur empreinte.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| reference | VARCHAR(40) | unique, obligatoire |
| jeton | VARCHAR(40) | unique, obligatoire |
| genre | VARCHAR(12) | index, obligatoire |
| titre | VARCHAR(160) | obligatoire |
| user_id | INTEGER | → `user.id` (set null), index |
| objet_id | INTEGER | index |
| fichier | VARCHAR(60) | obligatoire |
| empreinte | VARCHAR(64) | index, obligatoire |
| signataire_id | INTEGER | → `user.id` (set null) |
| signataire_nom | VARCHAR(120) | obligatoire |
| signataire_fonction | VARCHAR(120) | obligatoire |
| signe | BOOLEAN | obligatoire |
| certificat | VARCHAR(64) | obligatoire |
| remplace | BOOLEAN | obligatoire |
| created_at | DATETIME | index, obligatoire |

## leave_decision

Décisions sur les congés.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| leave_id | INTEGER | → `leave_request.id` (cascade), index, obligatoire |
| admin_id | INTEGER | → `user.id` (set null) |
| admin_nom | VARCHAR(160) | obligatoire |
| decision | VARCHAR(12) | obligatoire |
| motif | VARCHAR(500) | obligatoire |
| document_id | INTEGER | → `signed_document.id` (set null) |
| created_at | DATETIME | obligatoire |

## application_settings

Paramètres de l'application.

| Colonne | Type | Contraintes |
|---|---|---|
| cle | VARCHAR(60) | clé primaire |
| valeur | TEXT | obligatoire |
| modifie_le | DATETIME |  |

## work_schedule

Horaires, dont les horaires spéciaux datés (Ramadan).

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| nom | VARCHAR(80) | unique, obligatoire |
| heure_debut | TIME | obligatoire |
| heure_fin | TIME | obligatoire |
| pause_debut | TIME |  |
| pause_minutes | INTEGER | obligatoire |
| tolerance_minutes | INTEGER | obligatoire |
| jours | VARCHAR(20) | obligatoire |
| special | BOOLEAN | obligatoire |
| ramadan | BOOLEAN | obligatoire |
| date_debut | DATE |  |
| date_fin | DATE |  |
| par_defaut | BOOLEAN | obligatoire |
| archive | BOOLEAN | obligatoire |

## department

Départements ; archivés plutôt que supprimés.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| nom | VARCHAR(100) | unique, obligatoire |
| code | VARCHAR(12) | unique, obligatoire |
| description | VARCHAR(255) |  |
| schedule_id | INTEGER | → `work_schedule.id` (set null) |
| archive | BOOLEAN | obligatoire |

## holiday

Jours fériés, annuels ou à date unique.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| date | DATE | unique, obligatoire |
| nom | VARCHAR(100) | obligatoire |
| annuel | BOOLEAN | obligatoire |

## leave_type

Types de congé.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| nom | VARCHAR(80) | unique, obligatoire |
| deductible | BOOLEAN | obligatoire |
| justificatif_requis | BOOLEAN | obligatoire |
| archive | BOOLEAN | obligatoire |

## attendance

Une ligne par employé et par jour (unicité garantie par la base).

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (cascade), obligatoire |
| date | DATE | index, obligatoire |
| check_in | DATETIME | obligatoire |
| check_out | DATETIME |  |
| pause_minutes | INTEGER | obligatoire |
| pause_debut | DATETIME |  |
| teletravail | BOOLEAN | obligatoire |
| statut | VARCHAR(16) | index, obligatoire |
| retard_minutes | INTEGER | obligatoire |
| anticipe_minutes | INTEGER | obligatoire |
| travail_minutes | INTEGER | obligatoire |
| supp_minutes | INTEGER | obligatoire |
| source | VARCHAR(12) | obligatoire |
| motif | VARCHAR(255) | obligatoire |
| created_at | DATETIME | obligatoire |

## absence

Une absence par employé et par jour, avec son justificatif.

| Colonne | Type | Contraintes |
|---|---|---|
| id | INTEGER | clé primaire |
| user_id | INTEGER | → `user.id` (cascade), obligatoire |
| date | DATE | index, obligatoire |
| motif | VARCHAR(255) | obligatoire |
| statut | VARCHAR(16) | index, obligatoire |
| source | VARCHAR(12) | obligatoire |
| explication | VARCHAR(500) | obligatoire |
| fichier | VARCHAR(60) |  |
| fichier_nom | VARCHAR(120) |  |
| commentaire_admin | VARCHAR(500) | obligatoire |
| decide_par_id | INTEGER | → `user.id` (set null) |
| decide_le | DATETIME |  |
| rappel_le | DATETIME |  |
| commentaire_employe | VARCHAR(500) | obligatoire |
| limite_justification | DATE |  |
| justifie_le | DATETIME |  |
| anomalie | VARCHAR(300) | obligatoire |
| confirmee_le | DATETIME |  |
| confirmee_par_id | INTEGER | → `user.id` (set null) |
| created_at | DATETIME | obligatoire |

## authorization

Demandes d'autorisation de sortie.

| Colonne | Type | Contraintes |
|---|---|---|
| user_id | INTEGER | → `user.id` (cascade), index, obligatoire |
| decide_par_id | INTEGER | → `user.id` (set null) |
| date | DATE | index, obligatoire |
| heure_debut | TIME | obligatoire |
| heure_fin | TIME | obligatoire |
| id | INTEGER | clé primaire |
| motif | VARCHAR(500) | obligatoire |
| fichier | VARCHAR(60) |  |
| fichier_nom | VARCHAR(120) |  |
| statut | VARCHAR(12) | index, obligatoire |
| commentaire_admin | VARCHAR(500) | obligatoire |
| decide_le | DATETIME |  |
| created_at | DATETIME | obligatoire |

## leave_request

Demandes de congé.

| Colonne | Type | Contraintes |
|---|---|---|
| user_id | INTEGER | → `user.id` (cascade), index, obligatoire |
| decide_par_id | INTEGER | → `user.id` (set null) |
| type_id | INTEGER | → `leave_type.id` (restrict), obligatoire |
| date_debut | DATE | index, obligatoire |
| date_fin | DATE | obligatoire |
| jours | INTEGER | obligatoire |
| id | INTEGER | clé primaire |
| motif | VARCHAR(500) | obligatoire |
| fichier | VARCHAR(60) |  |
| fichier_nom | VARCHAR(120) |  |
| statut | VARCHAR(12) | index, obligatoire |
| commentaire_admin | VARCHAR(500) | obligatoire |
| decide_le | DATETIME |  |
| created_at | DATETIME | obligatoire |
