"""problem records

Revision ID: 5f01d95e1be8
Revises: b03ee660ae5b
Create Date: 2026-12-24 01:00:51.445052

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5f01d95e1be8'
down_revision: Union[str, Sequence[str], None] = 'b03ee660ae5b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "problems",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("number", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("priority", sa.String(length=20), nullable=False),
        sa.Column("category", sa.String(length=50), nullable=True),
        sa.Column("root_cause", sa.Text(), nullable=True),
        sa.Column("workaround", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=False),
        sa.Column("assignee_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["assignee_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_problems_number", "problems", ["number"], unique=True)
    op.create_index("ix_problems_status", "problems", ["status"])
    op.create_index("ix_problems_assignee_id", "problems", ["assignee_id"])
    op.create_table(
        "problem_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("problem_id", sa.Integer(), nullable=False),
        sa.Column("changed_by_id", sa.Integer(), nullable=False),
        sa.Column("from_status", sa.String(length=20), nullable=True),
        sa.Column("to_status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["problem_id"], ["problems.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["changed_by_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_problem_history_problem_id", "problem_history", ["problem_id"])
    op.add_column("tickets", sa.Column("problem_id", sa.Integer(), nullable=True))
    op.create_index("ix_tickets_problem_id", "tickets", ["problem_id"])
    op.create_foreign_key(
        "tickets_problem_id_fkey", "tickets", "problems", ["problem_id"], ["id"], ondelete="SET NULL"
    )


def downgrade() -> None:
    op.drop_constraint("tickets_problem_id_fkey", "tickets", type_="foreignkey")
    op.drop_index("ix_tickets_problem_id", table_name="tickets")
    op.drop_column("tickets", "problem_id")
    op.drop_table("problem_history")
    op.drop_table("problems")
