# Sécurité

| Risque | Protection |
|---|---|
| Vol de mot de passe | Empreintes scrypt ; 10 caractères avec minuscule, majuscule, chiffre et caractère spécial |
| Essais répétés | Compte bloqué 15 minutes après 5 échecs ; limitation par adresse |
| Accès interdit | Rôle contrôlé par le serveur sur chaque route ; un employé n'atteint que ses propres lignes |
| CSRF | Jeton exigé pour toute action, appels JavaScript compris ; aucune action par simple lien |
| XSS | Échappement automatique ; politique de contenu qui interdit tout script extérieur ou en ligne |
| Injection SQL | Requêtes paramétrées par SQLAlchemy ; colonnes de tri choisies dans une liste |
| Fichiers piégés | Type vérifié d'après le contenu, 5 Mo au maximum, nom aléatoire, stockage hors du dossier public, photos réécrites |
| Formules dans les exports | Cellules neutralisées dans Excel et CSV |
| Codes par email | Six chiffres, 10 minutes, usage unique, 5 essais, 10 codes par heure ; seule l'empreinte est conservée |
| Compte volé | Code à la connexion, obligatoire pour les administrateurs dès que l'envoi fonctionne ; alerte par email |
| Recherche de comptes | « Mot de passe oublié » répond de la même façon que le compte existe ou non |
| Liens d'invitation | Usage unique, durée limitée, seule l'empreinte est conservée |
| Sessions | Cookies HttpOnly et SameSite ; fermées après un changement de mot de passe, de rôle, de statut ou une restauration |
| Administrateur trop puissant | Droits par rubrique, contrôlés par le serveur ; nul ne modifie ses propres droits |
| Fausse déclaration | Pointages d'origine conservés, corrections historisées, heure du serveur |
| Biométrie | Aucune empreinte reçue ; identifiants associés seulement après accord |
| Document falsifié | Empreinte SHA-256, sceau cryptographique, page de vérification ; un fichier modifié n'est plus servi |
| Fuite par les journaux | Aucun mot de passe, code, jeton ou explication d'absence dans l'audit |

## À votre charge
- Utiliser HTTPS en production et protéger l'accès au serveur.
- Les sauvegardes et le dossier `private_uploads` ne sont pas chiffrés : limitez leurs droits d'accès.
- Ne partagez jamais `.env` ni `instance/`, qui contient la clé du sceau.
- La biométrie est soumise à la loi : voir [BIOMETRIE.md](BIOMETRIE.md).
- Il n'y a pas d'analyse antivirus des justificatifs.
- L'inscription est ouverte à toute personne ayant une adresse email valide. Aucun compte n'est actif sans votre accord. Vous pouvez aussi la fermer dans **Paramètres → Général**.
