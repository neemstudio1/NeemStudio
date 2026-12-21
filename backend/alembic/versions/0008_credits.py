"""Crédits : un compte par espace et un journal des mouvements, en ajout seul.

Les espaces existants reçoivent leur compte ; les espaces personnels, leurs crédits de bienvenue.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-21 06:45:41.208126
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Valeur de WELCOME_CREDITS au moment de cette migration.
WELCOME_CREDITS = 50

# L'API se connecte en propriétaire des tables : des droits SQL ne l'arrêteraient pas, un
# déclencheur si. Deux exceptions, que la base fait elle-même :
# - DELETE quand l'espace n'existe plus (ON DELETE CASCADE) ; un job ne se supprime donc pas
#   seul tant qu'il a des lignes ;
# - UPDATE qui ne fait que vider created_by (compte de l'administrateur supprimé).
APPEND_ONLY = (
    """
CREATE FUNCTION credit_ledger_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF NOT EXISTS (SELECT 1 FROM workspaces WHERE id = OLD.workspace_id) THEN
            RETURN OLD;
        END IF;
    ELSIF NEW.created_by IS NULL AND OLD.created_by IS NOT NULL
        AND to_jsonb(NEW) - 'created_by' = to_jsonb(OLD) - 'created_by' THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'credit_ledger : journal en ajout seul, % refusé', TG_OP
        USING ERRCODE = 'restrict_violation';
END
$$
""",
    """
CREATE TRIGGER credit_ledger_append_only
    BEFORE UPDATE OR DELETE ON credit_ledger
    FOR EACH ROW EXECUTE FUNCTION credit_ledger_append_only()
""",
)

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "credit_accounts",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column(
            "balance",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "reserved",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "balance - reserved >= 0", name=op.f("ck_credit_accounts_available_positive")
        ),
        sa.CheckConstraint("reserved >= 0", name=op.f("ck_credit_accounts_reserved_positive")),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_credit_accounts_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_credit_accounts")),
    )
    op.create_table(
        "credit_ledger",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("entry_type", sa.String(length=20), nullable=False),
        sa.Column("delta_balance", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("delta_reserved", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("balance_after", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("reserved_after", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("job_run", sa.SmallInteger(), nullable=True),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.String(length=200), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(entry_type IN ('reserve', 'capture', 'release'))"
            " = (job_id IS NOT NULL AND job_run IS NOT NULL)",
            name=op.f("ck_credit_ledger_job"),
        ),
        sa.CheckConstraint(
            "(entry_type IN ('welcome', 'grant', 'refund')"
            " AND delta_balance > 0 AND delta_reserved = 0)"
            " OR (entry_type = 'reserve' AND delta_balance = 0 AND delta_reserved > 0)"
            " OR (entry_type = 'capture' AND delta_balance < 0 AND delta_reserved = delta_balance)"
            " OR (entry_type = 'release' AND delta_balance = 0 AND delta_reserved < 0)",
            name=op.f("ck_credit_ledger_amounts"),
        ),
        sa.CheckConstraint(
            "entry_type IN ('welcome', 'grant', 'reserve', 'capture', 'release', 'refund')",
            name=op.f("ck_credit_ledger_entry_type"),
        ),
        sa.CheckConstraint(
            "job_run IS NULL OR job_run > 0", name=op.f("ck_credit_ledger_job_run_positive")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_credit_ledger_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_credit_ledger_job_id_jobs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_credit_ledger_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_credit_ledger")),
        sa.UniqueConstraint(
            "job_id", "job_run", "entry_type", name=op.f("uq_credit_ledger_job_id")
        ),
    )
    op.create_index(
        "ix_credit_ledger_workspace_id_created_at",
        "credit_ledger",
        ["workspace_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "uq_credit_ledger_welcome",
        "credit_ledger",
        ["workspace_id"],
        unique=True,
        postgresql_where=sa.text("entry_type = 'welcome'"),
    )
    for statement in APPEND_ONLY:
        op.execute(statement)
    op.execute("ALTER TABLE credit_accounts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE credit_ledger ENABLE ROW LEVEL SECURITY")

    op.execute(
        f"""
        INSERT INTO credit_accounts (workspace_id, balance)
        SELECT id, CASE WHEN kind = 'personal' THEN {WELCOME_CREDITS} ELSE 0 END FROM workspaces
        """
    )
    op.execute(
        f"""
        INSERT INTO credit_ledger (workspace_id, entry_type, delta_balance, delta_reserved,
                                   balance_after, reserved_after, reason)
        SELECT id, 'welcome', {WELCOME_CREDITS}, 0, {WELCOME_CREDITS}, 0, 'Crédits de bienvenue'
        FROM workspaces WHERE kind = 'personal'
        """
    )


def downgrade() -> None:
    op.drop_index(
        "uq_credit_ledger_welcome",
        table_name="credit_ledger",
        postgresql_where=sa.text("entry_type = 'welcome'"),
    )
    op.drop_index("ix_credit_ledger_workspace_id_created_at", table_name="credit_ledger")
    op.drop_table("credit_ledger")
    op.drop_table("credit_accounts")
    op.execute("DROP FUNCTION credit_ledger_append_only()")
