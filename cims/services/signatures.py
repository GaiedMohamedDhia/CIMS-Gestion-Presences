"""Deux protections distinctes, a ne pas confondre.

1. Signature visuelle : image de la signature manuscrite, pour les documents internes. Elle ne prouve rien a elle seule.
2. Sceau numerique : signature cryptographique du PDF (pyHanko). Par defaut le certificat est cree par CIMS lui-meme :
   il revele toute modification du fichier, mais aucune autorite de certification ne le garantit. Un vrai certificat
   (.p12) peut etre fourni par SIGNATURE_P12 et SIGNATURE_P12_MOT_DE_PASSE dans .env.
"""
import base64
import binascii
import hashlib
import hmac
import re
import secrets
import threading
import warnings
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from flask import current_app

from ..extensions import db
from ..models import AdminSignature
from ..utils import validation as v
from ..utils.fichiers import enregistrer_signature, supprimer
from ..utils.temps import maintenant
from .journal import journaliser

warnings.filterwarnings("ignore", message="DSA is deprecated")       # avis interne de pyHanko, sans effet : CIMS signe en RSA

NOM_CERTIFICAT = "CIMS - Sceau numerique interne (auto-signe)"


def signature_de(admin):
    return AdminSignature.query.filter_by(user_id=admin.id).first()


def _image(fichier, dessin, quoi):
    """PNG importe ou dessine. Le dessin arrive en base64 depuis la page."""
    if dessin:
        m = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=]+)", dessin.strip())
        try:
            contenu = base64.b64decode(m[1], validate=True) if m else b""
        except binascii.Error:
            contenu = b""
        return enregistrer_signature(contenu, quoi)
    if fichier is not None and fichier.filename:
        return enregistrer_signature(fichier.stream.read(2 * 1024 * 1024 + 1), quoi)
    return None


def enregistrer(admin, formulaire, fichiers):
    ligne = signature_de(admin)
    nom = v.texte(formulaire.get("nom"), "Nom complet", 120, minimum=3)
    fonction = v.texte(formulaire.get("fonction"), "Fonction", 120, minimum=2)
    autorise = formulaire.get("autoriser") == "1"
    image = _image(fichiers.get("signature"), formulaire.get("dessin"), "signature")
    cachet = _image(fichiers.get("cachet"), None, "cachet")
    if autorise and not (image or (ligne and ligne.fichier)):
        raise v.Invalide("Importez ou dessinez votre signature avant d'autoriser son apposition.")
    if ligne is None:
        ligne = AdminSignature(user_id=admin.id)
        db.session.add(ligne)
    anciens = []
    if image:
        anciens.append(ligne.fichier)
        ligne.fichier = image
    if cachet:
        anciens.append(ligne.cachet)
        ligne.cachet = cachet
    ligne.nom, ligne.fonction = nom, fonction
    if autorise and not ligne.autorisee_le:
        ligne.autorisee_le = maintenant()
    elif not autorise:
        ligne.autorisee_le = None
    quoi = [t for t, ok in (("nouvelle signature", image), ("nouveau cachet", cachet)) if ok]
    journaliser("signature", "Signature électronique enregistrée" + (f" ({', '.join(quoi)})" if quoi else "")
                + (". Apposition autorisée." if autorise else ". Apposition non autorisée."))
    db.session.commit()
    for f in anciens:
        supprimer("signatures", f)
    return ligne


def retirer(admin, quoi):
    ligne = signature_de(admin)
    if ligne is None or not getattr(ligne, quoi):
        raise v.Invalide("Il n'y a rien à supprimer.")
    ancien = getattr(ligne, quoi)
    setattr(ligne, quoi, None)
    if quoi == "fichier":
        ligne.autorisee_le = None
    journaliser("signature", "Signature supprimée" if quoi == "fichier" else "Cachet supprimé")
    db.session.commit()
    supprimer("signatures", ancien)


# --- Sceau numerique -------------------------------------------------------------------------------------------------

def _phrase():
    cle = str(current_app.config["SECRET_KEY"]).encode()
    return hmac.new(cle, b"cims-sceau-numerique", hashlib.sha256).hexdigest().encode()


def _creer_certificat(chemin):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, pkcs12
    from cryptography.x509.oid import NameOID
    cle = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    nom = x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, "TN"), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "CIMS"),
                     x509.NameAttribute(NameOID.COMMON_NAME, NOM_CERTIFICAT)])
    debut = datetime.now(timezone.utc) - timedelta(minutes=5)
    usage = x509.KeyUsage(digital_signature=True, content_commitment=True, key_encipherment=False, data_encipherment=False,
                          key_agreement=False, key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False)
    certificat = x509.CertificateBuilder().subject_name(nom).issuer_name(nom).public_key(cle.public_key()) \
        .serial_number(x509.random_serial_number()).not_valid_before(debut).not_valid_after(debut + timedelta(days=3650)) \
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True).add_extension(usage, critical=True) \
        .sign(cle, hashes.SHA256())
    chemin.parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin.with_suffix(f".{secrets.token_hex(4)}")
    provisoire.write_bytes(pkcs12.serialize_key_and_certificates(b"cims", cle, certificat, None, BestAvailableEncryption(_phrase())))
    provisoire.replace(chemin)


_charges = {}                    # certificat deja dechiffre, relu si le fichier change
_verrou = threading.Lock()       # un seul certificat est cree, meme si deux demandes arrivent ensemble


def precharger():
    """Au demarrage : pyHanko est long a importer, la premiere signature ne doit pas attendre."""
    from pyhanko.pdf_utils import incremental_writer, reader  # noqa: F401
    from pyhanko.sign import fields, signers, validation  # noqa: F401
    etat_sceau()


def _signataire():
    from pyhanko.sign import signers
    externe = current_app.config.get("SIGNATURE_P12")
    if externe:
        chemin, phrase = Path(externe), current_app.config.get("SIGNATURE_P12_MOT_DE_PASSE", "").encode()
    else:
        chemin, phrase = current_app.config["DOSSIER_INSTANCE"] / "cles" / "sceau.p12", _phrase()
        with _verrou:
            if not chemin.is_file():
                _creer_certificat(chemin)
    cle = (str(chemin), chemin.stat().st_mtime_ns, hashlib.sha256(phrase).digest())
    if cle not in _charges:
        signataire = signers.SimpleSigner.load_pkcs12(str(chemin), passphrase=phrase)
        if signataire is None:
            raise ValueError("certificat illisible")
        _charges.clear()
        _charges[cle] = signataire
        return signataire
    return _charges[cle]


def etat_sceau():
    """(disponible, certificat externe, explication) pour la page de signature."""
    try:
        signataire = _signataire()
    except ImportError:
        return {"actif": False, "externe": False, "texte": "Le composant pyHanko n'est pas installé : relancez INSTALL_WINDOWS.bat."}
    except Exception as cause:  # noqa: BLE001
        current_app.logger.error("Sceau numerique indisponible : %s", type(cause).__name__)
        return {"actif": False, "externe": False, "texte": "Le certificat du sceau est illisible (clé ou mot de passe changé)."}
    c = signataire.signing_cert
    return {"actif": True, "externe": bool(current_app.config.get("SIGNATURE_P12")), "sujet": c.subject.native.get("common_name", c.subject.human_friendly),
            "fin": c.not_valid_after.date(), "empreinte": c.sha256.hex(), "texte": ""}


def sceller(pdf, reference):
    """(pdf, empreinte du certificat). Le PDF d'origine et une empreinte vide si le sceau est indisponible."""
    try:
        from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
        from pyhanko.sign import fields, signers
        signataire = _signataire()
        sortie = signers.sign_pdf(
            IncrementalPdfFileWriter(BytesIO(pdf)),
            signers.PdfSignatureMetadata(field_name="SceauCIMS", reason=f"Document {reference}", location="Tunis", name="CIMS",
                                         certify=True, docmdp_permissions=fields.MDPPerm.NO_CHANGES), signer=signataire)
        return sortie.getvalue(), signataire.signing_cert.sha256.hex()
    except ImportError:
        return pdf, ""
    except Exception as cause:  # noqa: BLE001 - le document reste utilisable, et il annonce qu'il n'est pas scelle
        current_app.logger.error("Sceau non appose sur %s : %s", reference, type(cause).__name__)
        return pdf, ""


def sceau_intact(pdf):
    """Controle cryptographique du sceau present dans un PDF : True, False, ou None s'il n'y en a pas."""
    try:
        from pyhanko.pdf_utils.reader import PdfFileReader
        from pyhanko.sign.validation import validate_pdf_signature
        from pyhanko_certvalidator import ValidationContext
    except ImportError:
        return None
    try:
        signatures = PdfFileReader(BytesIO(pdf), strict=False).embedded_signatures
        if not signatures:
            return None
        s = signatures[0]
        etat = validate_pdf_signature(s, ValidationContext(trust_roots=[s.signer_cert], allow_fetching=False))
        return bool(etat.intact and etat.valid and etat.coverage.name == "ENTIRE_FILE")
    except Exception:  # noqa: BLE001 - un fichier altere peut etre illisible
        return False
