from datetime import date

from ..extensions import db
from ..utils.temps import maintenant


class ApplicationSettings(db.Model):
    __tablename__ = "application_settings"
    cle = db.Column(db.String(60), primary_key=True)
    valeur = db.Column(db.Text, nullable=False, default="")
    modifie_le = db.Column(db.DateTime, default=maintenant, onupdate=maintenant)


class WorkSchedule(db.Model):
    """Horaire de travail. Un horaire « special » (Ramadan...) prime sur les autres pendant sa periode."""
    __tablename__ = "work_schedule"
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(80), nullable=False, unique=True)
    heure_debut = db.Column(db.Time, nullable=False)
    heure_fin = db.Column(db.Time, nullable=False)
    pause_debut = db.Column(db.Time)
    pause_minutes = db.Column(db.Integer, nullable=False, default=0)
    tolerance_minutes = db.Column(db.Integer, nullable=False, default=0)
    jours = db.Column(db.String(20), nullable=False, default="0,1,2,3,4")
    special = db.Column(db.Boolean, nullable=False, default=False)
    ramadan = db.Column(db.Boolean, nullable=False, default=False, server_default="0")
    date_debut = db.Column(db.Date)
    date_fin = db.Column(db.Date)
    par_defaut = db.Column(db.Boolean, nullable=False, default=False)
    archive = db.Column(db.Boolean, nullable=False, default=False)
    __table_args__ = (db.CheckConstraint("heure_fin > heure_debut", name="heures"),
                      db.CheckConstraint("pause_minutes >= 0 AND tolerance_minutes >= 0", name="durees"))

    @property
    def liste_jours(self):
        return {int(j) for j in self.jours.split(",") if j != ""}

    @property
    def minutes_attendues(self):
        duree = (self.heure_fin.hour * 60 + self.heure_fin.minute) - (self.heure_debut.hour * 60 + self.heure_debut.minute)
        return max(0, duree - (self.pause_minutes if self.pause_debut else 0))


class Department(db.Model):
    __tablename__ = "department"
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(100), nullable=False, unique=True)
    code = db.Column(db.String(12), nullable=False, unique=True)
    description = db.Column(db.String(255), default="")
    schedule_id = db.Column(db.ForeignKey("work_schedule.id", ondelete="SET NULL"))
    archive = db.Column(db.Boolean, nullable=False, default=False)
    schedule = db.relationship("WorkSchedule")
    profils = db.relationship("EmployeeProfile", back_populates="department")

    @property
    def effectif(self):
        return sum(1 for p in self.profils if p.user.role == "employee" and p.user.status != "archived")


class Holiday(db.Model):
    __tablename__ = "holiday"
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False, unique=True)
    nom = db.Column(db.String(100), nullable=False)
    annuel = db.Column(db.Boolean, nullable=False, default=False)

    def tombe_le(self, jour: date):
        if self.annuel:
            return (self.date.month, self.date.day) == (jour.month, jour.day) and jour >= self.date
        return self.date == jour


class LeaveType(db.Model):
    __tablename__ = "leave_type"
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(80), nullable=False, unique=True)
    deductible = db.Column(db.Boolean, nullable=False, default=False)
    justificatif_requis = db.Column(db.Boolean, nullable=False, default=False)
    archive = db.Column(db.Boolean, nullable=False, default=False)
