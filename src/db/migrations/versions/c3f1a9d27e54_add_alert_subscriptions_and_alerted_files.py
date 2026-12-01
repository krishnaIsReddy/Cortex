"""add alert_subscriptions and alerted_files tables

Revision ID: c3f1a9d27e54
Revises: a52bb41b0a42
Create Date: 2026-11-30 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3f1a9d27e54'
down_revision: Union[str, Sequence[str], None] = 'a52bb41b0a42'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create the tables for Slack alert channels and their alert history."""
    op.create_table('alert_subscriptions',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('repo_id', sa.UUID(), nullable=False),
        sa.Column('webhook_url', sa.String(), nullable=False),
        sa.Column('channel_label', sa.String(), nullable=False),
        sa.Column('created_by', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
        sa.ForeignKeyConstraint(['repo_id'], ['repos.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('repo_id', 'webhook_url', name='uq_alert_subscription_webhook'),
    )
    op.create_index('ix_alert_subscriptions_repo_id', 'alert_subscriptions', ['repo_id'], unique=False)
    op.create_table('alerted_files',
        sa.Column('subscription_id', sa.UUID(), nullable=False),
        sa.Column('file_path', sa.String(), nullable=False),
        sa.Column('alerted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['subscription_id'], ['alert_subscriptions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('subscription_id', 'file_path'),
    )


def downgrade() -> None:
    """Drop the Slack alert tables."""
    op.drop_table('alerted_files')
    op.drop_index('ix_alert_subscriptions_repo_id', table_name='alert_subscriptions')
    op.drop_table('alert_subscriptions')
