"""double pointage pauses signatures

Revision ID: d8b2f6417e30
Revises: c3f0a91be7d2
Create Date: 2026-12-26 02:11:03.220007

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd8b2f6417e30'
down_revision = 'c3f0a91be7d2'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('biometric_device',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('nom', sa.String(length=80), nullable=False),
    sa.Column('genre', sa.String(length=12), nullable=False),
    sa.Column('emplacement', sa.String(length=120), nullable=False),
    sa.Column('adresse_ip', sa.String(length=45), nullable=False),
    sa.Column('port', sa.Integer(), nullable=False),
    sa.Column('cle_communication', sa.Integer(), nullable=False),
    sa.Column('synchro_auto', sa.Boolean(), nullable=False),
    sa.Column('actif', sa.Boolean(), nullable=False),
    sa.Column('etat', sa.String(length=12), nullable=False),
    sa.Column('numero_serie', sa.String(length=60), nullable=False),
    sa.Column('derniere_erreur', sa.String(length=300), nullable=False),
    sa.Column('dernier_essai', sa.DateTime(), nullable=True),
    sa.Column('derniere_synchro', sa.DateTime(), nullable=True),
    sa.Column('tampon', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_biometric_device')),
    sa.UniqueConstraint('nom', name=op.f('uq_biometric_device_nom'))
    )
    op.create_table('admin_signature',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('nom', sa.String(length=120), nullable=False),
    sa.Column('fonction', sa.String(length=120), nullable=False),
    sa.Column('fichier', sa.String(length=60), nullable=True),
    sa.Column('cachet', sa.String(length=60), nullable=True),
    sa.Column('autorisee_le', sa.DateTime(), nullable=True),
    sa.Column('modifiee_le', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('fk_admin_signature_user_id_user'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_admin_signature')),
    sa.UniqueConstraint('user_id', name=op.f('uq_admin_signature_user_id'))
    )
    op.create_table('attendance_check',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('date', sa.Date(), nullable=False),
    sa.Column('app_arrivee', sa.DateTime(), nullable=True),
    sa.Column('app_depart', sa.DateTime(), nullable=True),
    sa.Column('bio_arrivee', sa.DateTime(), nullable=True),
    sa.Column('bio_depart', sa.DateTime(), nullable=True),
    sa.Column('ecart_minutes', sa.Integer(), nullable=True),
    sa.Column('simule', sa.Boolean(), nullable=False),
    sa.Column('statut', sa.String(length=24), nullable=False),
    sa.Column('note', sa.String(length=300), nullable=False),
    sa.Column('motif', sa.String(length=300), nullable=False),
    sa.Column('commentaire', sa.String(length=500), nullable=False),
    sa.Column('decide_par_id', sa.Integer(), nullable=True),
    sa.Column('decide_le', sa.DateTime(), nullable=True),
    sa.Column('a_revoir', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['decide_par_id'], ['user.id'], name=op.f('fk_attendance_check_decide_par_id_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('fk_attendance_check_user_id_user'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_attendance_check')),
    sa.UniqueConstraint('user_id', 'date', name='uq_check_jour')
    )
    op.create_index(op.f('ix_attendance_check_date'), 'attendance_check', ['date'], unique=False)
    op.create_index(op.f('ix_attendance_check_statut'), 'attendance_check', ['statut'], unique=False)

    op.create_table('attendance_correction',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('date', sa.Date(), nullable=False),
    sa.Column('geste', sa.String(length=60), nullable=False),
    sa.Column('avant', sa.String(length=200), nullable=False),
    sa.Column('apres', sa.String(length=200), nullable=False),
    sa.Column('motif', sa.String(length=300), nullable=False),
    sa.Column('auteur_id', sa.Integer(), nullable=True),
    sa.Column('auteur', sa.String(length=160), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['auteur_id'], ['user.id'], name=op.f('fk_attendance_correction_auteur_id_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('fk_attendance_correction_user_id_user'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_attendance_correction'))
    )
    op.create_index(op.f('ix_attendance_correction_date'), 'attendance_correction', ['date'], unique=False)
    op.create_index(op.f('ix_attendance_correction_user_id'), 'attendance_correction', ['user_id'], unique=False)

    op.create_table('attendance_event',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('device_id', sa.Integer(), nullable=True),
    sa.Column('source', sa.String(length=12), nullable=False),
    sa.Column('identifiant', sa.String(length=40), nullable=False),
    sa.Column('instant', sa.DateTime(), nullable=False),
    sa.Column('sens', sa.String(length=10), nullable=False),
    sa.Column('cle', sa.String(length=120), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['biometric_device.id'], name=op.f('fk_attendance_event_device_id_biometric_device'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('fk_attendance_event_user_id_user'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_attendance_event')),
    sa.UniqueConstraint('cle', name=op.f('uq_attendance_event_cle'))
    )
    op.create_index(op.f('ix_attendance_event_device_id'), 'attendance_event', ['device_id'], unique=False)
    op.create_index(op.f('ix_attendance_event_instant'), 'attendance_event', ['instant'], unique=False)
    op.create_index(op.f('ix_attendance_event_user_id'), 'attendance_event', ['user_id'], unique=False)

    op.create_table('biometric_credential',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('identifiant', sa.String(length=40), nullable=False),
    sa.Column('consentement_le', sa.DateTime(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['biometric_device.id'], name=op.f('fk_biometric_credential_device_id_biometric_device'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('fk_biometric_credential_user_id_user'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_biometric_credential')),
    sa.UniqueConstraint('device_id', 'identifiant', name='uq_credential_identifiant'),
    sa.UniqueConstraint('device_id', 'user_id', name='uq_credential_personne')
    )
    op.create_table('break',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('date', sa.Date(), nullable=False),
    sa.Column('debut', sa.DateTime(), nullable=False),
    sa.Column('fin', sa.DateTime(), nullable=True),
    sa.Column('minutes', sa.Integer(), nullable=False),
    sa.Column('genre', sa.String(length=16), nullable=False),
    sa.Column('motif', sa.String(length=200), nullable=False),
    sa.Column('remuneree', sa.Boolean(), nullable=False),
    sa.Column('statut', sa.String(length=12), nullable=False),
    sa.CheckConstraint('fin IS NULL OR fin >= debut', name=op.f('ck_break_ordre')),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('fk_break_user_id_user'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_break'))
    )
    op.create_index(op.f('ix_break_date'), 'break', ['date'], unique=False)
    op.create_index(op.f('ix_break_statut'), 'break', ['statut'], unique=False)
    op.create_index('uq_break_en_cours', 'break', ['user_id'], unique=True, sqlite_where=sa.text("statut = 'en_cours'"))

    op.create_table('signed_document',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('reference', sa.String(length=40), nullable=False),
    sa.Column('jeton', sa.String(length=40), nullable=False),
    sa.Column('genre', sa.String(length=12), nullable=False),
    sa.Column('titre', sa.String(length=160), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('objet_id', sa.Integer(), nullable=True),
    sa.Column('fichier', sa.String(length=60), nullable=False),
    sa.Column('empreinte', sa.String(length=64), nullable=False),
    sa.Column('signataire_id', sa.Integer(), nullable=True),
    sa.Column('signataire_nom', sa.String(length=120), nullable=False),
    sa.Column('signataire_fonction', sa.String(length=120), nullable=False),
    sa.Column('signe', sa.Boolean(), nullable=False),
    sa.Column('certificat', sa.String(length=64), nullable=False),
    sa.Column('remplace', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['signataire_id'], ['user.id'], name=op.f('fk_signed_document_signataire_id_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('fk_signed_document_user_id_user'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_signed_document')),
    sa.UniqueConstraint('jeton', name=op.f('uq_signed_document_jeton')),
    sa.UniqueConstraint('reference', name=op.f('uq_signed_document_reference'))
    )
    op.create_index(op.f('ix_signed_document_created_at'), 'signed_document', ['created_at'], unique=False)
    op.create_index(op.f('ix_signed_document_empreinte'), 'signed_document', ['empreinte'], unique=False)
    op.create_index(op.f('ix_signed_document_genre'), 'signed_document', ['genre'], unique=False)
    op.create_index(op.f('ix_signed_document_objet_id'), 'signed_document', ['objet_id'], unique=False)
    op.create_index(op.f('ix_signed_document_user_id'), 'signed_document', ['user_id'], unique=False)

    op.create_table('leave_decision',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('leave_id', sa.Integer(), nullable=False),
    sa.Column('admin_id', sa.Integer(), nullable=True),
    sa.Column('admin_nom', sa.String(length=160), nullable=False),
    sa.Column('decision', sa.String(length=12), nullable=False),
    sa.Column('motif', sa.String(length=500), nullable=False),
    sa.Column('document_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['admin_id'], ['user.id'], name=op.f('fk_leave_decision_admin_id_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['document_id'], ['signed_document.id'], name=op.f('fk_leave_decision_document_id_signed_document'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['leave_id'], ['leave_request.id'], name=op.f('fk_leave_decision_leave_id_leave_request'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_leave_decision'))
    )
    op.create_index(op.f('ix_leave_decision_leave_id'), 'leave_decision', ['leave_id'], unique=False)

    # Colonnes ajoutees sans recreer les tables existantes : aucune ligne n'est recopiee ni effacee.
    for ajout in (
            "absence ADD COLUMN commentaire_employe VARCHAR(500) DEFAULT '' NOT NULL",
            "absence ADD COLUMN limite_justification DATE",
            "absence ADD COLUMN justifie_le DATETIME",
            "absence ADD COLUMN anomalie VARCHAR(300) DEFAULT '' NOT NULL",
            "absence ADD COLUMN confirmee_le DATETIME",
            "absence ADD COLUMN confirmee_par_id INTEGER CONSTRAINT fk_absence_confirmee_par_id_user REFERENCES user(id) ON DELETE SET NULL",
            "activity_log ADD COLUMN donnees TEXT DEFAULT '' NOT NULL",
            "email_log ADD COLUMN document_id INTEGER CONSTRAINT fk_email_log_document_id_signed_document REFERENCES signed_document(id) ON DELETE SET NULL",
            "user ADD COLUMN suspendu BOOLEAN DEFAULT 0 NOT NULL",
            "user ADD COLUMN permissions VARCHAR(120) DEFAULT '*' NOT NULL",
            "work_schedule ADD COLUMN ramadan BOOLEAN DEFAULT 0 NOT NULL"):
        op.execute(f"ALTER TABLE {ajout}")


def downgrade():
    # Revenir en arriere supprime les donnees propres a la V3 : restaurez plutot une sauvegarde.
    for table in ("leave_decision", "break", "biometric_credential", "attendance_event", "attendance_correction", "attendance_check", "admin_signature",
                  "biometric_device"):
        op.drop_table(table)
    with op.batch_alter_table("work_schedule") as lot:
        lot.drop_column("ramadan")
    with op.batch_alter_table("user") as lot:
        lot.drop_column("permissions")
        lot.drop_column("suspendu")
    with op.batch_alter_table("email_log") as lot:
        lot.drop_column("document_id")
    with op.batch_alter_table("activity_log") as lot:
        lot.drop_column("donnees")
    with op.batch_alter_table("absence") as lot:
        for colonne in ("confirmee_par_id", "confirmee_le", "anomalie", "justifie_le", "limite_justification", "commentaire_employe"):
            lot.drop_column(colonne)
    op.drop_table("signed_document")
