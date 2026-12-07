"""merge alerts and reanalysis migrations

Revision ID: 7b4e1c9a2f60
Revises: d8b2e6f41a07, f3c9a27d18b5
Create Date: 2026-12-06 15:40:55.765059

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7b4e1c9a2f60'
down_revision: Union[str, Sequence[str], None] = ('d8b2e6f41a07', 'f3c9a27d18b5')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
