# Signature et documents

## Deux protections différentes

- **Signature visuelle** : l'image de votre signature, pour l'usage interne. Seule, elle ne prouve ni l'identité ni l'intégrité.
- **Sceau numérique** : une signature cryptographique placée dans le PDF. Elle révèle toute modification du fichier.

Au départ, CIMS crée lui-même le certificat du sceau. **Aucune autorité de certification ne le garantit** : un lecteur PDF l'affiche comme non reconnu, et il n'a pas la valeur d'une signature électronique certifiée. Si l'établissement possède un certificat `.p12`, indiquez-le dans `.env` avec `SIGNATURE_P12` et `SIGNATURE_P12_MOT_DE_PASSE`, puis redémarrez.

## Signer

**Ma signature** : nom, fonction, dessin ou image PNG, cachet facultatif. Cochez l'autorisation, sinon les PDF portent « Document non signé ». Un document non signé peut l'être plus tard depuis **Documents**.

## Vérifier

Le QR code ouvre une page publique : référence, date, signataire. Elle ne montre ni le nom de l'employé ni le motif. Déposez-y le PDF pour savoir s'il est identique à l'original.

Le QR code utilise `URL_PUBLIQUE`. Avec l'adresse locale `127.0.0.1`, il ne s'ouvre que sur cet ordinateur.

## Conserver

`instance/cles/` contient la clé du sceau, protégée par `SECRET_KEY`. Elle n'est pas dans les sauvegardes : copiez-la à part. Sans elle, CIMS crée un nouveau certificat ; les anciens PDF restent valables.
