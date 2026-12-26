"""Create predictions and over_settlements tables with integrity constraints.

Revision ID: 20261225_0004
Revises: 20261225_0003
Create Date: 2026-12-25 13:40:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20261225_0004"
down_revision: str | Sequence[str] | None = "20261225_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "predictions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("match_id", sa.String(length=64), nullable=False),
        sa.Column("cycle_number", sa.Integer(), nullable=False),
        sa.Column("innings_number", sa.SmallInteger(), nullable=False),
        sa.Column("over_number", sa.SmallInteger(), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("bucket", sa.String(length=8), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("actual_runs", sa.Integer(), nullable=True),
        sa.Column("points_awarded", sa.SmallInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("cycle_number >= 1", name=op.f("ck_predictions_cycle_positive")),
        sa.CheckConstraint(
            "innings_number IN (1, 2)",
            name=op.f("ck_predictions_innings_number_valid"),
        ),
        sa.CheckConstraint("over_number >= 1", name=op.f("ck_predictions_over_number_positive")),
        sa.CheckConstraint(
            "bucket IN ('0-5', '6-10', '11+')",
            name=op.f("ck_predictions_bucket_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'scored', 'void')",
            name=op.f("ck_predictions_status_valid"),
        ),
        sa.CheckConstraint(
            "(status = 'pending' AND actual_runs IS NULL AND points_awarded IS NULL "
            "AND scored_at IS NULL) "
            "OR (status = 'scored' AND actual_runs IS NOT NULL AND actual_runs >= 0 "
            "AND points_awarded IN (0, 3, 10) AND scored_at IS NOT NULL) "
            "OR (status = 'void' AND actual_runs IS NULL AND points_awarded IS NULL "
            "AND scored_at IS NOT NULL)",
            name=op.f("ck_predictions_state_consistent"),
        ),
        sa.ForeignKeyConstraint(
            ["match_id"],
            ["matches.id"],
            name=op.f("fk_predictions_match_id_matches"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_predictions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["match_id", "cycle_number", "innings_number"],
            ["innings.match_id", "innings.cycle_number", "innings.innings_number"],
            name=op.f("fk_predictions_innings_context"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_predictions")),
        sa.UniqueConstraint(
            "match_id",
            "cycle_number",
            "innings_number",
            "over_number",
            "user_id",
            name="uq_predictions_user_over",
        ),
    )
    op.create_index(
        "ix_predictions_settlement_lookup",
        "predictions",
        ["match_id", "status", "cycle_number", "innings_number", "over_number"],
    )
    op.create_index(
        "ix_predictions_leaderboard_scored",
        "predictions",
        ["match_id", "user_id", "points_awarded"],
        postgresql_where=sa.text("status = 'scored'"),
    )
    op.create_index(
        "ix_predictions_user_history",
        "predictions",
        ["match_id", "user_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_predictions_leaderboard_cycle",
        "predictions",
        ["match_id", "cycle_number", "user_id"],
        postgresql_where=sa.text("status = 'scored'"),
    )

    op.create_table(
        "over_settlements",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("match_id", sa.String(length=64), nullable=False),
        sa.Column("innings_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cycle_number", sa.Integer(), nullable=False),
        sa.Column("innings_number", sa.SmallInteger(), nullable=False),
        sa.Column("over_number", sa.SmallInteger(), nullable=False),
        sa.Column("actual_runs", sa.Integer(), nullable=False),
        sa.Column("winning_bucket", sa.String(length=8), nullable=False),
        sa.Column("deliveries_count", sa.SmallInteger(), nullable=False),
        sa.Column("legal_balls", sa.SmallInteger(), nullable=False),
        sa.Column("settlement_reason", sa.String(length=24), nullable=False),
        # Intentionally no FK to deliveries so retention pruning never breaks settlements.
        sa.Column("trigger_seq", sa.BigInteger(), nullable=False),
        sa.Column(
            "predictions_scored",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "settled_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("cycle_number >= 1", name=op.f("ck_over_settlements_cycle_positive")),
        sa.CheckConstraint(
            "innings_number IN (1, 2)",
            name=op.f("ck_over_settlements_innings_number_valid"),
        ),
        sa.CheckConstraint(
            "over_number >= 1",
            name=op.f("ck_over_settlements_over_number_positive"),
        ),
        sa.CheckConstraint(
            "actual_runs >= 0",
            name=op.f("ck_over_settlements_actual_runs_non_negative"),
        ),
        sa.CheckConstraint(
            "winning_bucket IN ('0-5', '6-10', '11+')",
            name=op.f("ck_over_settlements_winning_bucket_valid"),
        ),
        sa.CheckConstraint(
            "deliveries_count >= 1",
            name=op.f("ck_over_settlements_deliveries_count_positive"),
        ),
        sa.CheckConstraint(
            "legal_balls BETWEEN 0 AND 6",
            name=op.f("ck_over_settlements_legal_balls_range"),
        ),
        sa.CheckConstraint(
            "settlement_reason IN ('over_completed', 'innings_completed')",
            name=op.f("ck_over_settlements_settlement_reason_valid"),
        ),
        sa.CheckConstraint(
            "trigger_seq >= 1",
            name=op.f("ck_over_settlements_trigger_seq_positive"),
        ),
        sa.CheckConstraint(
            "predictions_scored >= 0",
            name=op.f("ck_over_settlements_predictions_scored_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["innings_id"],
            ["innings.id"],
            name=op.f("fk_over_settlements_innings_id_innings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["match_id"],
            ["matches.id"],
            name=op.f("fk_over_settlements_match_id_matches"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["match_id", "cycle_number", "innings_number"],
            ["innings.match_id", "innings.cycle_number", "innings.innings_number"],
            name=op.f("fk_over_settlements_innings_context"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_over_settlements")),
        sa.UniqueConstraint(
            "match_id",
            "cycle_number",
            "innings_number",
            "over_number",
            name="uq_over_settlements_context",
        ),
        sa.UniqueConstraint(
            "innings_id",
            "over_number",
            name="uq_over_settlements_innings_over",
        ),
    )
    op.create_index(
        "ix_over_settlements_match_settled",
        "over_settlements",
        ["match_id", sa.text("settled_at DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_over_settlements_match_settled", table_name="over_settlements")
    op.drop_table("over_settlements")
    op.drop_index("ix_predictions_leaderboard_cycle", table_name="predictions")
    op.drop_index("ix_predictions_user_history", table_name="predictions")
    op.drop_index("ix_predictions_leaderboard_scored", table_name="predictions")
    op.drop_index("ix_predictions_settlement_lookup", table_name="predictions")
    op.drop_table("predictions")
