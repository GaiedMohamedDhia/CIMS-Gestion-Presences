# Guide administrateur

![Tableau de bord](captures/02_tableau_de_bord_admin.png)

## Chaque jour
- **Tableau de bord** : situation du jour, demandes en attente, graphiques. Changez la période ou le département dans la barre de filtres.
- **Présences** : tableau du jour ou calendrier. Le crayon corrige une présence ; le motif est obligatoire, conservé dans l'audit et l'employé est prévenu.
- **Vérification** : l'heure de l'application et celle du terminal, côte à côte. **Examiner** permet de confirmer la présence, de refuser la déclaration ou de confirmer l'absence. Le motif est obligatoire et les pointages d'origine restent visibles.
- **Pointage collectif** : cochez les personnes, puis **Marquer présent** (sans motif) ou **Marquer absent** (motif obligatoire). Chaque absence reçoit son rapport. Les personnes en congé approuvé sont exclues.
- **Pauses** : qui est en pause, depuis quand et pourquoi, actualisé toutes les 15 secondes.

![Pointage collectif](captures/07_pointage_collectif.png)

## Demandes
- **Absences** : examinez l'explication et le justificatif, puis acceptez ou refusez avec un motif. L'employé reçoit la décision et le rapport PDF par email. Un dossier refusé ou hors délai peut être rouvert. Une absence saisie par erreur s'annule avec un motif.
- **Autorisations** et **Congés** : un refus demande un motif. Chaque décision de congé crée un rapport PDF, joint à l'email. L'application contrôle le solde et les chevauchements.

## Administrateurs
Les administrateurs ont leur propre page et ne figurent ni dans le pointage, ni dans les absences, ni dans les statistiques. Vous pouvez limiter leurs droits à certaines rubriques, mais pas modifier les vôtres.

## Employés
- **Ajouter** : sans mot de passe, la personne reçoit un lien valable 72 heures pour le choisir.
- **Importer** : téléchargez le modèle CSV ou Excel, remplissez-le, vérifiez l'aperçu, confirmez. Les lignes en erreur ne sont pas créées.
- **Suspendre** ou **désactiver** bloque la connexion ; **Archiver** retire aussi la personne des listes, sans effacer son historique.
- **Demandes d'activation** : chaque personne inscrite apparaît ici dès qu'elle a validé le code reçu par email. Consultez son profil, puis acceptez ou refusez ; un refus exige un motif, qui lui est envoyé. Le compteur du menu, la cloche, le tableau de bord et un email vous préviennent. Aucun compte créé par inscription n'est actif sans votre accord.
- Un compte de démonstration ne reçoit aucun email. Si votre adresse n'est pas celle d'un administrateur réel, indiquez-la dans **Paramètres → Général → Adresse prévenue des demandes de compte**.
- Une demande refusée par erreur peut être acceptée depuis l'onglet **Refusées**.
- Votre propre connexion demande un code par email dès que l'envoi est configuré.

## Organisation
Départements, horaires, jours fériés et types de congé. Une modification d'horaire ne change pas les journées déjà calculées.

**Paramètres → Horaires** règle l'heure d'arrivée et la tolérance du mode normal (08h30) et du mode Ramadan (09h00). En mode automatique, l'horaire du Ramadan s'applique entre les deux dates saisies ; elles sont à mettre à jour chaque année.

Terminaux : voir [BIOMETRIE.md](BIOMETRIE.md).

## Rapports
Seize rapports, à l'écran, imprimés ou exportés en PDF, Excel et CSV. Les motifs personnels et les justificatifs n'y figurent pas.

Signature et documents : voir [SIGNATURE.md](SIGNATURE.md).

## Système
**Emails** montre chaque message et son état. **Journal d'audit** montre qui a fait quoi, avec des filtres, le détail de chaque action et trois formats d'export. **Paramètres** règle les absences automatiques, les congés annuels, les pauses rémunérées, les emails et les sauvegardes.
