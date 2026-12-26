"""codes par email, verification en deux etapes, biographie et banniere

Revision ID: a1c7e2b94d10
Revises: 92837180f800
"""
from alembic import op
import sqlalchemy as sa

revision = "a1c7e2b94d10"
down_revision = "92837180f800"
branch_labels = None
depends_on = None


def upgrade():
    # Ajouts simples, sans recreer la table user : ses lignes liees ne risquent aucune suppression en cascade.
    op.add_column("user", sa.Column("banniere", sa.String(length=60), nullable=True))
    op.add_column("user", sa.Column("biographie", sa.String(length=500), nullable=False, server_default=""))
    op.add_column("user", sa.Column("double_facteur", sa.Boolean(), nullable=False, server_default="0"))
    op.create_table(
        "otp_code",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("motif", sa.String(length=20), nullable=False),
        sa.Column("empreinte", sa.String(length=255), nullable=False),
        sa.Column("essais", sa.Integer(), nullable=False),
        sa.Column("invalide", sa.Boolean(), nullable=False),
        sa.Column("expire_le", sa.DateTime(), nullable=False),
        sa.Column("consomme_le", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], name=op.f("fk_otp_code_user_id_user"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_otp_code")))
    op.create_index("ix_otp_code_user_motif", "otp_code", ["user_id", "motif", "created_at"])


def downgrade():
    op.drop_index("ix_otp_code_user_motif", table_name="otp_code")
    op.drop_table("otp_code")
    for colonne in ("double_facteur", "biographie", "banniere"):
        op.drop_column("user", colonne)
