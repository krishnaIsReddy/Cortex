import datetime
import uuid

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from . import Base


class AlertSubscription(Base):
    """A Slack channel that gets a repo's risk digests, through an
    incoming webhook a user pasted in.

    Only saved after Slack accepts the channel's "now watching" message.
    """

    __tablename__ = "alert_subscriptions"
    __table_args__ = (
        UniqueConstraint("repo_id", "webhook_url", name="uq_alert_subscription_webhook"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    repo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("repos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # This is a secret, so it is never sent to the browser in full since anyone with the link and post to it.
    webhook_url: Mapped[str] = mapped_column(String, nullable=False)
    channel_label: Mapped[str] = mapped_column(String, nullable=False)  # e.g. "#backend-team"
    created_by: Mapped[str] = mapped_column(String, nullable=False)  # GitHub username
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp(), nullable=False
    )

    # Delivery health, shown in the Alerts tab. Any successful send resets the failures.
    failure_count: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)  # in a row
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)  # why the last send failed
    last_failed_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_delivered_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return f"<AlertSubscription {self.channel_label}>"


class AlertedFile(Base):
    """A high-risk file that a subscription's channel has already been told about.
    Removed when the file drops back below the threshold."""

    __tablename__ = "alerted_files"

    subscription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("alert_subscriptions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    file_path: Mapped[str] = mapped_column(String, primary_key=True)
    alerted_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<AlertedFile {self.file_path}>"
