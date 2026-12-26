from ..extensions import db
from ..utils.temps import maintenant

STATUTS_PRESENCE = {"present": "Présent", "en_retard": "En retard", "depart_anticipe": "Départ anticipé",
                    "teletravail": "Télétravail", "autorise": "Autorisé"}
STATUTS_ABSENCE = {"a_justifier": "En attente de justification", "en_attente": "Justification envoyée",
                   "en_verification": "En cours de vérification", "justifiee": "Absence justifiée",
                   "non_justifiee": "Absence non justifiée", "refusee": "Justification refusée"}
STATUTS_DEMANDE = {"en_attente": "En attente", "acceptee": "Acceptée", "refusee": "Refusée", "annulee": "Annulée"}


class Attendance(db.Model):
    """Une ligne par employe et par jour. Les heures sont celles du serveur, a Tunis."""
    __tablename__ = "attendance"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    date = db.Column(db.Date, nullable=False, index=True)
    check_in = db.Column(db.DateTime, nullable=False)
    check_out = db.Column(db.DateTime)
    pause_minutes = db.Column(db.Integer, nullable=False, default=0)      # pauses pointees
    pause_debut = db.Column(db.DateTime)                                   # pause en cours
    teletravail = db.Column(db.Boolean, nullable=False, default=False)
    statut = db.Column(db.String(16), nullable=False, default="present", index=True)
    retard_minutes = db.Column(db.Integer, nullable=False, default=0)
    anticipe_minutes = db.Column(db.Integer, nullable=False, default=0)
    travail_minutes = db.Column(db.Integer, nullable=False, default=0)
    supp_minutes = db.Column(db.Integer, nullable=False, default=0)
    source = db.Column(db.String(12), nullable=False, default="pointage")  # pointage, manuel, collectif, import
    motif = db.Column(db.String(255), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant)
    user = db.relationship("User")
    __table_args__ = (db.UniqueConstraint("user_id", "date", name="uq_attendance_jour"),
                      db.CheckConstraint("check_out IS NULL OR check_out >= check_in", name="ordre"))

    @property
    def libelle(self):
        return STATUTS_PRESENCE[self.statut]


class Absence(db.Model):
    __tablename__ = "absence"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    date = db.Column(db.Date, nullable=False, index=True)
    motif = db.Column(db.String(255), nullable=False, default="")
    statut = db.Column(db.String(16), nullable=False, default="a_justifier", index=True)
    source = db.Column(db.String(12), nullable=False, default="manuel")    # auto, manuel, collectif, import
    explication = db.Column(db.String(500), nullable=False, default="")
    fichier = db.Column(db.String(60))
    fichier_nom = db.Column(db.String(120))
    commentaire_admin = db.Column(db.String(500), nullable=False, default="")
    decide_par_id = db.Column(db.ForeignKey("user.id", ondelete="SET NULL"))
    decide_le = db.Column(db.DateTime)
    rappel_le = db.Column(db.DateTime)
    commentaire_employe = db.Column(db.String(500), nullable=False, default="", server_default="")
    limite_justification = db.Column(db.Date)
    justifie_le = db.Column(db.DateTime)
    anomalie = db.Column(db.String(300), nullable=False, default="", server_default="")
    confirmee_le = db.Column(db.DateTime)
    confirmee_par_id = db.Column(db.ForeignKey("user.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant)
    user = db.relationship("User", foreign_keys=[user_id])
    decide_par = db.relationship("User", foreign_keys=[decide_par_id])
    confirmee_par = db.relationship("User", foreign_keys=[confirmee_par_id])
    __table_args__ = (db.UniqueConstraint("user_id", "date", name="uq_absence_jour"),)

    def justifiable(self, jour):
        """L'employe peut repondre tant que l'administrateur n'a rien decide et que le delai court."""
        if self.statut not in ("a_justifier", "en_attente", "non_justifiee") or self.decide_le:
            return False
        return self.limite_justification is None or jour <= self.limite_justification

    @property
    def libelle(self):
        return STATUTS_ABSENCE[self.statut]


class Demande:
    """Champs communs aux demandes d'autorisation et de conge."""
    id = db.Column(db.Integer, primary_key=True)
    motif = db.Column(db.String(500), nullable=False, default="")
    fichier = db.Column(db.String(60))
    fichier_nom = db.Column(db.String(120))
    statut = db.Column(db.String(12), nullable=False, default="en_attente", index=True)
    commentaire_admin = db.Column(db.String(500), nullable=False, default="")
    decide_le = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant)

    @property
    def libelle(self):
        return STATUTS_DEMANDE[self.statut]


class Authorization(Demande, db.Model):
    __tablename__ = "authorization"
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    decide_par_id = db.Column(db.ForeignKey("user.id", ondelete="SET NULL"))
    date = db.Column(db.Date, nullable=False, index=True)
    heure_debut = db.Column(db.Time, nullable=False)
    heure_fin = db.Column(db.Time, nullable=False)
    user = db.relationship("User", foreign_keys=[user_id])
    decide_par = db.relationship("User", foreign_keys=[decide_par_id])
    __table_args__ = (db.CheckConstraint("heure_fin > heure_debut", name="heures"),)

    @property
    def duree_minutes(self):
        return (self.heure_fin.hour - self.heure_debut.hour) * 60 + self.heure_fin.minute - self.heure_debut.minute


class LeaveRequest(Demande, db.Model):
    __tablename__ = "leave_request"
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    decide_par_id = db.Column(db.ForeignKey("user.id", ondelete="SET NULL"))
    type_id = db.Column(db.ForeignKey("leave_type.id", ondelete="RESTRICT"), nullable=False)
    date_debut = db.Column(db.Date, nullable=False, index=True)
    date_fin = db.Column(db.Date, nullable=False)
    jours = db.Column(db.Integer, nullable=False)
    user = db.relationship("User", foreign_keys=[user_id])
    decide_par = db.relationship("User", foreign_keys=[decide_par_id])
    type = db.relationship("LeaveType")
    __table_args__ = (db.CheckConstraint("date_fin >= date_debut", name="dates"),)
