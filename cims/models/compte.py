from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..utils.temps import maintenant

STATUTS_COMPTE = {"pending": "En attente", "active": "Actif", "disabled": "Inactif", "suspended": "Suspendu", "archived": "Archivé"}
ROLES = {"admin": "Administrateur", "employee": "Employé"}
PERMISSIONS = {
    "presences": ("Présences", "Pointages, vérifications, pauses, absences et terminaux"),
    "demandes": ("Demandes", "Congés et autorisations de sortie"),
    "employes": ("Employés", "Comptes des employés et demandes d'activation"),
    "organisation": ("Organisation", "Départements, horaires et jours fériés"),
    "rapports": ("Rapports", "Rapports et documents signés"),
    "systeme": ("Système", "Paramètres, sauvegardes, emails et journal d'audit"),
    "administrateurs": ("Administrateurs", "Comptes et droits des administrateurs"),
}
PREFERENCES = {
    "presence": ("Présences et retards", "Confirmations de pointage, retards et corrections"),
    "absence": ("Absences", "Absences constatées et décisions sur vos justificatifs"),
    "autorisation": ("Autorisations de sortie", "Demandes reçues et décisions"),
    "conge": ("Congés", "Demandes reçues et décisions"),
    "administratif": ("Informations administratives", "Comptes, rapports périodiques et annonces"),
}


class User(UserMixin, db.Model):
    __tablename__ = "user"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(12), nullable=False, default="employee", index=True)
    status = db.Column(db.String(12), nullable=False, default="pending", index=True)
    nom = db.Column(db.String(80), nullable=False, index=True)
    prenom = db.Column(db.String(80), nullable=False, default="")
    genre = db.Column(db.String(10), nullable=False, default="Homme")
    telephone = db.Column(db.String(25), nullable=False, default="")
    avatar = db.Column(db.String(60))
    banniere = db.Column(db.String(60))
    biographie = db.Column(db.String(500), nullable=False, default="", server_default="")
    theme = db.Column(db.String(8), nullable=False, default="auto")
    emails_coupes = db.Column(db.String(120), nullable=False, default="")
    email_verified = db.Column(db.Boolean, nullable=False, default=False)
    double_facteur = db.Column(db.Boolean, nullable=False, default=False, server_default="0")
    # « Suspendu » complete le statut « disabled » sans reconstruire la table des comptes.
    suspendu = db.Column(db.Boolean, nullable=False, default=False, server_default="0")
    permissions = db.Column(db.String(120), nullable=False, default="*", server_default="*")
    is_demo = db.Column(db.Boolean, nullable=False, default=False)
    session_version = db.Column(db.Integer, nullable=False, default=1)
    failed_logins = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime)
    last_login = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant)
    profile = db.relationship("EmployeeProfile", back_populates="user", uselist=False, cascade="all, delete-orphan")
    decisions = db.relationship("AccountDecision", foreign_keys="AccountDecision.user_id", cascade="all, delete-orphan",
                                order_by="AccountDecision.id.desc()")
    __table_args__ = (db.CheckConstraint("role IN ('admin','employee')", name="role"),
                      db.CheckConstraint("status IN ('pending','active','disabled','archived')", name="status"))

    def get_id(self):
        return f"{self.id}:{self.session_version}"

    @property
    def is_active(self):
        return self.status == "active"

    @property
    def est_admin(self):
        return self.role == "admin"

    @property
    def droits(self):
        """Rubriques ouvertes a un administrateur ; « * » les ouvre toutes."""
        return set(PERMISSIONS) if self.permissions == "*" else set(self.permissions.split(",")) & set(PERMISSIONS)

    @property
    def cle_statut(self):
        return "suspended" if self.status == "disabled" and self.suspendu else self.status

    @property
    def nom_complet(self):
        return f"{self.prenom} {self.nom}".strip()

    @property
    def initiales(self):
        mots = [m for m in (self.prenom, self.nom) if m]
        lettres = "".join(m[0] for m in mots) if len(mots) > 1 else (mots or ["?"])[0][:2]
        return lettres.upper()

    @property
    def libelle_role(self):
        return ROLES[self.role]

    @property
    def libelle_statut(self):
        if self.status == "pending":
            return "En attente d'activation" if self.email_verified else "En attente de vérification"
        return "Refusé" if self.demande_refusee else STATUTS_COMPTE[self.cle_statut]

    @property
    def demande_refusee(self):
        """La derniere decision fait foi : un refus peut etre suivi d'une acceptation."""
        return self.status == "disabled" and bool(self.decisions) and self.decisions[0].decision == "refusee"

    def definir_mot_de_passe(self, mot_de_passe):
        self.password_hash = generate_password_hash(mot_de_passe)
        self.session_version = (self.session_version or 0) + 1

    def verifier_mot_de_passe(self, mot_de_passe):
        try:
            return check_password_hash(self.password_hash, mot_de_passe)
        except ValueError:      # ancienne empreinte illisible
            return False

    def accepte_email(self, categorie):
        return categorie not in (self.emails_coupes or "").split(",")


class AccountDecision(db.Model):
    """Acceptation ou refus d'une demande de compte. Chaque decision est conservee."""
    __tablename__ = "account_decision"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    admin_id = db.Column(db.ForeignKey("user.id", ondelete="SET NULL"))
    admin_nom = db.Column(db.String(160), nullable=False)
    decision = db.Column(db.String(10), nullable=False)
    motif = db.Column(db.String(250), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant)
    __table_args__ = (db.CheckConstraint("decision IN ('acceptee','refusee')", name="decision"),)


class EmployeeProfile(db.Model):
    __tablename__ = "employee_profile"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, unique=True)
    matricule = db.Column(db.String(20), nullable=False, unique=True)
    department_id = db.Column(db.ForeignKey("department.id", ondelete="SET NULL"), index=True)
    schedule_id = db.Column(db.ForeignKey("work_schedule.id", ondelete="SET NULL"))
    poste = db.Column(db.String(100), nullable=False, default="")
    date_embauche = db.Column(db.Date)
    solde_annuel = db.Column(db.Float, nullable=False, default=26)
    user = db.relationship("User", back_populates="profile")
    department = db.relationship("Department", back_populates="profils")
    schedule = db.relationship("WorkSchedule")


class Notification(db.Model):
    __tablename__ = "notification"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    categorie = db.Column(db.String(20), nullable=False)
    titre = db.Column(db.String(120), nullable=False)
    message = db.Column(db.String(300), nullable=False, default="")
    lien = db.Column(db.String(200), nullable=False, default="")
    lu = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant)
    __table_args__ = (db.Index("ix_notification_user_lu", "user_id", "lu", "created_at"),)


class ActivityLog(db.Model):
    __tablename__ = "activity_log"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="SET NULL"), index=True)
    acteur = db.Column(db.String(160), nullable=False, default="Système")
    action = db.Column(db.String(40), nullable=False, index=True)
    detail = db.Column(db.String(400), nullable=False, default="")
    resultat = db.Column(db.String(10), nullable=False, default="succes")
    donnees = db.Column(db.Text, nullable=False, default="", server_default="")      # details en JSON, sans secret
    ip = db.Column(db.String(45), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant, index=True)


class EmailLog(db.Model):
    __tablename__ = "email_log"
    id = db.Column(db.Integer, primary_key=True)
    destinataire = db.Column(db.String(150), nullable=False)
    sujet = db.Column(db.String(200), nullable=False)
    modele = db.Column(db.String(40), nullable=False)
    statut = db.Column(db.String(12), nullable=False, default="en_attente", index=True)
    erreur = db.Column(db.String(300), nullable=False, default="")
    # Vide pour un lien secret reellement envoye : il n'est jamais conserve.
    corps = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant, index=True)
    sent_at = db.Column(db.DateTime)
    document_id = db.Column(db.ForeignKey("signed_document.id", ondelete="SET NULL"))


class OtpCode(db.Model):
    """Code a six chiffres envoye par email. Seule son empreinte est stockee."""
    __tablename__ = "otp_code"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    motif = db.Column(db.String(20), nullable=False)
    empreinte = db.Column(db.String(255), nullable=False)
    essais = db.Column(db.Integer, nullable=False, default=0)
    invalide = db.Column(db.Boolean, nullable=False, default=False)
    expire_le = db.Column(db.DateTime, nullable=False)
    consomme_le = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant)
    __table_args__ = (db.Index("ix_otp_code_user_motif", "user_id", "motif", "created_at"),)


class PasswordResetToken(db.Model):
    """Lien d'invitation a usage unique, envoye par l'administrateur. Seule l'empreinte est stockee."""
    __tablename__ = "password_reset_token"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    empreinte = db.Column(db.String(64), nullable=False, unique=True)
    usage = db.Column(db.String(12), nullable=False, default="reset")
    expire_le = db.Column(db.DateTime, nullable=False)
    utilise_le = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant)
    user = db.relationship("User")
