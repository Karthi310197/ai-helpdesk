"""resize article embedding to 768

Revision ID: 62c208d45a0f
Revises: e243eb152318
Create Date: 2026-12-13 00:13:39.901952

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import pgvector.sqlalchemy

# revision identifiers, used by Alembic.
revision: str = '62c208d45a0f'
down_revision: Union[str, Sequence[str], None] = 'e243eb152318'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # The table is still empty, so dropping and re-adding the column loses nothing
    op.execute("ALTER TABLE knowledge_articles DROP COLUMN embedding")
    op.add_column(
        "knowledge_articles",
        sa.Column("embedding", pgvector.sqlalchemy.Vector(768), nullable=True),
    )


def downgrade() -> None:
    op.execute("ALTER TABLE knowledge_articles DROP COLUMN embedding")
    op.add_column(
        "knowledge_articles",
        sa.Column("embedding", pgvector.sqlalchemy.Vector(1536), nullable=True),
    )
