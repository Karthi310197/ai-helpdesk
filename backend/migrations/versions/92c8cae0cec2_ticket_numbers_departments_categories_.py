"""ticket numbers departments categories contact resolution

Revision ID: 92c8cae0cec2
Revises: 8c83997a70b5
Create Date: 2026-12-17 00:46:09.754570

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '92c8cae0cec2'
down_revision: Union[str, Sequence[str], None] = '8c83997a70b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "departments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("parent_id", sa.Integer(), nullable=True),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(["parent_id"], ["categories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug"),
    )
    op.create_index("ix_categories_parent_id", "categories", ["parent_id"])
    op.create_table(
        "ticket_counters",
        sa.Column("ticket_type", sa.String(length=20), nullable=False),
        sa.Column("last_value", sa.Integer(), server_default="0", nullable=False),
        sa.PrimaryKeyConstraint("ticket_type"),
    )

    # Users: profile details
    op.add_column("users", sa.Column("phone", sa.String(length=30), nullable=True))
    op.add_column("users", sa.Column("contact_hours", sa.String(length=100), nullable=True))
    op.add_column("users", sa.Column("department_id", sa.Integer(), nullable=True))
    op.create_index("ix_users_department_id", "users", ["department_id"])
    op.create_foreign_key(
        "users_department_id_fkey", "users", "departments", ["department_id"], ["id"],
        ondelete="SET NULL",
    )

    # Tickets: new columns. "number" starts nullable so existing rows can be filled in first
    op.add_column("tickets", sa.Column("number", sa.String(length=20), nullable=True))
    op.add_column(
        "tickets",
        sa.Column("ticket_type", sa.String(length=20), server_default="incident", nullable=False),
    )
    op.add_column("tickets", sa.Column("subcategory", sa.String(length=50), nullable=True))
    op.add_column("tickets", sa.Column("department_id", sa.Integer(), nullable=True))
    op.add_column("tickets", sa.Column("contact_name", sa.String(length=100), nullable=True))
    op.add_column("tickets", sa.Column("contact_email", sa.String(length=255), nullable=True))
    op.add_column("tickets", sa.Column("contact_phone", sa.String(length=30), nullable=True))
    op.add_column("tickets", sa.Column("contact_hours", sa.String(length=100), nullable=True))
    op.add_column("tickets", sa.Column("resolution_code", sa.String(length=30), nullable=True))
    op.add_column("tickets", sa.Column("resolution_note", sa.Text(), nullable=True))

    # Existing tickets become incidents, numbered in order, with the requester's contact details
    op.execute(
        """
        WITH numbered AS (SELECT id, row_number() OVER (ORDER BY id) AS n FROM tickets)
        UPDATE tickets SET number = 'INC' || lpad(numbered.n::text, 7, '0')
        FROM numbered WHERE tickets.id = numbered.id
        """
    )
    op.execute(
        """
        UPDATE tickets SET contact_name = users.name, contact_email = users.email
        FROM users WHERE users.id = tickets.requester_id
        """
    )
    op.execute(
        """
        INSERT INTO ticket_counters (ticket_type, last_value)
        SELECT 'incident', count(*) FROM tickets
        ON CONFLICT (ticket_type) DO UPDATE SET last_value = EXCLUDED.last_value
        """
    )

    op.alter_column("tickets", "number", existing_type=sa.String(length=20), nullable=False)
    op.create_index("ix_tickets_number", "tickets", ["number"], unique=True)
    op.create_index("ix_tickets_ticket_type", "tickets", ["ticket_type"])
    op.create_index("ix_tickets_department_id", "tickets", ["department_id"])
    op.create_foreign_key(
        "tickets_department_id_fkey", "tickets", "departments", ["department_id"], ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("tickets_department_id_fkey", "tickets", type_="foreignkey")
    op.drop_index("ix_tickets_department_id", table_name="tickets")
    op.drop_index("ix_tickets_ticket_type", table_name="tickets")
    op.drop_index("ix_tickets_number", table_name="tickets")
    for column in (
        "resolution_note", "resolution_code", "contact_hours", "contact_phone", "contact_email",
        "contact_name", "department_id", "subcategory", "ticket_type", "number",
    ):
        op.drop_column("tickets", column)

    op.drop_constraint("users_department_id_fkey", "users", type_="foreignkey")
    op.drop_index("ix_users_department_id", table_name="users")
    for column in ("department_id", "contact_hours", "phone"):
        op.drop_column("users", column)

    op.drop_table("ticket_counters")
    op.drop_index("ix_categories_parent_id", table_name="categories")
    op.drop_table("categories")
    op.drop_table("departments")
