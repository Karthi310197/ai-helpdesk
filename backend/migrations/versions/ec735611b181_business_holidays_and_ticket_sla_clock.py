"""business holidays and ticket sla clock

Revision ID: ec735611b181
Revises: d0b1093f470e
Create Date: 2026-12-23 13:27:29.664435

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ec735611b181'
down_revision: Union[str, Sequence[str], None] = 'd0b1093f470e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "business_holidays",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("day"),
    )
    op.add_column("tickets", sa.Column("sla_target_minutes", sa.Integer(), nullable=True))
    op.add_column("tickets", sa.Column("sla_due_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tickets", sa.Column("sla_paused_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tickets", sa.Column("sla_warned_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tickets", sa.Column("sla_breached_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_tickets_sla_due_at", "tickets", ["sla_due_at"])


def downgrade() -> None:
    op.drop_index("ix_tickets_sla_due_at", table_name="tickets")
    for column in (
        "sla_breached_at", "sla_warned_at", "sla_paused_at", "sla_due_at", "sla_target_minutes",
    ):
        op.drop_column("tickets", column)
    op.drop_table("business_holidays")
