"""Documents PDF conserves : reference unique, signature de l'administrateur, empreinte et page de verification."""
import hashlib
import secrets

from ..extensions import db
from ..models import AttendanceCheck, SignedDocument
from ..utils.fichiers import ecrire_document, lire_prive
from ..utils.temps import date_longue, maintenant
from .courriels import adresse_application
from .horaires import Calendrier
from .journal import journaliser
from .pdf import fabriquer
from .signatures import etat_sceau, sceller, signature_de

PREFIXES = {"absence": "ABS", "conge": "CNG", "rapport": "RAP"}
SCEAU_INTERNE = "Sceau numérique CIMS intégré au fichier : certificat interne auto-signé, non délivré par une autorité de certification."
SCEAU_EXTERNE = "Signature numérique intégrée au fichier avec le certificat de l'établissement."


def _signature(admin):
    """Ce qui sera imprime. L'image n'est utilisee que si l'administrateur l'a autorisee."""
    if admin is None:
        return None
    ligne = signature_de(admin)
    if ligne is None:
        return {"nom": admin.nom_complet, "fonction": admin.profile.poste or "Administrateur", "date": maintenant()}
    s = {"nom": ligne.nom, "fonction": ligne.fonction, "date": maintenant()}
    if ligne.utilisable:
        s["image"] = lire_prive("signatures", ligne.fichier)
        s["cachet"] = lire_prive("signatures", ligne.cachet)
    return s


def creer(genre, titre, admin=None, concerne=None, objet_id=None, **contenu):
    """Fabrique, signe, scelle et range un document. Le precedent sur le meme sujet reste consultable."""
    if objet_id is not None:
        SignedDocument.query.filter_by(genre=genre, objet_id=objet_id, remplace=False).update({"remplace": True})
    document = SignedDocument(reference=secrets.token_hex(12), jeton=secrets.token_urlsafe(18), genre=genre, titre=titre[:160],
                              user_id=getattr(concerne, "id", None), objet_id=objet_id)
    db.session.add(document)
    db.session.flush()
    document.reference = f"CIMS-{PREFIXES[genre]}-{maintenant():%Y}-{document.id:05d}"
    signature = _signature(admin)
    signe = bool(signature and signature.get("image"))
    sceau = etat_sceau() if signe else {"actif": False}
    mention = (SCEAU_EXTERNE if sceau["externe"] else SCEAU_INTERNE) if sceau["actif"] else ""
    adresse = f"{adresse_application()}/verifier/{document.jeton}"
    pdf = fabriquer(titre, document.reference, adresse, signature=signature, scelle=mention, **contenu)
    if sceau["actif"]:
        pdf, document.certificat = sceller(pdf, document.reference)
        if not document.certificat:         # ne jamais annoncer un sceau absent
            pdf = fabriquer(titre, document.reference, adresse, signature=signature, **contenu)
    if signature:
        document.signataire_id, document.signataire_nom, document.signataire_fonction = admin.id, signature["nom"], signature["fonction"]
    document.signe = signe
    document.empreinte = hashlib.sha256(pdf).hexdigest()
    document.fichier = ecrire_document(pdf)
    db.session.flush()
    journaliser("document", f"Création : {titre}, {document.reference}", acteur=admin)
    if signe:
        journaliser("signature", f"Signature apposée sur {document.reference} ({titre})", acteur=admin,
                    sceau="numérique" if document.certificat else "aucun")
    return document


def dernier(genre, objet_id):
    return SignedDocument.query.filter_by(genre=genre, objet_id=objet_id).order_by(SignedDocument.id.desc()).first()


def derniers(genre, numeros):
    """Document en vigueur pour chaque objet affiche."""
    return {d.objet_id: d for d in SignedDocument.query.filter(SignedDocument.genre == genre, SignedDocument.objet_id.in_(numeros),
                                                              SignedDocument.remplace.is_(False))}


def _employe(u):
    p = u.profile
    return [("Nom et prénom", u.nom_complet), ("Matricule", p.matricule), ("Département", p.department.nom if p.department else ""),
            ("Poste", p.poste)]


def _instant(d):
    return f"{d:%H:%M}" if d else "aucun"


def rapport_absence(absence, admin):
    u, horaire = absence.user, Calendrier().horaire(absence.user, absence.date)
    c = AttendanceCheck.query.filter_by(user_id=u.id, date=absence.date).first()
    terminal = "Aucun passage enregistré"
    if c and (c.bio_arrivee or c.bio_depart):
        terminal = f"Entrée {_instant(c.bio_arrivee)}, sortie {_instant(c.bio_depart)}"
        if c.simule:
            terminal += " (terminal de démonstration : passage simulé)"
    app = f"Arrivée {_instant(c.app_arrivee)}, départ {_instant(c.app_depart)}" if c and (c.app_arrivee or c.app_depart) else "Aucun pointage"
    decision = {"justifiee": "Absence justifiée : justification acceptée", "refusee": "Justification refusée",
                "non_justifiee": "Absence non justifiée"}.get(absence.statut, "En attente : dossier de justification ouvert")
    fiches = [
        ("Employé", _employe(u)),
        ("Absence", [("Date de l'absence", date_longue(absence.date).capitalize()),
                     ("Horaire prévu", f"{horaire.heure_debut:%H:%M} – {horaire.heure_fin:%H:%M} ({horaire.nom})" if horaire else ""),
                     ("Pointage dans l'application", app), ("Pointage biométrique", terminal),
                     ("Anomalie constatée", absence.anomalie or "Aucune"), ("Motif de l'absence", absence.motif)]),
        ("Justification de l'employé", [("Motif détaillé", absence.explication or "Aucune justification reçue"), ("Commentaire", absence.commentaire_employe),
                                        ("Pièce jointe", absence.fichier_nom or "Aucune")]),
        ("Décision administrative", [("Décision", decision), ("Commentaire de l'administrateur", absence.commentaire_admin),
                                     ("Absence confirmée le", f"{absence.confirmee_le:%d/%m/%Y à %H:%M}" if absence.confirmee_le else ""),
                                     ("Date de la décision", f"{absence.decide_le:%d/%m/%Y à %H:%M}" if absence.decide_le else "En attente"),
                                     ("Administrateur", admin.nom_complet)])]
    return creer("absence", "Rapport d'absence", admin, u, absence.id, fiches=fiches)


def rapport_conge(demande, admin):
    u, accepte = demande.user, demande.statut == "acceptee"
    fiches = [
        ("Employé", _employe(u)),
        ("Demande", [("Type de congé", demande.type.nom), ("Période", f"Du {demande.date_debut:%d/%m/%Y} au {demande.date_fin:%d/%m/%Y}"),
                     ("Durée", f"{demande.jours} jour(s) ouvrable(s)"), ("Motif", demande.motif), ("Justificatif", demande.fichier_nom or "Aucun"),
                     ("Déposée le", f"{demande.created_at:%d/%m/%Y à %H:%M}")]),
        ("Décision administrative", [("Décision", "Congé accepté" if accepte else "Congé refusé"),
                                     ("Commentaire" if accepte else "Motif du refus", demande.commentaire_admin),
                                     ("Date de la décision", f"{demande.decide_le:%d/%m/%Y à %H:%M}"), ("Administrateur", admin.nom_complet)])]
    return creer("conge", "Congé accepté" if accepte else "Congé refusé", admin, u, demande.id, fiches=fiches)


def rapport_tableau(rapport, admin):
    """Export PDF d'un rapport : meme contenu qu'a l'ecran."""
    sous = " · ".join(filter(None, [rapport["periode"], rapport["cible"]]))
    return creer("rapport", rapport["titre"], admin, rapport.get("employe"), sous_titre=sous, stats=rapport["stats"], fiches=rapport.get("fiches", ()),
                 colonnes=rapport["colonnes"], lignes=rapport["lignes"])


def integrite(document):
    """Le fichier conserve est-il celui qui a ete produit ?"""
    contenu = lire_prive("documents", document.fichier)
    return contenu is not None and hashlib.sha256(contenu).hexdigest() == document.empreinte


__all__ = ["creer", "dernier", "derniers", "rapport_absence", "rapport_conge", "rapport_tableau", "integrite"]
