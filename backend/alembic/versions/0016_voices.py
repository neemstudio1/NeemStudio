"""Voix séparées des talents.

- voices : bibliothèque de voix commune à tous les espaces ;
- project_voices : la voix de chaque rôle d'un projet ;
- media.voice_id : l'extrait d'une voix ;
- talents : plus de voix ni de langues, gender en plus. Les extraits de voix des talents
  disparaissent.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-27 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SLOTS = (
    "'portrait', 'face', 'three_quarter', 'profile', 'full_body', 'expression_1', 'expression_2',"
    " 'expression_3', 'expression_4', 'expression_5', 'expression_6'"
)


def _now(name: str) -> sa.Column[sa.DateTime]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "voices",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("gender", sa.String(length=10), nullable=True),
        sa.Column("age", sa.String(length=15), nullable=True),
        sa.Column("languages", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("accent", sa.String(length=40), nullable=True),
        sa.Column("use", sa.String(length=30), nullable=True),
        sa.Column("preview_url", sa.String(length=500), nullable=False),
        sa.Column("popularity", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("provider_voice_id", sa.String(length=80), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        _now("created_at"),
        _now("updated_at"),
        sa.CheckConstraint("gender IN ('female', 'male')", name=op.f("ck_voices_gender")),
        sa.CheckConstraint("age IN ('young', 'middle_aged', 'old')", name=op.f("ck_voices_age")),
        sa.CheckConstraint(
            "use IN ('conversational', 'narrative_story', 'social_media', 'advertisement',"
            " 'informative_educational', 'entertainment_tv', 'characters_animation')",
            name=op.f("ck_voices_use"),
        ),
        sa.CheckConstraint(
            "cardinality(languages) > 0", name=op.f("ck_voices_languages_not_empty")
        ),
        sa.CheckConstraint("popularity >= 0", name=op.f("ck_voices_popularity_positive")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_voices")),
        sa.UniqueConstraint("provider", "provider_voice_id", name=op.f("uq_voices_provider")),
    )
    op.create_index("ix_voices_languages", "voices", ["languages"], postgresql_using="gin")
    op.create_index(op.f("ix_voices_accent"), "voices", ["accent"])
    op.create_index(
        "ix_voices_popularity",
        "voices",
        [sa.text("popularity DESC")],
        postgresql_where=sa.text("is_active"),
    )
    op.create_table(
        "project_voices",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("role_key", sa.String(length=20), nullable=False),
        sa.Column("voice_id", sa.Uuid(), nullable=False),
        _now("created_at"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_voices_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["voice_id"],
            ["voices.id"],
            name=op.f("fk_project_voices_voice_id_voices"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("project_id", "role_key", name=op.f("pk_project_voices")),
    )
    op.create_index(op.f("ix_project_voices_voice_id"), "project_voices", ["voice_id"])
    op.execute("ALTER TABLE voices ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE project_voices ENABLE ROW LEVEL SECURITY")

    # ── Médias ──
    op.execute("DELETE FROM media WHERE talent_slot = 'voice_sample'")
    op.drop_constraint(op.f("ck_media_talent_slot"), "media", type_="check")
    op.create_check_constraint(op.f("ck_media_talent_slot"), "media", f"talent_slot IN ({SLOTS})")
    op.add_column("media", sa.Column("voice_id", sa.Uuid(), nullable=True))
    op.create_unique_constraint(op.f("uq_media_voice_id"), "media", ["voice_id"])
    op.create_foreign_key(
        op.f("fk_media_voice_id_voices"),
        "media",
        "voices",
        ["voice_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_check_constraint(
        op.f("ck_media_talent_or_voice"), "media", "voice_id IS NULL OR talent_id IS NULL"
    )

    # ── Talents ──
    op.add_column("talents", sa.Column("gender", sa.String(length=10), nullable=True))
    # Déduit de la description en anglais ; le seed fixe celui des talents publics.
    op.execute(
        r"UPDATE talents SET gender = CASE WHEN identity_prompt ~* '\y(woman|girl|lady|female)\y' "
        "THEN 'female' ELSE 'male' END"
    )
    op.alter_column("talents", "gender", nullable=False)
    op.create_check_constraint(op.f("ck_talents_gender"), "talents", "gender IN ('female', 'male')")
    op.drop_constraint(op.f("ck_talents_languages_not_empty"), "talents", type_="check")
    for column in ("languages", "voice_provider", "voice_id", "voice_label"):
        op.drop_column("talents", column)


def downgrade() -> None:
    op.add_column("talents", sa.Column("voice_label", sa.String(length=60), nullable=True))
    op.add_column("talents", sa.Column("voice_id", sa.String(length=80), nullable=True))
    op.add_column("talents", sa.Column("voice_provider", sa.String(length=40), nullable=True))
    op.add_column(
        "talents",
        sa.Column("languages", postgresql.ARRAY(sa.Text()), server_default="{FR}", nullable=False),
    )
    op.alter_column("talents", "languages", server_default=None)
    op.create_check_constraint(
        op.f("ck_talents_languages_not_empty"), "talents", "cardinality(languages) > 0"
    )
    op.drop_constraint(op.f("ck_talents_gender"), "talents", type_="check")
    op.drop_column("talents", "gender")

    op.execute("DELETE FROM media WHERE voice_id IS NOT NULL")
    op.drop_constraint(op.f("ck_media_talent_or_voice"), "media", type_="check")
    op.drop_constraint(op.f("fk_media_voice_id_voices"), "media", type_="foreignkey")
    op.drop_constraint(op.f("uq_media_voice_id"), "media", type_="unique")
    op.drop_column("media", "voice_id")
    op.drop_constraint(op.f("ck_media_talent_slot"), "media", type_="check")
    op.create_check_constraint(
        op.f("ck_media_talent_slot"), "media", f"talent_slot IN ({SLOTS}, 'voice_sample')"
    )

    op.drop_table("project_voices")
    op.drop_table("voices")
