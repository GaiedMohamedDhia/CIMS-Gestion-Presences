# Rapport de la version 3

Résultats chiffrés et détail de chaque test : [TEST_REPORT.md](../TEST_REPORT.md), produit par `scripts/rapport_tests.py`.

## Fonctionnalités livrées

| Demande | Ce qui est en place | Où |
|---|---|---|
| Double pointage | Comparaison application et terminal, écart, une seule présence par jour, originaux conservés | Vérification |
| Contrôle par l'administrateur | Confirmer, refuser la déclaration, confirmer l'absence ; motif obligatoire, historique, audit | Vérification → Examiner |
| Terminaux | ZKTeco (SDK officiel), import de fichiers, test de connexion, synchronisation automatique et manuelle, association, erreurs | Terminaux |
| Simulateur | Signalé partout, refusé en production, panne simulable | Terminaux |
| Pointage collectif | « Marquer présent » sans motif, « Marquer absent » avec motif, bilan nominatif | Pointage collectif |
| Absence à justifier | Email, notification, délai réglable, bouton « Justifier mon absence », pièce jointe, décision motivée, réouverture | Absences |
| Rapport individuel | Un PDF par absence confirmée : horaires, pointages, anomalie, justification, décision, signature, QR code | Absences, Documents |
| Congés | PDF pour chaque accord ou refus, joint à l'email ; motif obligatoire en cas de refus | Congés, Documents |
| Exclusion des congés | Pas d'absence, pas de saisie individuelle ou collective pendant un congé approuvé | Partout |
| Retards | 08h30 en mode normal, 09h00 pendant le Ramadan, tolérance 0, réglables | Paramètres → Horaires |
| Pauses | Six motifs, chronomètre, une seule à la fois, suivi en direct, pauses rémunérées ou déduites | Tableau de bord, Pauses |
| Signature | Dessin ou PNG, cachet, aperçu, autorisation explicite, suppression | Ma signature |
| Séparation des comptes | Gestion des administrateurs et gestion des employés distinctes, droits par rubrique, compte suspendu | Administrateurs, Employés |
| Départements | « Tous les départements » dans chaque filtre, ajout, modification, archivage | Départements |
| Journal d'audit | Descriptions lisibles, filtres, détails, PDF, Excel, CSV | Journal d'audit |
| Rapports | Seize types, filtres, PDF, Excel, CSV | Rapports |

## Ce qui n'a pas changé

Les pages Connexion et Inscription, les codes par email, la configuration Gmail et le parcours d'activation. Le seul ajout est le message affiché à un compte suspendu.

## Choix à connaître

- **L'heure du terminal est retenue** quand les deux pointages existent.
- **Sans terminal**, chaque pointage reste « En attente de vérification ». Le double pointage se désactive dans Paramètres → Présences.
- **« RamadanSchedule »** est un horaire de travail marqué « Ramadan », dans la table des horaires existante. Les dates du Ramadan sont à saisir chaque année.
- **Le passage en V3** met une fois la tolérance de l'horaire par défaut à 0 minute. Les présences déjà enregistrées ne sont pas recalculées.
- **Suivi en direct** : la page interroge le serveur toutes les 15 secondes.

## Limites et vérifications restantes

- **Aucun terminal biométrique réel n'a été essayé.** La lecture ZKTeco a été testée avec un SDK imité. Le simulateur ne reconnaît aucune empreinte.
- **Le sceau numérique utilise un certificat créé par CIMS**, non délivré par une autorité. Ce n'est pas une signature électronique certifiée.
- **Le QR code** s'ouvre sur un téléphone seulement si `URL_PUBLIQUE` contient une adresse joignable.
- **Emails** : Gmail a accepté les quatre messages d'essai de la V3. Leur arrivée dans la boîte n'a pas été vérifiée par le programme.
- **WebAuthn** a été étudié et non retenu : voir [BIOMETRIE.md](BIOMETRIE.md).
