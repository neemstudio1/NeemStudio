"""Choix du modèle, crédits entiers et qualité vidéo.

- ai_models : usages image_edit et video_ref (à la place de video), prix à la seconde ou à
  l'appel (à la place de « 5 s de vidéo »), quality, credit_cost à 4 décimales (taux interne) ;
- projects.video_quality ;
- jobs, credit_accounts, credit_ledger : montants en crédits entiers.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-27 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

QUALITIES = "('360p', '480p', '720p', '1080p', '4k')"
AMOUNTS = {
    "jobs": ("credits_estimated", "credits_charged"),
    "credit_accounts": ("balance", "reserved"),
    "credit_ledger": ("delta_balance", "delta_reserved", "balance_after", "reserved_after"),
}


def _convert(type_: str, using: str) -> None:
    """Change le type des montants. Toutes les colonnes d'une table dans la même instruction :
    entre deux conversions, les règles du journal (débit = réservation) seraient enfreintes."""
    for table, columns in AMOUNTS.items():
        changes = ", ".join(
            f"ALTER COLUMN {column} TYPE {type_} USING {using.format(column)}" for column in columns
        )
        op.execute(f"ALTER TABLE {table} {changes}")


def upgrade() -> None:
    # ── Modèles d'IA ──
    op.drop_constraint(op.f("ck_ai_models_kind"), "ai_models", type_="check")
    op.drop_constraint(op.f("ck_ai_models_pricing_unit"), "ai_models", type_="check")
    op.add_column("ai_models", sa.Column("quality", sa.String(length=5), nullable=True))
    op.alter_column(
        "ai_models",
        "credit_cost",
        type_=sa.Numeric(10, 4),
        existing_type=sa.Numeric(10, 2),
        existing_nullable=False,
    )
    # Les anciens modèles vidéo n'ont pas de qualité : le seed les remplace, on les désactive.
    op.execute(
        "UPDATE ai_models SET kind = 'video_ref', pricing_unit = 'per_second', "
        "credit_cost = credit_cost / 5, is_active = false WHERE kind = 'video'"
    )
    op.create_check_constraint(
        op.f("ck_ai_models_kind"),
        "ai_models",
        "kind IN ('llm', 'image', 'image_edit', 'video_ref', 'tts', 'lipsync')",
    )
    op.create_check_constraint(
        op.f("ck_ai_models_pricing_unit"),
        "ai_models",
        "pricing_unit IN "
        "('per_image', 'per_second', 'per_call', 'per_1000_chars', 'per_1000_tokens')",
    )
    op.create_check_constraint(op.f("ck_ai_models_quality"), "ai_models", f"quality IN {QUALITIES}")

    # ── Projets ──
    op.add_column(
        "projects",
        sa.Column("video_quality", sa.String(length=5), server_default="720p", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_projects_video_quality"), "projects", f"video_quality IN {QUALITIES}"
    )

    # ── Crédits entiers : arrondis à l'entier supérieur, réservations et débits compris ──
    _convert("integer", "(sign({0}) * ceil(abs({0})))::integer")
    # Arrondis un à un, les mouvements ne donnent plus forcément le solde : on le recalcule depuis
    # le journal (en ajout seul : son déclencheur est suspendu le temps de cette transaction).
    op.execute("ALTER TABLE credit_ledger DISABLE TRIGGER credit_ledger_append_only")
    op.execute("""
        UPDATE credit_ledger l SET balance_after = t.balance, reserved_after = t.reserved
        FROM (
            SELECT id,
                sum(delta_balance) OVER w AS balance,
                sum(delta_reserved) OVER w AS reserved
            FROM credit_ledger
            WINDOW w AS (PARTITION BY workspace_id ORDER BY created_at, id)
        ) t
        WHERE t.id = l.id
    """)
    op.execute("ALTER TABLE credit_ledger ENABLE TRIGGER credit_ledger_append_only")
    op.execute("""
        UPDATE credit_accounts a SET balance = t.balance, reserved = t.reserved
        FROM (
            SELECT workspace_id, sum(delta_balance) AS balance, sum(delta_reserved) AS reserved
            FROM credit_ledger GROUP BY workspace_id
        ) t
        WHERE t.workspace_id = a.workspace_id
    """)


def downgrade() -> None:
    _convert("numeric(12, 2)", "{0}")

    op.drop_constraint(op.f("ck_projects_video_quality"), "projects", type_="check")
    op.drop_column("projects", "video_quality")

    for column in ("quality", "pricing_unit", "kind"):
        op.drop_constraint(op.f(f"ck_ai_models_{column}"), "ai_models", type_="check")
    # Les usages et unités ajoutés n'existent plus : l'ancien plus proche, prix ramené à 5 s.
    op.execute(
        "UPDATE ai_models SET kind = 'video', pricing_unit = 'per_5s_video', "
        "credit_cost = credit_cost * 5 WHERE kind = 'video_ref'"
    )
    op.execute("UPDATE ai_models SET kind = 'image' WHERE kind = 'image_edit'")
    op.execute(
        "UPDATE ai_models SET pricing_unit = 'per_1000_tokens' WHERE pricing_unit = 'per_call'"
    )
    op.alter_column(
        "ai_models",
        "credit_cost",
        type_=sa.Numeric(10, 2),
        existing_type=sa.Numeric(10, 4),
        existing_nullable=False,
    )
    op.drop_column("ai_models", "quality")
    op.create_check_constraint(
        op.f("ck_ai_models_kind"),
        "ai_models",
        "kind IN ('llm', 'image', 'video', 'tts', 'lipsync')",
    )
    op.create_check_constraint(
        op.f("ck_ai_models_pricing_unit"),
        "ai_models",
        "pricing_unit IN ('per_image', 'per_5s_video', 'per_1000_chars', 'per_1000_tokens')",
    )
