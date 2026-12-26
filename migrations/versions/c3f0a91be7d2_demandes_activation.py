"""decisions de l'administrateur sur les demandes de compte

Revision ID: c3f0a91be7d2
Revises: a1c7e2b94d10
"""
from alembic import op
import sqlalchemy as sa

revision = "c3f0a91be7d2"
down_revision = "a1c7e2b94d10"
branch_labels = None
depends_on = None


def upgrade():
    # Une table de plus : aucun compte existant n'est lu ni modifie.
    op.create_table(
        "account_decision",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("admin_id", sa.Integer(), nullable=True),
        sa.Column("admin_nom", sa.String(length=160), nullable=False),
        sa.Column("decision", sa.String(length=10), nullable=False),
        sa.Column("motif", sa.String(length=250), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("decision IN ('acceptee','refusee')", name=op.f("ck_account_decision_decision")),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], name=op.f("fk_account_decision_user_id_user"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["admin_id"], ["user.id"], name=op.f("fk_account_decision_admin_id_user"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_account_decision")))
    op.create_index(op.f("ix_account_decision_user_id"), "account_decision", ["user_id"])


def downgrade():
    op.drop_table("account_decision")
