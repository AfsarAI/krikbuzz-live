"""Create M6 AI tables: ai_commentary_cache, innings_summaries, and ai_usage_logs.

Revision ID: 20261226_0006
Revises: 20261226_0005
Create Date: 2026-12-26 14:48:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261226_0006"
down_revision: str | None = "20261226_0005"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_commentary_cache",
        sa.Column("cache_key", sa.String(length=128), nullable=False),
        sa.Column("commentary_text", sa.Text(), nullable=False),
        sa.Column("model_used", sa.String(length=100), nullable=False),
        sa.Column("hit_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "hit_count >= 0",
            name=op.f("ck_ai_commentary_cache_hit_count_non_negative"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(commentary_text)) >= 1",
            name=op.f("ck_ai_commentary_cache_commentary_text_non_empty"),
        ),
        sa.PrimaryKeyConstraint("cache_key", name=op.f("pk_ai_commentary_cache")),
    )

    op.create_table(
        "innings_summaries",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("innings_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("match_id", sa.String(length=64), nullable=False),
        sa.Column("cycle_number", sa.Integer(), nullable=False),
        sa.Column("innings_number", sa.SmallInteger(), nullable=False),
        sa.Column("highlights", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source", sa.String(length=24), nullable=False),
        sa.Column("model_used", sa.String(length=100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "cycle_number >= 1",
            name=op.f("ck_innings_summaries_cycle_positive"),
        ),
        sa.CheckConstraint(
            "innings_number IN (1, 2)",
            name=op.f("ck_innings_summaries_innings_number_valid"),
        ),
        sa.CheckConstraint(
            "source IN ('llm', 'template_fallback')",
            name=op.f("ck_innings_summaries_source_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["innings_id"],
            ["innings.id"],
            name=op.f("fk_innings_summaries_innings_id_innings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["match_id"],
            ["matches.id"],
            name=op.f("fk_innings_summaries_match_id_matches"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_innings_summaries")),
        sa.UniqueConstraint("innings_id", name=op.f("uq_innings_summaries_innings_id")),
    )
    op.create_index(
        "ix_innings_summaries_match_cycle",
        "innings_summaries",
        ["match_id", "cycle_number", "innings_number"],
        unique=False,
    )

    op.create_table(
        "ai_usage_logs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("task_type", sa.String(length=24), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("latency_ms", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "task_type IN ('commentary', 'ask', 'moderation', 'summary')",
            name=op.f("ck_ai_usage_logs_task_type_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('ok', 'timeout', 'rate_limited', 'error', "
            "'fallback', 'cache_hit', 'blocked')",
            name=op.f("ck_ai_usage_logs_status_valid"),
        ),
        sa.CheckConstraint(
            "latency_ms >= 0",
            name=op.f("ck_ai_usage_logs_latency_non_negative"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_usage_logs")),
    )
    op.create_index(
        "ix_ai_usage_logs_provider_model_created",
        "ai_usage_logs",
        ["provider", "model", sa.text("created_at DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_ai_usage_logs_provider_model_created", table_name="ai_usage_logs")
    op.drop_table("ai_usage_logs")
    op.drop_index("ix_innings_summaries_match_cycle", table_name="innings_summaries")
    op.drop_table("innings_summaries")
    op.drop_table("ai_commentary_cache")
