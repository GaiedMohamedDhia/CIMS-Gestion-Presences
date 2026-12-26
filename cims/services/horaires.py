"""Quel horaire s'applique a qui, quel jour ? Quels jours sont travailles ?"""
from ..models import Holiday, WorkSchedule
from ..utils.temps import jours_entre, lire_date
from .reglages import reglage


class Calendrier:
    """Charge une fois les horaires et jours feries, puis repond sans requete supplementaire.

    Priorite : horaire special en cours, horaire individuel, horaire du departement, horaire par defaut.
    """

    def __init__(self):
        horaires = WorkSchedule.query.filter_by(archive=False).all()
        self.speciaux = [h for h in horaires if h.special and h.date_debut and h.date_fin]
        ordinaires = [h for h in horaires if not h.special]
        self.defaut = next((h for h in ordinaires if h.par_defaut), ordinaires[0] if ordinaires else None)
        self.ramadan = next((h for h in horaires if h.special and h.ramadan), None)
        self.mode, self.mode_depuis = reglage("mode_horaire"), lire_date(reglage("mode_horaire_depuis"))
        self.feries = Holiday.query.all()

    def _force(self, jour):
        """Mode choisi a la main ; il ne change pas les jours qui precedent ce choix."""
        return self.mode if self.mode != "auto" and self.mode_depuis and jour >= self.mode_depuis else "auto"

    def en_ramadan(self, jour):
        force, h = self._force(jour), self.ramadan
        if force != "auto":
            return force == "ramadan" and h is not None
        return bool(h and h.date_debut and h.date_fin and h.date_debut <= jour <= h.date_fin)

    def horaire(self, utilisateur, jour):
        if self.en_ramadan(jour):
            return self.ramadan
        for h in self.speciaux:
            if not h.ramadan and h.date_debut <= jour <= h.date_fin:
                return h
        profil = utilisateur.profile
        if profil:
            if profil.schedule and not profil.schedule.archive:
                return profil.schedule
            if profil.department and profil.department.schedule and not profil.department.schedule.archive:
                return profil.department.schedule
        return self.defaut

    def ferie(self, jour):
        return next((f for f in self.feries if f.tombe_le(jour)), None)

    def ouvrable(self, utilisateur, jour):
        horaire = self.horaire(utilisateur, jour)
        return bool(horaire) and jour.weekday() in horaire.liste_jours and self.ferie(jour) is None

    def jours_ouvrables(self, utilisateur, debut, fin):
        return [j for j in jours_entre(debut, fin) if self.ouvrable(utilisateur, j)]
