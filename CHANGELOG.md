# Changements

## 3.0.0

### Présences
- **Double pointage** : le pointage dans l'application et le passage au terminal sont comparés. L'heure du terminal fait foi, les pointages d'origine ne sont jamais modifiés et une seule présence est comptée par jour.
- **Vérification des présences** : confirmer, refuser une déclaration ou confirmer une absence, avec motif obligatoire et historique des corrections.
- **Terminaux biométriques** : ZKTeco par son SDK officiel, import des fichiers de l'appareil, simulateur clairement signalé et interdit en production. Aucune empreinte n'est reçue ni conservée.
- **Panne d'un terminal** : aucune absence automatique tant que ses pointages manquent.
- **Pauses** : motif obligatoire, chronomètre, suivi en direct chez l'administrateur, pauses déduites ou rémunérées selon le motif.
- **Retards** : après 08h30 en mode normal, après 09h00 pendant le Ramadan, réglables dans **Paramètres → Horaires**.
- **Pointage collectif** : boutons « Marquer présent » (sans motif) et « Marquer absent » (motif obligatoire), un rapport par absence.

### Dossiers et documents
- **Absences** : délai de justification réglable, bouton « Justifier mon absence », refus motivé, réouverture du dossier.
- **Rapports PDF individuels** pour chaque absence confirmée et chaque congé accepté ou refusé, joints à l'email de décision.
- **Signature** dessinée ou importée, cachet, autorisation explicite. Sans autorisation, le PDF porte « Document non signé ».
- **Sceau numérique** des PDF signés et page publique de vérification par QR code.

### Administration
- Administrateurs et employés gérés séparément ; droits par rubrique ; compte « Suspendu ».
- Filtre « Tous les départements » partout, dix départements proposés dans la démonstration.
- Journal d'audit : descriptions lisibles, filtres, fenêtre de détails, export PDF, Excel et CSV.
- Nouveaux rapports : pauses, congés acceptés, congés refusés, journal d'audit.

### Démarrage
- Le composant du sceau numérique est chargé en arrière-plan : la page « Ma signature » et le premier PDF signé répondent sans attente.

### Base
- Neuf tables ajoutées et quelques colonnes. Aucune donnée supprimée, présences passées non recalculées. La tolérance de l'horaire par défaut passe à 0 minute, une seule fois.

## 2.2.1

- **Erreur 500 dans l'espace administrateur** : une ancienne fenêtre CIMS restée ouverte répondait à la place de la nouvelle version, avec les nouvelles pages (`BuildError: admin.activations`). Le port est maintenant réservé : un second serveur refuse de démarrer et l'explique.
- Les pages sont lues au démarrage : une mise à jour des fichiers n'affecte plus un serveur déjà lancé.
- Les erreurs sont conservées dans `instance/journal/cims.log`.

## 2.2.0

- **Connexion et inscription** : retour au design d'origine (avant la 2.1.0), avec son logo, son illustration et ses animations. Codes par email et envoi Gmail inchangés.
- **Activation obligatoire** : après le code reçu par email, le compte attend la décision d'un administrateur. L'ancien réglage qui permettait l'activation automatique est retiré.
- Rubrique **Demandes d'activation** : compteur dans le menu, consultation du profil, acceptation, refus avec motif obligatoire.
- L'administrateur est prévenu par la cloche, le tableau de bord et un email avec un lien direct. La personne reçoit la décision par email.
- Page d'attente : photo, avancement, statut actualisé toutes les 8 secondes.
- Chaque décision est conservée (administrateur, date, motif) et inscrite au journal d'audit.
- Les codes par email sont valables 10 minutes au lieu de 5.
- Base : une table ajoutée, `account_decision`. Les comptes existants ne sont pas modifiés.

## 2.1.0

### Inscription, connexion et emails, repris de PixelDesk
- L'adresse est vérifiée par un **code à six chiffres** envoyé par email (5 minutes, 5 essais, renvoi après 60 secondes). Il remplace le lien.
- Le compte est actif et la session ouverte dès que le code est validé. L'approbation par un administrateur reste possible : **Paramètres → Général**.
- Une inscription interrompue reprend à la connexion suivante.
- Mot de passe oublié par code, avec la même réponse que le compte existe ou non.
- Code à la connexion : au choix pour un employé, obligatoire pour un administrateur dès que l'envoi fonctionne.
- `python app.py configurer-email` enregistre le compte Gmail ou reprend celui de PixelDesk ; `tester-email` envoie un vrai essai.
- Un email non parti est annoncé avec sa cause. Aucun message ne part vers un compte de démonstration.
- Alerte par email après un changement de mot de passe ou de réglage de sécurité.
- Pages d'accès, jauge de robustesse et messages au format PixelDesk ; bannière et présentation dans le profil.

### Corrigé
- Sur petit téléphone, le bouton « Pointer mon départ » sortait de l'écran pendant une pause.
- Le certificat du serveur d'email est maintenant contrôlé.

## 2.0.0

### Remplacé
- MySQL par SQLite, créé automatiquement. Reprise possible avec `scripts/migrer_mysql.py`.
- Interface entièrement refaite avec le logo CIMS fourni, mode sombre et affichage sur téléphone.
- Suppression d'un employé par un archivage qui conserve son historique.

### Corrigé dans la version d'origine
- Le code et le script SQL n'utilisaient pas le même nom de base.
- Le champ `prenom` était utilisé sans exister dans la base ; l'inscription échouait toujours.
- Les comptes de test avaient des mots de passe inutilisables : personne ne pouvait se connecter.
- N'importe qui pouvait s'inscrire comme administrateur.
- La page de profil et l'ajout d'avatar n'avaient pas de route.
- Aucune protection CSRF, injection HTML possible dans le pointage collectif, clé secrète écrite dans le code, mode debug ouvert à tout le réseau, erreurs internes affichées.
- Déconnexion par simple lien ; compteur d'absences pouvant diverger ; présence et absence possibles le même jour.

### Conservé
- Pointage collectif, avec sélection, présences et absences ; il exige désormais un motif pour les présences.
- Saisie individuelle, autorisations de sortie, compteur d'absences, espaces administrateur et employé.

### Ajouté
- Départ, pauses, retards, heures supplémentaires, télétravail, corrections tracées, détection des absences.
- Congés avec solde, justificatifs, horaires, jours fériés, départements, calendriers.
- Notifications, 16 modèles d'emails, 10 rapports en PDF, Excel, CSV et impression.
- Import et export d'employés, journal d'audit, paramètres, sauvegarde et restauration.
- Tests automatiques et essais dans un navigateur.
