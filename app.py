"""Point d'entree : python app.py

Commandes d'administration :
  python app.py creer-admin                 cree un compte administrateur
  python app.py mot-de-passe email@...      remplace un mot de passe oublie
  python app.py configurer-email            enregistre le compte Gmail expediteur dans .env
  python app.py configurer-email chemin     reprend la configuration du fichier .env de PixelDesk
  python app.py tester-email email@...      envoie un vrai message d'essai
"""
import getpass
import socket
import sys

from cims import create_app
from cims.extensions import db
from cims.services.demarrage import demarrer_planificateur, initialiser_base, journal_fichier, precharger_gabarits

app = create_app()


def creer_admin():
    from cims.services.comptes import creer_utilisateur
    from cims.utils.validation import Invalide
    donnees = {"prenom": input("Prenom : "), "nom": input("Nom : "), "email": input("Email : "),
               "genre": input("Genre (Homme/Femme) : ")}
    mdp = getpass.getpass("Mot de passe : ")
    if mdp != getpass.getpass("Confirmation : "):
        sys.exit("Les deux mots de passe sont differents.")
    try:
        creer_utilisateur(donnees, role="admin", mot_de_passe=mdp)
        db.session.commit()
    except Invalide as erreur:
        sys.exit(str(erreur))
    print("Compte administrateur cree.")


def changer_mot_de_passe(email):
    from cims.models import User
    from cims.utils.validation import Invalide, mot_de_passe_valide
    utilisateur = User.query.filter_by(email=email.strip().lower()).first()
    if utilisateur is None:
        sys.exit("Aucun compte avec cette adresse.")
    try:
        utilisateur.definir_mot_de_passe(mot_de_passe_valide(getpass.getpass("Nouveau mot de passe : ")))
    except Invalide as erreur:
        sys.exit(str(erreur))
    utilisateur.locked_until, utilisateur.failed_logins = None, 0
    db.session.commit()
    print("Mot de passe remplace.")


def reserver_port(hote, port):
    """Ouvre le port en exclusivite.

    Sous Windows, deux serveurs peuvent sinon partager le meme port : une ancienne version repond alors a la place
    de la nouvelle. Renvoie None si le port est deja pris.
    """
    famille = socket.AF_INET6 if ":" in hote else socket.AF_INET
    prise = socket.socket(famille, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        prise.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        prise.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        prise.bind((hote, port))
    except OSError:
        prise.close()
        return None
    return prise


def main():
    if sys.argv[1:2] == ["configurer-email"] and len(sys.argv) <= 3:
        from cims.services.configuration_email import configurer
        return configurer(app, *sys.argv[2:])
    prise = None
    if len(sys.argv) == 1:
        prise = reserver_port(app.config["HOTE"], app.config["PORT"])
        if prise is None:       # avant toute ecriture dans la base
            sys.exit(f"\n  Le port {app.config['PORT']} est deja utilise : CIMS est sans doute deja ouvert dans une autre fenetre.\n"
                     "  Fermez cette fenetre (Ctrl+C), puis relancez. L'ancienne version ne doit pas repondre a la place de la nouvelle.\n")
        journal_fichier(app)
        precharger_gabarits(app)
    with app.app_context():
        initialiser_base()
        if sys.argv[1:2] == ["creer-admin"]:
            return creer_admin()
        if sys.argv[1:2] == ["mot-de-passe"] and len(sys.argv) == 3:
            return changer_mot_de_passe(sys.argv[2])
        if sys.argv[1:2] == ["tester-email"] and len(sys.argv) == 3:
            from cims.services.configuration_email import tester
            return tester(sys.argv[2])
    if len(sys.argv) > 1:
        sys.exit(__doc__)
    if app.config["PLANIFICATEUR"]:
        demarrer_planificateur(app)
    hote, port = app.config["HOTE"], app.config["PORT"]
    print(f"\n  CIMS - Gestion intelligente des presences\n  http://{hote}:{port}   (Ctrl+C pour arreter)\n", flush=True)
    if app.config["DEBUG"]:
        prise.close()
        app.run(host=hote, port=port, debug=True, use_reloader=False)
    else:
        from waitress import serve
        serve(app, sockets=[prise], threads=8, ident=None)


if __name__ == "__main__":
    main()
