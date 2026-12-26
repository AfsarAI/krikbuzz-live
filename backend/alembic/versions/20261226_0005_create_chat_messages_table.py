"""Create chat_messages table with moderation and length integrity constraints.

Revision ID: 20261226_0005
Revises: 20261225_0004
Create Date: 2026-12-26 04:15:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261226_0005"
down_revision: str | None = "20261225_0004"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.create_table(
        "chat_messages",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("match_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("display_name_snapshot", sa.String(length=100), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "moderation_status",
            sa.String(length=24),
            server_default=sa.text("'rule_passed'"),
            nullable=False,
        ),
        sa.Column("is_visible", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(text) BETWEEN 1 AND 500",
            name=op.f("ck_chat_messages_text_length"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(display_name_snapshot)) >= 1",
            name=op.f("ck_chat_messages_display_name_non_empty"),
        ),
        sa.CheckConstraint(
            "moderation_status IN ('approved', 'rule_passed')",
            name=op.f("ck_chat_messages_moderation_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["match_id"],
            ["matches.id"],
            name=op.f("fk_chat_messages_match_id_matches"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_chat_messages_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_messages")),
    )
    op.create_index(
        "ix_chat_messages_match_created_id",
        "chat_messages",
        ["match_id", "created_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_chat_messages_match_created_id", table_name="chat_messages")
    op.drop_table("chat_messages")
