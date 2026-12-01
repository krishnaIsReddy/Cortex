"""Queries for Slack alert channels and their alert history (models/alert.py)."""

import datetime
import uuid

from sqlalchemy import delete, exists, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.alert import AlertedFile, AlertSubscription


async def list_subscriptions(db: AsyncSession, repo_id: uuid.UUID) -> list[AlertSubscription]:
    """The repo's Slack channels, oldest first."""
    result = await db.execute(
        select(AlertSubscription)
        .where(AlertSubscription.repo_id == repo_id)
        .order_by(AlertSubscription.created_at, AlertSubscription.id)
    )
    return list(result.scalars())


async def get_subscription(
    db: AsyncSession, repo_id: uuid.UUID, subscription_id: uuid.UUID
) -> AlertSubscription | None:
    """One of the repo's channels, or None if it doesn't exist (or belongs to another repo)."""
    subscription = await db.get(AlertSubscription, subscription_id)
    if subscription is None or subscription.repo_id != repo_id:
        return None
    return subscription


async def webhook_already_subscribed(db: AsyncSession, repo_id: uuid.UUID, webhook_url: str) -> bool:
    return await db.scalar(
        select(
            exists().where(
                AlertSubscription.repo_id == repo_id, AlertSubscription.webhook_url == webhook_url
            )
        )
    )


async def create_subscription(
    db: AsyncSession, repo_id: uuid.UUID, webhook_url: str, channel_label: str, created_by: str
) -> AlertSubscription:
    subscription = AlertSubscription(
        repo_id=repo_id, webhook_url=webhook_url, channel_label=channel_label, created_by=created_by
    )
    db.add(subscription)
    await db.flush()  # fills in id and created_at
    await db.refresh(subscription)
    return subscription


async def record_delivered(db: AsyncSession, subscription: AlertSubscription) -> None:
    """A message reached the channel: clear any failures."""
    subscription.failure_count = 0
    subscription.last_error = None
    subscription.last_delivered_at = datetime.datetime.now(datetime.timezone.utc)
    await db.flush()


async def record_failed(db: AsyncSession, subscription: AlertSubscription, error: str) -> None:
    """A message didn't reach the channel: count it and remember why."""
    subscription.failure_count += 1
    subscription.last_error = error
    subscription.last_failed_at = datetime.datetime.now(datetime.timezone.utc)
    await db.flush()


async def delete_subscription(db: AsyncSession, subscription: AlertSubscription) -> None:
    """Remove the channel; its alert history goes with it (ON DELETE CASCADE)."""
    await db.delete(subscription)
    await db.flush()


async def get_alerted_paths(db: AsyncSession, subscription_id: uuid.UUID) -> set[str]:
    """Paths of the files this channel has already been told about."""
    result = await db.execute(
        select(AlertedFile.file_path).where(AlertedFile.subscription_id == subscription_id)
    )
    return set(result.scalars())


async def record_alerted(db: AsyncSession, subscription_id: uuid.UUID, paths: list[str]) -> None:
    """Remember that the channel was told about these files (already-recorded ones are kept)."""
    if not paths:
        return
    await db.execute(
        pg_insert(AlertedFile)
        .values([{"subscription_id": subscription_id, "file_path": path} for path in paths])
        .on_conflict_do_nothing()
    )


async def clear_alerted(db: AsyncSession, subscription_id: uuid.UUID, paths: list[str]) -> None:
    """Forget these files, so the channel is told again if they become high-risk again."""
    if not paths:
        return
    await db.execute(
        delete(AlertedFile).where(
            AlertedFile.subscription_id == subscription_id, AlertedFile.file_path.in_(paths)
        )
    )
