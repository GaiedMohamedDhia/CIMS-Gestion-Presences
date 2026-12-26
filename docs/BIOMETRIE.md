# Pointage biométrique

CIMS ne reçoit que trois informations : l'identifiant de la personne dans l'appareil, la date et l'heure du passage, et le sens s'il est connu. **Les empreintes restent dans l'appareil.**

## Ce qui est prêt et ce qui a été essayé

| Moyen | État |
|---|---|
| Terminal ZKTeco relié au réseau (SDK officiel) | Programmé. Essayé avec un SDK imité, **jamais avec un appareil réel** |
| Fichier exporté par l'appareil (`attlog.dat`, TXT, CSV, Excel) | Programmé et essayé avec des fichiers fabriqués |
| Simulateur | Pour les essais seulement. Il ne reconnaît aucune empreinte et il est refusé en production |
| Lecteur d'empreinte de l'ordinateur ou du téléphone (WebAuthn) | Étudié, non retenu |

## Relier un terminal ZKTeco

Il faut un appareil compatible avec le « Standalone SDK » de ZKTeco, un poste Windows et une adresse IP du réseau local.

1. Demandez le SDK à ZKTeco ou à votre revendeur, puis enregistrez `zkemkeeper.dll` depuis une invite administrateur : `regsvr32 zkemkeeper.dll`. La version 32 ou 64 bits doit être celle de Python.
2. Enregistrez les personnes sur l'appareil et notez leur identifiant.
3. Dans CIMS : **Terminaux → Ajouter**, type ZKTeco, adresse IP, port 4370, clé de communication si l'appareil en demande une.
4. **Tester la connexion**, puis **Associer** chaque employé à son identifiant après avoir recueilli son accord.
5. **Synchroniser**. La lecture se répète ensuite automatiquement (10 minutes au départ).

Un autre fabricant ? Exportez les pointages de l'appareil et importez le fichier dans un terminal de type « Fichier ».

## Comparaison

| Situation | Statut |
|---|---|
| Les deux pointages concordent (écart de 15 minutes au plus, réglable) | Présence confirmée |
| Application seulement | En attente de vérification |
| Terminal seulement | Pointage biométrique uniquement |
| Écart important ou sortie sans entrée | Anomalie détectée |

Un passage manquant n'est pas une fraude : l'appareil a pu tomber en panne. L'administrateur décide, avec un motif. Tant qu'un terminal ne répond pas, aucune absence automatique n'est créée et les administrateurs sont prévenus une fois.

Sans terminal, chaque pointage reste « En attente de vérification ». Pour revenir au pointage par l'application seule, désactivez **Paramètres → Présences → Comparer l'application et le terminal**.

## Pourquoi pas WebAuthn

WebAuthn prouve qu'une personne a déverrouillé **son** appareil. Il ne distingue pas une empreinte d'un code PIN et ne prouve pas la présence sur place : un pointage serait possible depuis la maison. Il ne remplace donc pas un terminal à l'entrée. Il exige aussi HTTPS ou l'adresse `localhost`.

## Protection des données

La biométrie est une donnée sensible. Avant l'usage réel, vérifiez vos obligations auprès de l'autorité compétente (en Tunisie, l'INPDP), informez les employés, recueillez leur accord et gardez une solution sans biométrie : pointage dans l'application, puis confirmation par un administrateur.
