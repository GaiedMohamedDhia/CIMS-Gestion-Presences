# Emails

L'application envoie de vrais emails par un compte Gmail ou un serveur SMTP, comme PixelDesk. Ce compte sert **uniquement d'expéditeur** : chaque code part vers l'adresse de la personne concernée.

## Configurer l'envoi

**Reprendre le compte de PixelDesk** (chemin du dossier ou de son `.env`) :

```bat
venv\Scripts\python app.py configurer-email "C:\chemin\vers\PixelDesk"
```

**Ou saisir un compte Gmail** :

```bat
venv\Scripts\python app.py configurer-email
```

Il faut un *mot de passe d'application* de 16 caractères : https://myaccount.google.com/apppasswords. La saisie est masquée. Le compte est vérifié avant d'être enregistré dans `.env`, et nulle part ailleurs.

**Redémarrez ensuite l'application**, puis testez :

```bat
venv\Scripts\python app.py tester-email votre.adresse@exemple.tn
```

Pour un autre serveur, remplissez `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS`, `MAIL_USERNAME` et `MAIL_PASSWORD` dans `.env`. Pour des liens utilisables depuis d'autres postes, renseignez `URL_PUBLIQUE`.

## Codes

| Réglage | Valeur initiale |
|---|---|
| `OTP_VALIDITE_SECONDES` | 600 |
| `OTP_ESSAIS_MAX` | 5 |
| `OTP_DELAI_RENVOI_SECONDES` | 60 |
| `OTP_LIMITE_HORAIRE` | 10 par compte |

## Si un email ne part pas

- La page du code affiche « Aucun code envoyé » et la cause : configuration absente, identifiants refusés, serveur injoignable… Corrigez-la, puis **Renvoyer le code**.
- **Administration → Emails** garde le résultat de chaque envoi. « Envoyé » signifie que le serveur a accepté le message ; vérifiez aussi les indésirables.
- Un code réellement envoyé n'est jamais conservé dans ce journal.
- Une panne ne bloque ni le pointage ni les demandes.
- Un administrateur bloqué parce que l'envoi est en panne peut vider `MAIL_SERVER` dans `.env` et redémarrer : le code à la connexion n'est alors plus exigé pour lui, sauf s'il l'a activé lui-même.

## Comptes de démonstration et mode de test

Rien n'est envoyé aux comptes de démonstration ni aux domaines fictifs (`example.com`, `.test`…) : leurs emails restent en « Aperçu (non envoyé) ».

`MAIL_MODE_APERCU=true` est un mode de test, signalé sur les pages de connexion : aucun email ne part et les codes se lisent dans **Administration → Emails**. Ne l'utilisez pas en service.

## Emails envoyés

Code de vérification, code de connexion, code de récupération, alerte de sécurité, bienvenue, demande de compte, compte activé, compte refusé, absence, rappel de justification, décision sur une absence, une autorisation ou un congé, retard, message libre, rapport périodique. Les administrateurs reçoivent aussi les nouvelles demandes et les nouveaux comptes.

Chacun choisit ses catégories dans **Mon profil → Notifications**. Les emails de sécurité partent toujours.
