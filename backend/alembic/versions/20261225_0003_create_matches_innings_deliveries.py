"""Create matches, innings, and deliveries tables with cricket integrity constraints.

Revision ID: 20261225_0003
Revises: 20261223_0002
Create Date: 2026-12-25 12:30:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20261225_0003"
down_revision: str | Sequence[str] | None = "20261223_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "matches",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("team_a", sa.String(length=64), nullable=False),
        sa.Column("team_b", sa.String(length=64), nullable=False),
        sa.Column(
            "overs_per_innings",
            sa.SmallInteger(),
            server_default=sa.text("10"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'scheduled'"),
            nullable=False,
        ),
        sa.Column(
            "current_cycle",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "current_innings_number",
            sa.SmallInteger(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "current_seq",
            sa.BigInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "is_demo",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "simulator_enabled",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "simulator_interval_ms",
            sa.Integer(),
            server_default=sa.text("3000"),
            nullable=False,
        ),
        sa.Column("last_ball_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(btrim(id)) BETWEEN 1 AND 64",
            name=op.f("ck_matches_id_non_empty"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(title)) BETWEEN 1 AND 160",
            name=op.f("ck_matches_title_non_empty"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(team_a)) BETWEEN 1 AND 64",
            name=op.f("ck_matches_team_a_non_empty"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(team_b)) BETWEEN 1 AND 64",
            name=op.f("ck_matches_team_b_non_empty"),
        ),
        sa.CheckConstraint(
            "lower(btrim(team_a)) <> lower(btrim(team_b))",
            name=op.f("ck_matches_teams_distinct"),
        ),
        sa.CheckConstraint(
            "overs_per_innings BETWEEN 1 AND 50",
            name=op.f("ck_matches_overs_range"),
        ),
        sa.CheckConstraint(
            "status IN ('scheduled', 'live', 'innings_break', 'completed')",
            name=op.f("ck_matches_status_valid"),
        ),
        sa.CheckConstraint("current_cycle >= 1", name=op.f("ck_matches_cycle_positive")),
        sa.CheckConstraint(
            "current_innings_number IN (1, 2)",
            name=op.f("ck_matches_innings_number_valid"),
        ),
        sa.CheckConstraint("current_seq >= 0", name=op.f("ck_matches_seq_non_negative")),
        sa.CheckConstraint(
            "simulator_interval_ms BETWEEN 500 AND 10000",
            name=op.f("ck_matches_simulator_interval_range"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_matches")),
    )

    op.create_table(
        "innings",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("match_id", sa.String(length=64), nullable=False),
        sa.Column(
            "cycle_number",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column("innings_number", sa.SmallInteger(), nullable=False),
        sa.Column("batting_team", sa.String(length=64), nullable=False),
        sa.Column("bowling_team", sa.String(length=64), nullable=False),
        sa.Column("target_runs", sa.Integer(), nullable=True),
        sa.Column(
            "total_runs",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "wickets",
            sa.SmallInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "legal_balls",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'live'"),
            nullable=False,
        ),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("cycle_number >= 1", name=op.f("ck_innings_cycle_positive")),
        sa.CheckConstraint("innings_number IN (1, 2)", name=op.f("ck_innings_number_valid")),
        sa.CheckConstraint(
            "char_length(btrim(batting_team)) BETWEEN 1 AND 64",
            name=op.f("ck_innings_batting_team_non_empty"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(bowling_team)) BETWEEN 1 AND 64",
            name=op.f("ck_innings_bowling_team_non_empty"),
        ),
        sa.CheckConstraint(
            "lower(btrim(batting_team)) <> lower(btrim(bowling_team))",
            name=op.f("ck_innings_teams_distinct"),
        ),
        sa.CheckConstraint(
            "target_runs IS NULL OR target_runs >= 1",
            name=op.f("ck_innings_target_positive"),
        ),
        sa.CheckConstraint("total_runs >= 0", name=op.f("ck_innings_total_runs_non_negative")),
        sa.CheckConstraint("wickets BETWEEN 0 AND 10", name=op.f("ck_innings_wickets_range")),
        sa.CheckConstraint("legal_balls >= 0", name=op.f("ck_innings_legal_balls_non_negative")),
        sa.CheckConstraint("status IN ('live', 'completed')", name=op.f("ck_innings_status_valid")),
        sa.ForeignKeyConstraint(
            ["match_id"],
            ["matches.id"],
            name=op.f("fk_innings_match_id_matches"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_innings")),
        sa.UniqueConstraint(
            "match_id",
            "cycle_number",
            "innings_number",
            name="uq_innings_match_cycle_number",
        ),
    )

    op.create_table(
        "deliveries",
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
        sa.Column("seq", sa.BigInteger(), nullable=False),
        sa.Column("over_number", sa.SmallInteger(), nullable=False),
        sa.Column("delivery_in_over", sa.SmallInteger(), nullable=False),
        sa.Column("legal_ball_number", sa.SmallInteger(), nullable=True),
        sa.Column("batter", sa.String(length=100), nullable=False),
        sa.Column("non_striker", sa.String(length=100), nullable=False),
        sa.Column("bowler", sa.String(length=100), nullable=False),
        sa.Column(
            "batter_runs",
            sa.SmallInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "extra_runs",
            sa.SmallInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "extras_type",
            sa.String(length=16),
            server_default=sa.text("'none'"),
            nullable=False,
        ),
        sa.Column(
            "total_runs",
            sa.SmallInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("is_legal", sa.Boolean(), nullable=False),
        sa.Column(
            "is_wicket",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("wicket_type", sa.String(length=32), nullable=True),
        sa.Column("dismissed_batter", sa.String(length=100), nullable=True),
        sa.Column("fielder", sa.String(length=100), nullable=True),
        sa.Column("cumulative_runs", sa.Integer(), nullable=False),
        sa.Column("cumulative_wickets", sa.SmallInteger(), nullable=False),
        sa.Column("cumulative_legal_balls", sa.Integer(), nullable=False),
        sa.Column("commentary_text", sa.Text(), nullable=True),
        sa.Column(
            "commentary_status",
            sa.String(length=16),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("commentary_source", sa.String(length=24), nullable=True),
        sa.Column("event_signature", sa.String(length=128), nullable=True),
        sa.Column(
            "bowled_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("cycle_number >= 1", name=op.f("ck_deliveries_cycle_positive")),
        sa.CheckConstraint(
            "innings_number IN (1, 2)",
            name=op.f("ck_deliveries_innings_number_valid"),
        ),
        sa.CheckConstraint("seq >= 1", name=op.f("ck_deliveries_seq_positive")),
        sa.CheckConstraint("over_number >= 1", name=op.f("ck_deliveries_over_number_positive")),
        sa.CheckConstraint(
            "delivery_in_over >= 1",
            name=op.f("ck_deliveries_delivery_in_over_positive"),
        ),
        sa.CheckConstraint(
            "(is_legal AND legal_ball_number BETWEEN 1 AND 6) "
            "OR (NOT is_legal AND legal_ball_number IS NULL)",
            name=op.f("ck_deliveries_legal_ball_number_matches_legality"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(batter)) BETWEEN 1 AND 100",
            name=op.f("ck_deliveries_batter_non_empty"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(non_striker)) BETWEEN 1 AND 100",
            name=op.f("ck_deliveries_non_striker_non_empty"),
        ),
        sa.CheckConstraint(
            "char_length(btrim(bowler)) BETWEEN 1 AND 100",
            name=op.f("ck_deliveries_bowler_non_empty"),
        ),
        sa.CheckConstraint(
            "batter_runs BETWEEN 0 AND 6", name=op.f("ck_deliveries_batter_runs_range")
        ),
        sa.CheckConstraint("extra_runs >= 0", name=op.f("ck_deliveries_extra_runs_non_negative")),
        sa.CheckConstraint(
            "extras_type IN ('none', 'wide', 'no_ball', 'bye', 'leg_bye', 'penalty')",
            name=op.f("ck_deliveries_extras_type_valid"),
        ),
        sa.CheckConstraint(
            "total_runs = batter_runs + extra_runs",
            name=op.f("ck_deliveries_total_runs_sum"),
        ),
        sa.CheckConstraint(
            "is_legal = (extras_type NOT IN ('wide', 'no_ball'))",
            name=op.f("ck_deliveries_is_legal_matches_extras"),
        ),
        sa.CheckConstraint(
            "extras_type NOT IN ('wide', 'bye', 'leg_bye') OR batter_runs = 0",
            name=op.f("ck_deliveries_batter_runs_zero_for_non_bat_extras"),
        ),
        sa.CheckConstraint(
            "(extras_type = 'none' AND extra_runs = 0) "
            "OR (extras_type <> 'none' AND extra_runs >= 1)",
            name=op.f("ck_deliveries_extra_runs_matches_extras_type"),
        ),
        sa.CheckConstraint(
            "wicket_type IS NULL OR wicket_type IN ("
            "'bowled', 'caught', 'lbw', 'run_out', 'stumped', "
            "'hit_wicket', 'obstructing_field', 'retired_out')",
            name=op.f("ck_deliveries_wicket_type_valid"),
        ),
        sa.CheckConstraint(
            "(is_wicket AND wicket_type IS NOT NULL AND dismissed_batter IS NOT NULL "
            "AND dismissed_batter IN (batter, non_striker)) "
            "OR (NOT is_wicket AND wicket_type IS NULL AND dismissed_batter IS NULL "
            "AND fielder IS NULL)",
            name=op.f("ck_deliveries_wicket_fields_consistent"),
        ),
        sa.CheckConstraint(
            "cumulative_runs >= 0",
            name=op.f("ck_deliveries_cumulative_runs_non_negative"),
        ),
        sa.CheckConstraint(
            "cumulative_wickets BETWEEN 0 AND 10",
            name=op.f("ck_deliveries_cumulative_wickets_range"),
        ),
        sa.CheckConstraint(
            "cumulative_legal_balls >= 0",
            name=op.f("ck_deliveries_cumulative_legal_balls_non_negative"),
        ),
        sa.CheckConstraint(
            "commentary_status IN ('pending', 'ready', 'fallback', 'failed')",
            name=op.f("ck_deliveries_commentary_status_valid"),
        ),
        sa.CheckConstraint(
            "commentary_source IS NULL OR commentary_source IN "
            "('llm', 'cached_llm', 'template_fallback')",
            name=op.f("ck_deliveries_commentary_source_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["innings_id"],
            ["innings.id"],
            name=op.f("fk_deliveries_innings_id_innings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["match_id"],
            ["matches.id"],
            name=op.f("fk_deliveries_match_id_matches"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deliveries")),
        sa.UniqueConstraint(
            "innings_id",
            "over_number",
            "delivery_in_over",
            name="uq_deliveries_innings_over_delivery",
        ),
        sa.UniqueConstraint("match_id", "seq", name="uq_deliveries_match_seq"),
    )
    op.create_index("ix_deliveries_innings_batter", "deliveries", ["innings_id", "batter"])
    op.create_index("ix_deliveries_innings_bowler", "deliveries", ["innings_id", "bowler"])
    op.create_index("ix_deliveries_innings_over", "deliveries", ["innings_id", "over_number"])
    op.create_index(
        "ix_deliveries_match_cycle_innings_seq",
        "deliveries",
        ["match_id", "cycle_number", "innings_number", sa.text("seq DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_deliveries_match_cycle_innings_seq", table_name="deliveries")
    op.drop_index("ix_deliveries_innings_over", table_name="deliveries")
    op.drop_index("ix_deliveries_innings_bowler", table_name="deliveries")
    op.drop_index("ix_deliveries_innings_batter", table_name="deliveries")
    op.drop_table("deliveries")
    op.drop_table("innings")
    op.drop_table("matches")
