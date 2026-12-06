"""remove duplicate file_changes and make them unique

Revision ID: f3c9a27d18b5
Revises: a52bb41b0a42
Create Date: 2026-12-06 12:00:00.000000

Re-analyzing a repo used to insert every file change again, because each
row got a new random id, so ON CONFLICT DO NOTHING never matched anything.
This removes those copies and adds the unique constraint that makes
re-analysis safe.
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'f3c9a27d18b5'
down_revision: Union[str, Sequence[str], None] = 'a52bb41b0a42'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Keep one row per (commit, path, change type), then enforce it."""
    # The copies are identical apart from their random id: keep the lowest id.
    op.execute("""
        DELETE FROM file_changes duplicate
        USING file_changes kept
        WHERE duplicate.commit_id = kept.commit_id
          AND duplicate.file_path = kept.file_path
          AND duplicate.change_type = kept.change_type
          AND duplicate.id > kept.id
    """)
    op.create_unique_constraint(
        'uq_file_changes_commit_path_type', 'file_changes', ['commit_id', 'file_path', 'change_type']
    )


def downgrade() -> None:
    """Drop the constraint (the removed duplicates aren't restored)."""
    op.drop_constraint('uq_file_changes_commit_path_type', 'file_changes', type_='unique')
