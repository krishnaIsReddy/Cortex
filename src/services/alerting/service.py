"""Send each Slack channel subscribed to a repo its risk digest.

Users subscribe a channel by pasting in its incoming webhook. Cortex sends the
channel a "now watching" baseline straight away, and only saves the
subscription if Slack accepts it. After each analysis, every channel gets a
digest of files that newly crossed the threshold (nothing if nothing changed).

plan_digest() decides what to send and is plain Python, so it's easy to test.
subscribe_channel() / unsubscribe_channel() add and remove channels.
run_digests() sends each channel its digest; send_digest_job() runs it in the
background after an analysis.
"""

import asyncio
import logging
import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.alert import AlertSubscription
from src.db.models.repo import Repo
from src.db.repositories.alert_repository import (
    clear_alerted,
    create_subscription,
    delete_subscription,
    get_alerted_paths,
    get_subscription,
    list_subscriptions,
    record_alerted,
    record_delivered,
    record_failed,
    webhook_already_subscribed,
)
from src.db.repositories.risk_repository import get_contributions, get_repo
from src.db.session import async_session
from src.services.alerting.digest import DEFAULT_THRESHOLD, build_digest
from src.services.alerting.notifiers.base import Notifier, SendResult
from src.services.alerting.notifiers.slack import SlackNotifier
from src.services.alerting.slack_formatter import (
    format_baseline,
    format_digest,
    format_test_message,
    repo_display_name,
)
from src.services.scoring.ownership import FileOwnership, score_files

logger = logging.getLogger(__name__)

# Only Slack incoming webhooks: the server posts to this URL, so accepting any
# URL would let users make it send requests anywhere (SSRF).
SLACK_WEBHOOK_PATTERN = re.compile(r"https://hooks\.slack\.com/services/[A-Za-z0-9]+/[A-Za-z0-9]+/[A-Za-z0-9]+")

MAX_CHANNEL_LABEL_CHARS = 80


class SubscriptionError(Exception):
    """Adding or removing a channel failed. `status_code` is the HTTP status
    to answer with; the message is shown to the user."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class DigestPlan:
    """What to send for one repo, and how to update the alert history."""

    kind: str  # "baseline", "digest", or "nothing_new"
    message: dict | None  # Slack message, or None when there's nothing to send
    to_record: list[str] = field(default_factory=list)  # mark as alerted once sent
    to_clear: list[str] = field(default_factory=list)  # back below the threshold


@dataclass(frozen=True)
class DigestResult:
    """What happened for one channel."""

    channel_label: str
    status: str  # "digest_sent", "nothing_new", or "send_failed"
    files: list[str] = field(default_factory=list)  # files in the message, if any
    error: str | None = None  # why sending failed


def plan_digest(
    repo_name: str,
    files: list[FileOwnership],
    watching: bool,
    already_alerted: set[str],
    threshold: float = DEFAULT_THRESHOLD,
) -> DigestPlan:
    """Decide what to send from the repo's current scores and its alert history."""
    if not watching:
        high_risk = sorted(
            (file for file in files if file.risk_score >= threshold),
            key=lambda file: (-file.risk_score, file.path),
        )
        return DigestPlan(
            kind="baseline",
            message=format_baseline(repo_name, high_risk, len(files)),
            to_record=[file.path for file in high_risk],
        )

    digest = build_digest(files, already_alerted, threshold)
    if not digest.newly_high_risk:
        return DigestPlan(kind="nothing_new", message=None, to_clear=digest.resolved)
    return DigestPlan(
        kind="digest",
        message=format_digest(repo_name, digest.newly_high_risk),
        to_record=[file.path for file in digest.newly_high_risk],
        to_clear=digest.resolved,
    )


def check_webhook_url(url: str) -> str:
    """The URL, trimmed. Raises SubscriptionError unless it's a Slack incoming webhook."""
    url = url.strip()
    if not SLACK_WEBHOOK_PATTERN.fullmatch(url):
        raise SubscriptionError(
            400,
            "That isn't a Slack incoming webhook. It should start with "
            "https://hooks.slack.com/services/",
        )
    return url


def check_channel_label(label: str) -> str:
    label = label.strip()
    if not label or len(label) > MAX_CHANNEL_LABEL_CHARS:
        raise SubscriptionError(400, f"Give the channel a name of 1 to {MAX_CHANNEL_LABEL_CHARS} characters.")
    return label


def mask_webhook_url(url: str) -> str:
    """Hide the secret last part, e.g. ".../services/T01/B02/abc123" -> ".../services/T01/B02/••••"."""
    return url.rsplit("/", 1)[0] + "/••••"


async def _score(db: AsyncSession, repo: Repo) -> tuple[str, list[FileOwnership]]:
    """The repo's display name and file scores, computed exactly like the risk report."""
    return repo_display_name(repo.url), score_files(await get_contributions(db, repo.id))


async def _send(notifier: Notifier | None, webhook_url: str, message: dict) -> SendResult:
    # SlackNotifier makes a blocking HTTP call; run it off the event loop.
    return await asyncio.to_thread((notifier or SlackNotifier()).send, webhook_url, message)


async def subscribe_channel(
    db: AsyncSession,
    repo_id: uuid.UUID,
    webhook_url: str,
    channel_label: str,
    created_by: str,
    notifier: Notifier | None = None,
) -> AlertSubscription:
    """Send the channel its "now watching" baseline and, if Slack accepts it,
    save the subscription. Raises SubscriptionError otherwise. The caller commits."""
    webhook_url = check_webhook_url(webhook_url)
    channel_label = check_channel_label(channel_label)

    repo = await get_repo(db, repo_id)
    if repo is None:
        raise SubscriptionError(404, "Repository not found")
    if await webhook_already_subscribed(db, repo_id, webhook_url):
        raise SubscriptionError(409, "That channel already gets alerts for this repository.")

    repo_name, files = await _score(db, repo)
    plan = plan_digest(repo_name, files, watching=False, already_alerted=set())
    sent = await _send(notifier, webhook_url, plan.message)
    if not sent:
        raise SubscriptionError(
            502,
            f"Slack didn't accept the first message: {sent.error}. Check that the "
            "webhook URL is correct and still active.",
        )

    subscription = await create_subscription(db, repo_id, webhook_url, channel_label, created_by)
    await record_alerted(db, subscription.id, plan.to_record)
    await record_delivered(db, subscription)
    return subscription


async def unsubscribe_channel(
    db: AsyncSession, repo_id: uuid.UUID, subscription_id: uuid.UUID, user_login: str
) -> None:
    """Remove a channel. Only the person who added it can. The caller commits."""
    subscription = await get_subscription(db, repo_id, subscription_id)
    if subscription is None:
        raise SubscriptionError(404, "That channel isn't subscribed to this repository.")
    if subscription.created_by != user_login:
        raise SubscriptionError(403, f"Only {subscription.created_by}, who added this channel, can remove it.")
    await delete_subscription(db, subscription)


async def run_digests(
    db: AsyncSession, repo_id: uuid.UUID, notifier: Notifier | None = None
) -> list[DigestResult]:
    """Send every channel subscribed to the repo its digest, and update each
    channel's alert history. The caller commits.

    The repo is scored once. Each channel keeps its own history, so a channel
    whose webhook fails just catches up after a later analysis; files are only
    recorded once Slack accepts the message.
    """
    subscriptions = await list_subscriptions(db, repo_id)
    repo = await get_repo(db, repo_id)
    if not subscriptions or repo is None:
        return []

    repo_name, files = await _score(db, repo)
    results = []
    for subscription in subscriptions:
        plan = plan_digest(
            repo_name,
            files,
            watching=True,  # subscriptions only exist once their baseline was sent
            already_alerted=await get_alerted_paths(db, subscription.id),
        )
        await clear_alerted(db, subscription.id, plan.to_clear)

        if plan.message is None:
            results.append(DigestResult(subscription.channel_label, "nothing_new"))
            continue

        sent = await _send(notifier, subscription.webhook_url, plan.message)
        if sent:
            await record_alerted(db, subscription.id, plan.to_record)
            await record_delivered(db, subscription)
            results.append(DigestResult(subscription.channel_label, "digest_sent", plan.to_record))
        else:
            # Shown in the Alerts tab until a later message gets through.
            await record_failed(db, subscription, sent.error)
            results.append(
                DigestResult(subscription.channel_label, "send_failed", plan.to_record, sent.error)
            )
    return results


async def send_test_message(
    db: AsyncSession,
    repo_id: uuid.UUID,
    subscription_id: uuid.UUID,
    notifier: Notifier | None = None,
) -> AlertSubscription:
    """Send the channel a short test message, e.g. to check a broken webhook
    was fixed. Records the outcome either way and returns the channel with its
    updated status. The caller commits."""
    subscription = await get_subscription(db, repo_id, subscription_id)
    repo = await get_repo(db, repo_id)
    if subscription is None or repo is None:
        raise SubscriptionError(404, "That channel isn't subscribed to this repository.")

    message = format_test_message(repo_display_name(repo.url))
    sent = await _send(notifier, subscription.webhook_url, message)
    if sent:
        await record_delivered(db, subscription)
    else:
        await record_failed(db, subscription, sent.error)
    return subscription


async def send_digest_job(repo_id: uuid.UUID) -> None:
    """Run digest sending in its own DB session."""
    try:
        async with async_session() as db:
            results = await run_digests(db, repo_id)
            await db.commit()
        for result in results:
            # Logs the channel's label, never its webhook URL (a secret).
            if result.status == "send_failed":
                logger.warning("Slack digest for repo %s, %s failed: %s",
                               repo_id, result.channel_label, result.error)
            else:
                logger.info("Slack digest for repo %s, %s: %s %s",
                            repo_id, result.channel_label, result.status, result.files)
    except Exception:
        logger.exception("Slack digests failed for repo %s", repo_id)
