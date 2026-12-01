"""add delivery status to alert_subscriptions

Revision ID: d8b2e6f41a07
Revises: c3f1a9d27e54
Create Date: 2026-12-01 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd8b2e6f41a07'
down_revision: Union[str, Sequence[str], None] = 'c3f1a9d27e54'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Track whether each Slack channel's messages are getting through."""
    op.add_column('alert_subscriptions', sa.Column('failure_count', sa.Integer(), server_default='0', nullable=False))
    op.add_column('alert_subscriptions', sa.Column('last_error', sa.Text(), nullable=True))
    op.add_column('alert_subscriptions', sa.Column('last_failed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('alert_subscriptions', sa.Column('last_delivered_at', sa.DateTime(timezone=True), nullable=True))
    # Existing channels were only saved after their first message was delivered.
    op.execute("UPDATE alert_subscriptions SET last_delivered_at = created_at")


def downgrade() -> None:
    """Drop the delivery status columns."""
    op.drop_column('alert_subscriptions', 'last_delivered_at')
    op.drop_column('alert_subscriptions', 'last_failed_at')
    op.drop_column('alert_subscriptions', 'last_error')
    op.drop_column('alert_subscriptions', 'failure_count')
