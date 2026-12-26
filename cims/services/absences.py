from datetime import datetime, timedelta

from ..extensions import db
from ..models import Absence, Attendance
from ..utils.temps import aujourdhui, jours_entre, lire_date, lire_heure, maintenant
from ..utils.validation import Invalide
from .horaires import Calendrier
from .journal import journaliser
from .notifications import notifier, notifier_admins
from .presences import conge_du, employes_actifs, limite_absence
from .reglages import definir, reglage

RATTRAPAGE_MAX = 31


def _limite():
    return aujourdhui() + timedelta(days=reglage("delai_justification_jours"))


def declarer(utilisateur, jour, motif="", source="manuel", calendrier=None, prevenir=True, anomalie=""):
    """Ouvre un dossier de justification individuel. L'employe est prevenu par notification et par email."""
    calendrier = calendrier or Calendrier()
    if jour > aujourdhui():
        raise Invalide("Une absence ne peut pas être déclarée dans le futur : utilisez une demande de congé.")
    if Absence.query.filter_by(user_id=utilisateur.id, date=jour).first():
        raise Invalide("Une absence existe déjà pour cette date.")
    if Attendance.query.filter_by(user_id=utilisateur.id, date=jour).first():
        raise Invalide("L'employé a pointé ce jour-là : corrigez d'abord sa présence.")
    if not calendrier.ouvrable(utilisateur, jour):
        raise Invalide("Ce jour n'est pas travaillé (repos ou jour férié).")
    if conge_du(utilisateur.id, jour):
        raise Invalide("L'employé est en congé approuvé à cette date.")
    absence = Absence(user_id=utilisateur.id, date=jour, motif=motif[:255], source=source, statut="a_justifier",
                      limite_justification=_limite(), anomalie=anomalie[:300])
    absence.user = utilisateur
    db.session.add(absence)
    db.session.flush()
    if prevenir:
        notifier(utilisateur, "absence", f"Absence à justifier : {jour:%d/%m/%Y}",
                 f"Une absence a été enregistrée{f' ({motif})' if motif else ''}. "
                 f"Justifiez-la avant le {absence.limite_justification:%d/%m/%Y}."[:300], f"/employee/absences?justifier={absence.id}",
                 modele="absence" if reglage("email_absence") else None, absence=absence)
    return absence


def confirmer(absence, admin, motif=""):
    """L'administrateur valide l'absence : elle recoit son rapport individuel."""
    from .documents import rapport_absence
    from .verification import marquer_absence
    if absence.confirmee_le is None:
        absence.confirmee_le, absence.confirmee_par_id = maintenant(), admin.id
        marquer_absence(absence, admin, motif)
        journaliser("absence", f"Absence confirmée : {absence.user.nom_complet}, {absence.date:%d/%m/%Y}")
    return rapport_absence(absence, admin)


def decider(absence, decision, admin, commentaire=""):
    """Reponse de l'administrateur a la justification ; le rapport signe part par email."""
    from .documents import rapport_absence
    from .verification import marquer_absence
    if absence.decide_le and absence.statut in ("justifiee", "refusee", "non_justifiee"):
        raise Invalide("Une décision est déjà enregistrée. Demandez une nouvelle justification pour rouvrir le dossier.")
    absence.statut, absence.commentaire_admin = decision, commentaire
    if decision == "en_verification":
        journaliser("absence_decision", f"{absence.user.nom_complet}, {absence.date:%d/%m/%Y} : justification en cours de vérification")
        notifier(absence.user, "absence", "Justification en cours de vérification", f"Absence du {absence.date:%d/%m/%Y}.", "/employee/absences")
        return None
    absence.decide_le, absence.decide_par_id = maintenant(), admin.id
    if absence.confirmee_le is None:
        absence.confirmee_le, absence.confirmee_par_id = absence.decide_le, admin.id
        marquer_absence(absence, admin, "Décision sur la justification")
    db.session.flush()
    document = rapport_absence(absence, admin)
    mot = {"justifiee": "acceptée", "refusee": "refusée", "non_justifiee": "absente : absence non justifiée"}[decision]
    journaliser("absence_decision", f"{absence.user.nom_complet}, {absence.date:%d/%m/%Y} : justification {mot}", rapport=document.reference)
    notifier(absence.user, "absence", {"justifiee": "Justification acceptée", "refusee": "Justification refusée",
                                       "non_justifiee": "Absence non justifiée"}[decision],
             f"Absence du {absence.date:%d/%m/%Y}." + (f" Motif : {commentaire}" if decision != "justifiee" and commentaire else ""),
             "/employee/absences", modele="absence_decision", absence=absence, admin_nom=admin.nom_complet, document=document)
    return document


def demander_justification(absence, admin):
    """Rouvre le dossier avec un nouveau delai."""
    if absence.statut == "justifiee":
        raise Invalide("Cette absence est déjà justifiée.")
    absence.statut, absence.decide_le, absence.decide_par_id = "a_justifier", None, None
    absence.limite_justification, absence.rappel_le = _limite(), None
    journaliser("absence", f"Justification demandée : {absence.user.nom_complet}, {absence.date:%d/%m/%Y}")
    notifier(absence.user, "absence", f"Absence à justifier : {absence.date:%d/%m/%Y}",
             f"L'administrateur attend votre justification avant le {absence.limite_justification:%d/%m/%Y}.",
             f"/employee/absences?justifier={absence.id}", modele="absence", absence=absence)


def cloturer_delais():
    """Passe en « non justifiee » les dossiers restes sans reponse apres le delai."""
    lignes = Absence.query.filter(Absence.statut == "a_justifier", Absence.limite_justification < aujourdhui()).all()
    for a in lignes:
        a.statut = "non_justifiee"
        notifier(a.user, "absence", f"Absence du {a.date:%d/%m/%Y} non justifiée",
                 "Le délai est dépassé. Contactez l'administrateur pour rouvrir votre dossier.", "/employee/absences")
    if lignes:
        journaliser("absence", f"Délai de justification dépassé : {len(lignes)} absence(s) non justifiée(s)")
    db.session.commit()
    return len(lignes)


def detecter_absences():
    """Cree les absences des jours ecoules, puis celles du jour apres l'heure limite. Sans doublon."""
    if not reglage("detection_absences"):
        return 0
    calendrier, instant = Calendrier(), maintenant()
    hier = instant.date() - timedelta(days=1)
    dernier = lire_date(reglage("derniere_detection"), hier)
    debut = max(dernier + timedelta(days=1), hier - timedelta(days=RATTRAPAGE_MAX))
    equipe, total = employes_actifs(), 0
    from .terminaux import sans_donnees
    termine = hier
    for jour in jours_entre(debut, instant.date()):
        # Terminal muet : on ne deduit pas une absence d'une panne. L'administrateur est prevenu et decide.
        muets = sans_donnees(limite_du_jour(jour))
        if muets and instant >= limite_du_jour(jour):
            _signaler_panne(jour, muets)
            termine = min(termine, jour - timedelta(days=1))
            continue
        for u in equipe:
            entree = max(filter(None, [u.profile.date_embauche, u.created_at.date()]))
            if jour < entree or instant < limite_absence(calendrier, u, jour):
                continue
            try:
                declarer(u, jour, "Aucun pointage constaté", "auto", calendrier, prevenir=True)
                total += 1
            except Invalide:
                continue
    definir("derniere_detection", termine.isoformat())
    if total:
        journaliser("absence", f"Détection automatique : {total} absence(s) constatée(s)")
    db.session.commit()
    return total


def limite_du_jour(jour):
    return datetime.combine(jour, lire_heure(reglage("heure_limite_absence")))


def _signaler_panne(jour, muets):
    if reglage("panne_signalee") != jour.isoformat():
        definir("panne_signalee", jour.isoformat())
        noms = ", ".join(t.nom for t in muets)
        journaliser("biometrie", f"Absences du {jour:%d/%m/%Y} non déduites : aucune donnée du terminal ({noms})", succes=False)
        notifier_admins("presence", "Terminal biométrique sans réponse",
                        f"{noms} : les absences du {jour:%d/%m/%Y} sont à vérifier à la main.", f"/admin/verification?date={jour}")


def rappeler_justifications():
    """Un seul rappel par absence restee sans justification."""
    delai = reglage("rappel_justification_jours")
    if not delai:
        return 0
    limite = maintenant() - timedelta(days=delai)
    lignes = Absence.query.filter(Absence.statut.in_(["a_justifier", "non_justifiee"]), Absence.decide_le.is_(None), Absence.rappel_le.is_(None),
                                  Absence.explication == "", Absence.created_at <= limite,
                                  Absence.date >= aujourdhui() - timedelta(days=30)).all()
    for a in lignes:
        a.rappel_le = maintenant()
        if a.user.status == "active":
            notifier(a.user, "absence", f"Rappel : absence du {a.date:%d/%m/%Y} à justifier",
                     "Cette absence n'est pas encore justifiée.", f"/employee/absences?justifier={a.id}", modele="rappel", absence=a)
    db.session.commit()
    return len(lignes)
