# Sauvegarde et restauration

![Sauvegardes](captures/15_parametres.png)

**Paramètres → Sauvegardes → Créer une sauvegarde** produit dans `backups/` un ZIP contenant la base, les photos, les justificatifs, les signatures et les documents PDF. La clé du sceau (`instance/cles/`) n'y figure pas : copiez-la à part. La copie reste cohérente même si quelqu'un pointe au même moment. Il n'y a pas de sauvegarde programmée : pensez à en créer une régulièrement et à la copier ailleurs.

## Restaurer
1. Choisissez une sauvegarde de la liste ou un fichier.
2. Saisissez `RESTAURER` et votre mot de passe.
3. L'application contrôle l'archive, enregistre d'abord l'état actuel (`…_avant-restauration.zip`), puis remplace la base.
4. Tout le monde doit se reconnecter.

Une archive endommagée, étrangère à l'application ou sans administrateur actif est refusée sans rien modifier. Une sauvegarde plus ancienne reçoit les migrations manquantes.

## Sans accès à l'application
Arrêtez-la, puis extrayez `gestion_presences.db` dans `instance/` et le contenu de `fichiers/` dans `private_uploads/`.
