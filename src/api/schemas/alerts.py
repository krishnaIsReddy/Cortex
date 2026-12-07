"""Request and response models for Slack alert channels, as camelCase JSON like schemas/risk.py."""

import datetime
import uuid
from typing import Literal

from src.api.schemas.risk import CamelModel


class SlackSubscriptionIn(CamelModel):
    """Body of POST /api/repos/{repo_id}/slack-channels."""

    webhook_url: str  # a Slack incoming webhook, https://hooks.slack.com/services/...
    channel_label: str  # e.g. "#backend-team"


class SlackSubscriptionOut(CamelModel):
    id: uuid.UUID
    channel_label: str
    webhook: str  # masked: the secret last part is hidden
    created_by: str  # GitHub login of whoever added it
    created_at: datetime.datetime
    can_remove: bool  # True for the signed-in user's own channels
    # failure_count > 0 means messages aren't getting through.
    failure_count: int  # failed sends in a row; reset by any successful send
    last_error: str | None  # why the last send failed, e.g. "the channel is archived (HTTP 410)"
    last_failed_at: datetime.datetime | None
    last_delivered_at: datetime.datetime | None


class DigestResultOut(CamelModel):
    """One channel's result from POST /api/repos/{repo_id}/digest."""

    channel_label: str
    status: Literal["digest_sent", "nothing_new", "send_failed"]
    files: list[str]  # the files in the message that was sent (or failed to send)
    error: str | None  # why sending failed
