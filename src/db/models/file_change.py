import uuid

from sqlalchemy import ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from . import Base


class FileChange(Base):
    __tablename__ = "file_changes"
    __table_args__ = (
        Index("ix_file_changes_commit_file", "commit_id", "file_path"),
        # One row per change: re-analyzing a repo must not add the same change
        # again. change_type is included because one commit can legitimately
        # list a path twice (e.g. a.py deleted, and c.py renamed to a.py).
        UniqueConstraint(
            "commit_id", "file_path", "change_type", name="uq_file_changes_commit_path_type"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    commit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("commits.id", ondelete="CASCADE"),
        nullable=False,
    )
    file_path: Mapped[str] = mapped_column(String, nullable=False)
    old_path: Mapped[str | None] = mapped_column(String, nullable=True)
    change_type: Mapped[str] = mapped_column(String(10), nullable=False)
    lines_added: Mapped[int] = mapped_column(Integer, default=0)
    lines_removed: Mapped[int] = mapped_column(Integer, default=0)

    commit: Mapped["Commit"] = relationship("Commit", back_populates="file_changes")

    def __repr__(self) -> str:
        """Return a short string showing the changed file path."""
        return f"<FileChange {self.file_path}>"
