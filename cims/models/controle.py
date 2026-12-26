"""Pauses, double pointage, terminaux, signatures et documents."""
from ..extensions import db
from ..utils.temps import maintenant

TYPES_PAUSE = {"dejeuner": "Pause déjeuner", "cafe": "Pause café", "personnelle": "Pause personnelle",
               "priere": "Pause prière", "rendez_vous": "Rendez-vous", "autre": "Autre motif"}
STATUTS_PAUSE = {"en_cours": "En cours", "terminee": "Terminée", "interrompue": "Non terminée"}
SENS = {"arrivee": "Arrivée", "depart": "Départ", "inconnu": "Non précisé", "autre": "Autre"}
SOURCES = {"application": "Application", "terminal": "Terminal biométrique", "fichier": "Import du terminal",
           "simulateur": "Simulateur (démonstration)"}
STATUTS_CONTROLE = {
    "confirmee": "Présence confirmée", "en_attente": "En attente de vérification",
    "biometrique_seul": "Pointage biométrique uniquement", "anomalie": "Anomalie détectée",
    "absence_confirmee": "Absence confirmée", "validee_manuellement": "Présence validée manuellement",
    "declaration_refusee": "Déclaration refusée"}
GENRES_TERMINAL = {"zkteco": "ZKTeco (SDK officiel zkemkeeper)", "fichier": "Autre appareil (import de fichier)",
                   "simulateur": "Simulateur de démonstration"}
ETATS_TERMINAL = {"jamais": "Jamais contacté", "connecte": "Connecté", "erreur": "En erreur"}
GENRES_DOCUMENT = {"absence": "Rapport d'absence", "conge": "Décision de congé", "rapport": "Rapport administratif"}


class Break(db.Model):
    """Une pause. Une seule peut etre ouverte par personne : l'index unique le garantit en base."""
    __tablename__ = "break"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    date = db.Column(db.Date, nullable=False, index=True)
    debut = db.Column(db.DateTime, nullable=False)
    fin = db.Column(db.DateTime)
    minutes = db.Column(db.Integer, nullable=False, default=0)
    genre = db.Column(db.String(16), nullable=False, default="autre")
    motif = db.Column(db.String(200), nullable=False, default="")
    remuneree = db.Column(db.Boolean, nullable=False, default=False)     # regle en vigueur au moment de la pause
    statut = db.Column(db.String(12), nullable=False, default="en_cours", index=True)
    user = db.relationship("User")
    __table_args__ = (db.Index("uq_break_en_cours", "user_id", unique=True, sqlite_where=db.text("statut = 'en_cours'")),
                      db.CheckConstraint("fin IS NULL OR fin >= debut", name="ordre"))

    @property
    def libelle_genre(self):
        return TYPES_PAUSE.get(self.genre, "Pause")

    @property
    def libelle(self):
        return STATUTS_PAUSE[self.statut]


class BiometricDevice(db.Model):
    """Terminal de pointage. Aucune empreinte n'est lue ni stockee : seulement des identifiants et des heures."""
    __tablename__ = "biometric_device"
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(80), nullable=False, unique=True)
    genre = db.Column(db.String(12), nullable=False)
    emplacement = db.Column(db.String(120), nullable=False, default="")
    adresse_ip = db.Column(db.String(45), nullable=False, default="")
    port = db.Column(db.Integer, nullable=False, default=4370)
    cle_communication = db.Column(db.Integer, nullable=False, default=0)
    synchro_auto = db.Column(db.Boolean, nullable=False, default=True)
    actif = db.Column(db.Boolean, nullable=False, default=True)
    etat = db.Column(db.String(12), nullable=False, default="jamais")
    numero_serie = db.Column(db.String(60), nullable=False, default="")
    derniere_erreur = db.Column(db.String(300), nullable=False, default="")
    dernier_essai = db.Column(db.DateTime)
    derniere_synchro = db.Column(db.DateTime)
    tampon = db.Column(db.Text, nullable=False, default="")              # pointages prepares dans le simulateur
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant)

    @property
    def libelle_genre(self):
        return GENRES_TERMINAL[self.genre]

    @property
    def libelle_etat(self):
        return ETATS_TERMINAL[self.etat]


class BiometricCredential(db.Model):
    """Lien entre l'identifiant enregistre dans un terminal et un employe, avec son accord."""
    __tablename__ = "biometric_credential"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    device_id = db.Column(db.ForeignKey("biometric_device.id", ondelete="CASCADE"), nullable=False)
    identifiant = db.Column(db.String(40), nullable=False)
    consentement_le = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant)
    user = db.relationship("User")
    device = db.relationship("BiometricDevice", backref=db.backref("identifiants", cascade="all, delete-orphan"))
    __table_args__ = (db.UniqueConstraint("device_id", "identifiant", name="uq_credential_identifiant"),
                      db.UniqueConstraint("device_id", "user_id", name="uq_credential_personne"))


class AttendanceEvent(db.Model):
    """Pointage original, jamais modifie ni efface par l'application."""
    __tablename__ = "attendance_event"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), index=True)
    device_id = db.Column(db.ForeignKey("biometric_device.id", ondelete="SET NULL"), index=True)
    source = db.Column(db.String(12), nullable=False)
    identifiant = db.Column(db.String(40), nullable=False, default="")
    instant = db.Column(db.DateTime, nullable=False, index=True)
    sens = db.Column(db.String(10), nullable=False, default="inconnu")
    cle = db.Column(db.String(120), nullable=False, unique=True)          # un meme pointage n'entre qu'une fois
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant)
    user = db.relationship("User")
    device = db.relationship("BiometricDevice")

    @property
    def libelle_source(self):
        return SOURCES[self.source]

    @property
    def libelle_sens(self):
        return SENS[self.sens]


class AttendanceCheck(db.Model):
    """Comparaison des deux pointages d'une journee et decision de l'administrateur."""
    __tablename__ = "attendance_check"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    date = db.Column(db.Date, nullable=False, index=True)
    app_arrivee = db.Column(db.DateTime)
    app_depart = db.Column(db.DateTime)
    bio_arrivee = db.Column(db.DateTime)
    bio_depart = db.Column(db.DateTime)
    ecart_minutes = db.Column(db.Integer)
    simule = db.Column(db.Boolean, nullable=False, default=False)
    statut = db.Column(db.String(24), nullable=False, index=True)
    note = db.Column(db.String(300), nullable=False, default="")
    motif = db.Column(db.String(300), nullable=False, default="")
    commentaire = db.Column(db.String(500), nullable=False, default="")
    decide_par_id = db.Column(db.ForeignKey("user.id", ondelete="SET NULL"))
    decide_le = db.Column(db.DateTime)
    a_revoir = db.Column(db.Boolean, nullable=False, default=False)      # nouveau pointage recu apres la decision
    user = db.relationship("User", foreign_keys=[user_id])
    decide_par = db.relationship("User", foreign_keys=[decide_par_id])
    __table_args__ = (db.UniqueConstraint("user_id", "date", name="uq_check_jour"),)

    @property
    def libelle(self):
        return STATUTS_CONTROLE[self.statut]


class AttendanceCorrection(db.Model):
    """Historique complet des changements d'une journee."""
    __tablename__ = "attendance_correction"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, index=True)
    geste = db.Column(db.String(60), nullable=False)
    avant = db.Column(db.String(200), nullable=False, default="")
    apres = db.Column(db.String(200), nullable=False, default="")
    motif = db.Column(db.String(300), nullable=False, default="")
    auteur_id = db.Column(db.ForeignKey("user.id", ondelete="SET NULL"))
    auteur = db.Column(db.String(160), nullable=False, default="Système")
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant)


class AdminSignature(db.Model):
    """Signature visuelle d'un administrateur. Les images restent dans le dossier prive."""
    __tablename__ = "admin_signature"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, unique=True)
    nom = db.Column(db.String(120), nullable=False)
    fonction = db.Column(db.String(120), nullable=False)
    fichier = db.Column(db.String(60))
    cachet = db.Column(db.String(60))
    autorisee_le = db.Column(db.DateTime)
    modifiee_le = db.Column(db.DateTime, nullable=False, default=maintenant, onupdate=maintenant)
    user = db.relationship("User", backref=db.backref("signature", uselist=False, cascade="all, delete-orphan"))

    @property
    def utilisable(self):
        return bool(self.fichier and self.autorisee_le)


class SignedDocument(db.Model):
    """PDF produit par l'application. Son empreinte permet de detecter toute modification."""
    __tablename__ = "signed_document"
    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(40), nullable=False, unique=True)
    jeton = db.Column(db.String(40), nullable=False, unique=True)
    genre = db.Column(db.String(12), nullable=False, index=True)
    titre = db.Column(db.String(160), nullable=False)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="SET NULL"), index=True)      # employe concerne
    objet_id = db.Column(db.Integer, index=True)
    fichier = db.Column(db.String(60), nullable=False, default="")
    empreinte = db.Column(db.String(64), nullable=False, default="", index=True)
    signataire_id = db.Column(db.ForeignKey("user.id", ondelete="SET NULL"))
    signataire_nom = db.Column(db.String(120), nullable=False, default="")
    signataire_fonction = db.Column(db.String(120), nullable=False, default="")
    signe = db.Column(db.Boolean, nullable=False, default=False)          # signature visuelle apposee
    certificat = db.Column(db.String(64), nullable=False, default="")     # empreinte du certificat du sceau numerique
    remplace = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant, index=True)
    user = db.relationship("User", foreign_keys=[user_id])

    @property
    def libelle_genre(self):
        return GENRES_DOCUMENT[self.genre]


class LeaveDecision(db.Model):
    """Trace de chaque decision sur un conge."""
    __tablename__ = "leave_decision"
    id = db.Column(db.Integer, primary_key=True)
    leave_id = db.Column(db.ForeignKey("leave_request.id", ondelete="CASCADE"), nullable=False, index=True)
    admin_id = db.Column(db.ForeignKey("user.id", ondelete="SET NULL"))
    admin_nom = db.Column(db.String(160), nullable=False)
    decision = db.Column(db.String(12), nullable=False)
    motif = db.Column(db.String(500), nullable=False, default="")
    document_id = db.Column(db.ForeignKey("signed_document.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=maintenant)
    demande = db.relationship("LeaveRequest", backref=db.backref("decisions", cascade="all, delete-orphan"))
    document = db.relationship("SignedDocument")
