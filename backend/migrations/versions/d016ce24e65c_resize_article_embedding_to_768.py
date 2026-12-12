"""resize article embedding to 768

Revision ID: d016ce24e65c
Revises: 62c208d45a0f
Create Date: 2026-12-13 01:26:07.656572

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd016ce24e65c'
down_revision: Union[str, Sequence[str], None] = '62c208d45a0f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
