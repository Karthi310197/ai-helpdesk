"""comment internal flag and ticket escalation

Revision ID: d0b1093f470e
Revises: 92c8cae0cec2
Create Date: 2026-12-17 11:42:11.738661

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd0b1093f470e'
down_revision: Union[str, Sequence[str], None] = '92c8cae0cec2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "comments",
        sa.Column("is_internal", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "tickets",
        sa.Column("escalation_level", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column("tickets", sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("tickets", "escalated_at")
    op.drop_column("tickets", "escalation_level")
    op.drop_column("comments", "is_internal")
