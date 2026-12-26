"""Fichiers envoyes par les utilisateurs : controles, puis rangement hors du dossier public."""
import re
import uuid
from io import BytesIO

from flask import abort, current_app, send_file
from PIL import Image, ImageOps, UnidentifiedImageError

from .validation import Invalide

Image.MAX_IMAGE_PIXELS = 40_000_000
FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}
NOM_STOCKE = re.compile(r"^[0-9a-f]{32}\.(jpg|png|webp|pdf)$")
# Windows ne connait pas toujours WebP : le type est donc toujours indique.
TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "pdf": "application/pdf"}
DOSSIERS = ("avatars", "bannieres", "absences", "autorisations", "conges", "signatures", "documents")


def _lire(envoi):
    limite = current_app.config["TAILLE_MAX_FICHIER"]
    contenu = envoi.stream.read(limite + 1)
    if len(contenu) > limite:
        raise Invalide(f"Le fichier dépasse {limite // 1024 // 1024} Mo.")
    if not contenu:
        raise Invalide("Le fichier est vide.")
    return contenu


def _ouvrir_image(contenu):
    try:
        with Image.open(BytesIO(contenu)) as controle:
            if controle.format not in FORMATS:
                raise Invalide("Format d'image refusé : utilisez JPG, PNG ou WebP.")
            controle.verify()
        image = Image.open(BytesIO(contenu))
        image.load()
        return image
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise Invalide("Ce fichier n'est pas une image valide.") from None


def _ecrire(dossier, extension, contenu):
    cible = current_app.config["DOSSIER_PRIVE"] / dossier
    cible.mkdir(parents=True, exist_ok=True)
    nom = f"{uuid.uuid4().hex}.{extension}"
    (cible / nom).write_bytes(contenu)
    return nom


def enregistrer_avatar(envoi):
    """Recadre au carre et reecrit l'image : rien du fichier recu n'est conserve tel quel."""
    image = ImageOps.exif_transpose(_ouvrir_image(_lire(envoi))).convert("RGB")
    if min(image.size) < 64:
        raise Invalide("La photo doit mesurer au moins 64 × 64 pixels.")
    image = ImageOps.fit(image, (400, 400), Image.LANCZOS)
    sortie = BytesIO()
    image.save(sortie, "WEBP", quality=86)
    return _ecrire("avatars", "webp", sortie.getvalue())


def enregistrer_banniere(envoi):
    image = ImageOps.exif_transpose(_ouvrir_image(_lire(envoi))).convert("RGB")
    if image.width < 600 or image.height < 120:
        raise Invalide("La bannière doit mesurer au moins 600 × 120 pixels.")
    sortie = BytesIO()
    ImageOps.fit(image, (1600, 300), Image.LANCZOS).save(sortie, "WEBP", quality=82)
    return _ecrire("bannieres", "webp", sortie.getvalue())


def ecrire_document(contenu):
    return _ecrire("documents", "pdf", contenu)


def lire_prive(dossier, nom):
    """Contenu d'un fichier prive, ou None s'il manque."""
    if dossier not in DOSSIERS or not nom or not NOM_STOCKE.match(nom):
        return None
    chemin = current_app.config["DOSSIER_PRIVE"] / dossier / nom
    return chemin.read_bytes() if chemin.is_file() else None


def enregistrer_signature(contenu, quoi="signature"):
    """PNG de signature ou de cachet : fond blanc rendu transparent, bords vides retires, image reecrite."""
    if len(contenu) > 2 * 1024 * 1024:
        raise Invalide("L'image dépasse 2 Mo.")
    if contenu[:8] != b"\x89PNG\r\n\x1a\n":
        raise Invalide(f"La {quoi} doit être une image PNG." if quoi == "signature" else f"Le {quoi} doit être une image PNG.")
    image = _ouvrir_image(contenu).convert("RGBA")
    if image.getchannel("A").getextrema()[0] == 255:
        clair = ImageOps.grayscale(image.convert("RGB"))
        image.putalpha(clair.point(lambda n: 0 if n > 235 else min(255, (235 - n) * 4)))
    boite = image.getchannel("A").point(lambda n: 255 if n > 20 else 0).getbbox()
    if boite is None or boite[2] - boite[0] < 20 or boite[3] - boite[1] < 8:
        raise Invalide("L'image est vide ou trop petite.")
    image = image.crop(boite)
    image.thumbnail((1200, 600), Image.LANCZOS)
    sortie = BytesIO()
    image.save(sortie, "PNG", optimize=True)
    return _ecrire("signatures", "png", sortie.getvalue())


def enregistrer_piece(envoi, dossier):
    """Justificatif PDF ou image. Renvoie (nom stocke, nom d'origine) ou (None, None)."""
    if envoi is None or not envoi.filename:
        return None, None
    contenu = _lire(envoi)
    if contenu[:5] == b"%PDF-":
        if b"%%EOF" not in contenu[-2048:]:
            raise Invalide("Ce PDF est incomplet ou endommagé.")
        if re.search(rb"/(JavaScript|Launch)\b", contenu):
            raise Invalide("Les PDF contenant des actions automatiques sont refusés.")
        extension = "pdf"
    else:
        try:
            extension = FORMATS[_ouvrir_image(contenu).format]
        except Invalide:
            raise Invalide("Justificatif refusé : utilisez un PDF ou une image JPG, PNG ou WebP valide.") from None
    origine = re.sub(r"[^\w .()-]", "_", envoi.filename.replace("\\", "/").rsplit("/", 1)[-1])[-100:]
    return _ecrire(dossier, extension, contenu), origine


def supprimer(dossier, nom):
    if nom and NOM_STOCKE.match(nom):
        try:
            (current_app.config["DOSSIER_PRIVE"] / dossier / nom).unlink(missing_ok=True)
        except OSError:     # Windows refuse d'effacer un fichier en cours de lecture ; il n'est plus reference
            current_app.logger.warning("Ancien fichier encore ouvert, non efface : %s/%s", dossier, nom)


def servir(dossier, nom, nom_affiche=None, piece_jointe=True):
    if dossier not in DOSSIERS or not nom or not NOM_STOCKE.match(nom):
        abort(404)
    chemin = current_app.config["DOSSIER_PRIVE"] / dossier / nom
    if not chemin.is_file():
        abort(404)
    genre = TYPES[nom.rsplit(".", 1)[1]]
    if piece_jointe:
        base = (nom_affiche or "justificatif").rsplit(".", 1)[0] or "justificatif"
        return send_file(chemin, mimetype=genre, as_attachment=True, download_name=f"{base}.{nom.rsplit('.', 1)[1]}", max_age=0)
    reponse = send_file(chemin, mimetype=genre, max_age=3600)
    reponse.headers["Cache-Control"] = "private, max-age=3600"
    return reponse
