"""Double pointage : comparaison des deux sources, heure retenue et decisions de l'administrateur.

Les pointages originaux (AttendanceEvent) ne sont jamais modifies. Un pointage manquant n'est pas une fraude :
il reste « en attente de verification » jusqu'a la decision d'une personne.
"""
from datetime import datetime, timedelta

from ..extensions import db
from ..models import Absence, Attendance, AttendanceCheck, AttendanceCorrection, AttendanceEvent
from ..utils import validation as v
from ..utils.temps import aujourdhui, duree, lire_date, maintenant
from .horaires import Calendrier
from .journal import journaliser
from .notifications import notifier
from .presences import _minutes, conge_du, recalculer
from .reglages import reglage

DECIDES = ("absence_confirmee", "validee_manuellement", "declaration_refusee")
DEPART_MINIMUM = timedelta(minutes=60)


def actif_le(jour):
    depuis = lire_date(reglage("double_pointage_depuis"))
    return reglage("double_pointage") and (depuis is None or jour >= depuis)


def controle_du(utilisateur_id, jour):
    return AttendanceCheck.query.filter_by(user_id=utilisateur_id, date=jour).first()


def heures(presence):
    if presence is None:
        return "aucune présence"
    return f"{presence.check_in:%H:%M} – {presence.check_out.strftime('%H:%M') if presence.check_out else '…'}"


def noter_correction(utilisateur, jour, geste, avant, apres, motif="", auteur=None):
    db.session.add(AttendanceCorrection(user_id=utilisateur.id, date=jour, geste=geste, avant=avant[:200], apres=apres[:200],
                                        motif=motif[:300], auteur_id=getattr(auteur, "id", None),
                                        auteur=auteur.nom_complet if auteur is not None else "Système"))


def noter_application(utilisateur, instant, sens):
    db.session.add(AttendanceEvent(user_id=utilisateur.id, source="application", instant=instant, sens=sens,
                                   cle=f"app:{utilisateur.id}:{instant:%Y-%m-%d}:{sens}"))
    db.session.flush()


def evenements(utilisateur_id, jour):
    debut = datetime.combine(jour, datetime.min.time())
    return AttendanceEvent.query.filter(AttendanceEvent.user_id == utilisateur_id, AttendanceEvent.instant >= debut,
                                        AttendanceEvent.instant < debut + timedelta(days=1)).order_by(AttendanceEvent.instant).all()


def _biometriques(liste, horaire, jour):
    """Premiere entree et derniere sortie. Beaucoup de terminaux n'indiquent pas le sens du passage."""
    utiles = [e for e in liste if e.source != "application" and e.sens != "autre"]
    entrees = [e.instant for e in utiles if e.sens in ("arrivee", "inconnu")]
    arrivee = entrees[0] if entrees else None
    sorties = [e.instant for e in utiles if e.sens == "depart"]
    if not sorties and arrivee and utiles[-1].instant - arrivee >= DEPART_MINIMUM:
        # Le jour meme, un second passage peut etre une simple sortie de midi : on attend la fin de l'horaire.
        fin = datetime.combine(jour, horaire.heure_fin) if horaire else None
        if jour < aujourdhui() or fin is None or maintenant() >= fin:
            sorties = [utiles[-1].instant]
    depart = sorties[-1] if sorties and (arrivee is None or sorties[-1] > arrivee) else None
    return arrivee, depart, any(e.source == "simulateur" for e in utiles)


def actualiser(utilisateur, jour, calendrier=None):
    """Rapproche les pointages d'une journee et met a jour la presence unique. Sans effet si rien n'a change."""
    if not actif_le(jour):
        return None
    liste = evenements(utilisateur.id, jour)
    presence = Attendance.query.filter_by(user_id=utilisateur.id, date=jour).first()
    controle = controle_du(utilisateur.id, jour)
    if not liste and presence is None and controle is None:
        return None
    calendrier = calendrier or Calendrier()
    app = {e.sens: e.instant for e in liste if e.source == "application"}
    if not app and presence is not None and presence.source == "pointage":      # pointage anterieur a la V3
        app = {"arrivee": presence.check_in, "depart": presence.check_out}
    bio_a, bio_d, simule = _biometriques(liste, calendrier.horaire(utilisateur, jour), jour)
    app_a, app_d = app.get("arrivee"), app.get("depart")
    if not (app_a or bio_a or bio_d or controle):
        return None
    if controle is None:
        controle = AttendanceCheck(user_id=utilisateur.id, date=jour, statut="en_attente", note="", motif="", commentaire="")
        db.session.add(controle)
    nouveau = (controle.app_arrivee, controle.app_depart, controle.bio_arrivee, controle.bio_depart) != (app_a, app_d, bio_a, bio_d)
    controle.app_arrivee, controle.app_depart, controle.bio_arrivee, controle.bio_depart = app_a, app_d, bio_a, bio_d
    controle.simule = simule
    ecarts = [abs(_minutes(a - b)) if a >= b else abs(_minutes(b - a)) for a, b in ((app_a, bio_a), (app_d, bio_d)) if a and b]
    controle.ecart_minutes = max(ecarts) if ecarts else None
    if controle.decide_le:
        controle.a_revoir = controle.a_revoir or nouveau        # la decision reste, mais elle est signalee
        return controle

    seuil, teletravail = reglage("ecart_max_minutes"), bool(presence and presence.teletravail)
    conge = conge_du(utilisateur.id, jour)
    if conge and bio_a:
        controle.statut, controle.note = "anomalie", "Passage au terminal pendant un congé approuvé."
        return controle
    if app_a and bio_a:
        if controle.ecart_minutes > seuil:
            controle.statut = "anomalie"
            controle.note = f"Écart de {duree(controle.ecart_minutes)} entre l'application et le terminal (limite : {seuil} min)."
        else:
            controle.statut, controle.note = "confirmee", ""
    elif app_a:
        controle.statut = "en_attente"
        controle.note = "Télétravail déclaré : aucun passage au terminal n'est attendu." if teletravail else \
            "Aucun passage au terminal. Vérifiez aussi que l'appareil fonctionnait."
    elif bio_a:
        controle.statut, controle.note = "biometrique_seul", "Pas de pointage dans l'application."
    else:
        controle.statut, controle.note = "anomalie", "Sortie enregistrée au terminal sans entrée."
    _retenir(utilisateur, jour, controle, presence, calendrier)
    return controle


def _retenir(utilisateur, jour, controle, presence, calendrier):
    """L'heure du terminal prouve l'arrivee physique : elle remplace celle de l'application."""
    arrivee, depart = controle.bio_arrivee or controle.app_arrivee, controle.bio_depart or controle.app_depart
    if arrivee is None:
        return
    if depart and depart < arrivee:
        depart = None
    if presence is None:
        absence = Absence.query.filter_by(user_id=utilisateur.id, date=jour).first()
        if absence is not None:
            if absence.source != "auto" or absence.explication or absence.decide_le or absence.confirmee_le:
                controle.statut, controle.note = "anomalie", "Un passage au terminal existe alors qu'une absence est enregistrée."
                return
            db.session.delete(absence)
            noter_correction(utilisateur, jour, "Absence automatique retirée", "absence constatée", "passage au terminal reçu")
            notifier(utilisateur, "absence", f"Absence du {jour:%d/%m/%Y} retirée", "Votre passage au terminal a été reçu.", "/employee/absences")
        presence = Attendance(user_id=utilisateur.id, date=jour, check_in=arrivee, check_out=depart, source="terminal", pause_minutes=0)
        presence.user = utilisateur
        db.session.add(presence)
        db.session.flush()
        recalculer(presence, calendrier)
        _prevenir_retard(utilisateur, presence, 0)
        return
    if presence.source not in ("pointage", "terminal") or (presence.check_in, presence.check_out) == (arrivee, depart):
        return
    avant, retard = heures(presence), presence.retard_minutes
    if depart is None and presence.check_out is not None and presence.check_out >= arrivee:
        depart = presence.check_out
    if (presence.check_in, presence.check_out) == (arrivee, depart):
        return
    presence.check_in, presence.check_out = arrivee, depart
    recalculer(presence, calendrier)
    noter_correction(utilisateur, jour, "Heure du terminal retenue", avant, heures(presence), "Rapprochement automatique")
    _prevenir_retard(utilisateur, presence, retard)


def _prevenir_retard(utilisateur, presence, ancien):
    from .presences import notifier_retard
    if presence.retard_minutes and not ancien:
        notifier_retard(utilisateur, presence)


def reprendre(jours, calendrier=None):
    """Reevalue les journees recentes : un second passage devient une sortie une fois l'horaire termine."""
    calendrier = calendrier or Calendrier()
    for jour in jours:
        for controle in AttendanceCheck.query.filter(AttendanceCheck.date == jour, AttendanceCheck.decide_le.is_(None)).all():
            actualiser(controle.user, jour, calendrier)


# --- Decisions de l'administrateur ---------------------------------------------------------------------------------

def _decider(utilisateur, jour, statut, admin, motif, commentaire=""):
    controle = controle_du(utilisateur.id, jour)
    if controle is None:
        controle = AttendanceCheck(user_id=utilisateur.id, date=jour, note="")
        db.session.add(controle)
    controle.statut, controle.motif, controle.commentaire = statut, motif, commentaire
    controle.decide_le, controle.decide_par_id, controle.a_revoir = maintenant(), admin.id, False
    return controle


def _saisie(formulaire):
    return v.texte(formulaire.get("motif"), "Motif", 300, minimum=5), \
        v.texte(formulaire.get("commentaire"), "Commentaire", 500, requis=False)


def valider_saisie(utilisateur, jour, admin, motif, avant, apres):
    """Presence saisie par un administrateur (individuelle ou collective)."""
    noter_correction(utilisateur, jour, "Saisie par l'administrateur", avant, apres, motif, admin)
    if actif_le(jour) and admin is not None:
        _decider(utilisateur, jour, "validee_manuellement", admin, motif or "Pointage collectif")


def confirmer(utilisateur, jour, admin, formulaire):
    """Confirme la presence, eventuellement avec l'heure d'arrivee constatee."""
    motif, commentaire = _saisie(formulaire)
    presence = Attendance.query.filter_by(user_id=utilisateur.id, date=jour).first()
    if presence is None:
        raise v.Invalide("Aucune présence à confirmer ce jour-là. Saisissez-la depuis la page Présences.")
    avant = heures(presence)
    if formulaire.get("arrivee"):
        arrivee = datetime.combine(jour, v.heure_requise(formulaire["arrivee"], "Arrivée constatée"))
        if arrivee > maintenant() or (presence.check_out and arrivee > presence.check_out):
            raise v.Invalide("L'heure d'arrivée constatée n'est pas possible.")
        ancien, presence.check_in = presence.retard_minutes, arrivee
        recalculer(presence)
        _prevenir_retard(utilisateur, presence, ancien)
    _decider(utilisateur, jour, "validee_manuellement", admin, motif, commentaire)
    noter_correction(utilisateur, jour, "Présence confirmée", avant, heures(presence), motif, admin)
    journaliser("verification", f"Présence confirmée : {utilisateur.nom_complet}, {jour:%d/%m/%Y}. Motif : {motif}",
                avant=avant, apres=heures(presence))
    notifier(utilisateur, "presence", f"Présence du {jour:%d/%m/%Y} confirmée", f"Horaire retenu : {heures(presence)}.", "/employee/presences")
    return presence


def refuser(utilisateur, jour, admin, formulaire, confirmer_absence):
    """Retire la presence declaree et ouvre un dossier d'absence ; les pointages originaux restent."""
    from .absences import confirmer as confirmer_dossier
    from .absences import declarer
    motif, commentaire = _saisie(formulaire)
    if conge_du(utilisateur.id, jour):
        raise v.Invalide("L'employé est en congé approuvé à cette date : aucune absence ne peut être enregistrée.")
    presence = Attendance.query.filter_by(user_id=utilisateur.id, date=jour).first()
    absence = Absence.query.filter_by(user_id=utilisateur.id, date=jour).first()
    if presence is None and absence is None:
        raise v.Invalide("Aucune déclaration de présence à refuser ce jour-là.")
    if absence is not None and absence.confirmee_le:
        raise v.Invalide("Cette absence est déjà confirmée.")
    avant, controle = heures(presence), controle_du(utilisateur.id, jour)
    anomalie = "Présence déclarée non retenue après vérification." if presence is not None else ""
    if controle and controle.note:
        anomalie = f"{anomalie} {controle.note}".strip()
    if presence is not None:
        from .pauses import abandonner
        abandonner(utilisateur.id, jour)
        db.session.delete(presence)
        db.session.flush()
    if absence is None:
        absence = declarer(utilisateur, jour, motif, "verification", prevenir=True, anomalie=anomalie)
    else:
        absence.motif, absence.anomalie = motif[:255], anomalie[:300]
    _decider(utilisateur, jour, "absence_confirmee" if confirmer_absence else "declaration_refusee", admin, motif, commentaire)
    geste = "Présence transformée en absence confirmée" if confirmer_absence else "Déclaration de présence refusée"
    noter_correction(utilisateur, jour, geste, avant, "absence", motif, admin)
    journaliser("verification", f"{geste} : {utilisateur.nom_complet}, {jour:%d/%m/%Y}. Motif : {motif}", avant=avant, apres="absence")
    if confirmer_absence:
        confirmer_dossier(absence, admin, commentaire)
    return absence


def marquer_absence(absence, admin, motif):
    """Garde la verification d'accord avec une absence confirmee depuis une autre page."""
    if actif_le(absence.date):
        _decider(absence.user, absence.date, "absence_confirmee", admin, motif or "Absence confirmée")
