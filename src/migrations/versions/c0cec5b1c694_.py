"""Fix defaultValue cast to JSONB

Revision ID: c0cec5b1c694
Revises: f27fb77d3c1a
Create Date: 2026-02-15 23:38:20.169341

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c0cec5b1c694"
down_revision: Union[str, Sequence[str], None] = "f27fb77d3c1a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- experiment_metrics ---
    op.add_column(
        "experiment_metrics", sa.Column("experimentId", sa.Integer(), nullable=False)
    )
    op.add_column("experiment_metrics", sa.Column("value", sa.Float(), nullable=True))
    op.drop_constraint(
        op.f("experiment_metrics_expId_fkey"), "experiment_metrics", type_="foreignkey"
    )
    op.create_foreign_key(
        None,
        "experiment_metrics",
        "experiments",
        ["experimentId"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_column("experiment_metrics", "expId")

    # --- experiments.priority nullable ---
    op.alter_column(
        "experiments",
        "priority",
        existing_type=sa.INTEGER(),
        nullable=True,
    )

    # --- feature_flags.defaultValue VARCHAR -> JSONB (FIXED with USING) ---
    op.alter_column(
        "feature_flags",
        "defaultValue",
        existing_type=sa.VARCHAR(),
        type_=postgresql.JSONB(astext_type=sa.Text()),
        existing_nullable=False,
        postgresql_using='"defaultValue"::jsonb',
        # если вдруг в defaultValue лежали невалидные JSON-строки, замени строку выше на:
        # postgresql_using='to_jsonb("defaultValue")',
    )

    # --- guard_rails ---
    op.add_column(
        "guard_rails", sa.Column("experimentId", sa.Integer(), nullable=False)
    )
    op.drop_constraint(
        op.f("guard_rails_expId_fkey"), "guard_rails", type_="foreignkey"
    )
    op.create_foreign_key(
        None,
        "guard_rails",
        "experiments",
        ["experimentId"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_column("guard_rails", "expId")

    # --- options ---
    op.add_column("options", sa.Column("experimentId", sa.Integer(), nullable=False))
    op.drop_constraint(op.f("options_expId_fkey"), "options", type_="foreignkey")
    op.create_foreign_key(
        None,
        "options",
        "experiments",
        ["experimentId"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_column("options", "expId")


def downgrade() -> None:
    # --- options ---
    op.add_column(
        "options", sa.Column("expId", sa.INTEGER(), autoincrement=False, nullable=False)
    )
    op.drop_constraint(None, "options", type_="foreignkey")
    op.create_foreign_key(
        op.f("options_expId_fkey"), "options", "experiments", ["expId"], ["id"]
    )
    op.drop_column("options", "experimentId")

    # --- guard_rails ---
    op.add_column(
        "guard_rails",
        sa.Column("expId", sa.INTEGER(), autoincrement=False, nullable=False),
    )
    op.drop_constraint(None, "guard_rails", type_="foreignkey")
    op.create_foreign_key(
        op.f("guard_rails_expId_fkey"), "guard_rails", "experiments", ["expId"], ["id"]
    )
    op.drop_column("guard_rails", "experimentId")

    # --- feature_flags.defaultValue JSONB -> VARCHAR ---
    op.alter_column(
        "feature_flags",
        "defaultValue",
        existing_type=postgresql.JSONB(astext_type=sa.Text()),
        type_=sa.VARCHAR(),
        existing_nullable=False,
    )

    # --- experiments.priority back to NOT NULL ---
    op.alter_column(
        "experiments",
        "priority",
        existing_type=sa.INTEGER(),
        nullable=False,
    )

    # --- experiment_metrics ---
    op.add_column(
        "experiment_metrics",
        sa.Column("expId", sa.INTEGER(), autoincrement=False, nullable=False),
    )
    op.drop_constraint(None, "experiment_metrics", type_="foreignkey")
    op.create_foreign_key(
        op.f("experiment_metrics_expId_fkey"),
        "experiment_metrics",
        "experiments",
        ["expId"],
        ["id"],
    )
    op.drop_column("experiment_metrics", "value")
    op.drop_column("experiment_metrics", "experimentId")
