"""Slack alert channels for a repo, and sending digests on demand. Sign-in required."""

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps.auth import get_current_user
from src.api.schemas.alerts import DigestResultOut, SlackSubscriptionIn, SlackSubscriptionOut
from src.db.models.alert import AlertSubscription
from src.db.repositories.alert_repository import list_subscriptions
from src.db.repositories.risk_repository import get_repo
from src.db.session import get_db
from src.services.alerting.service import (
    SubscriptionError,
    mask_webhook_url,
    run_digests,
    send_test_message,
    subscribe_channel,
    unsubscribe_channel,
)

router = APIRouter(prefix="/api/repos", tags=["alerts"])


def to_out(subscription: AlertSubscription, user: dict) -> SlackSubscriptionOut:
    return SlackSubscriptionOut(
        id=subscription.id,
        channel_label=subscription.channel_label,
        webhook=mask_webhook_url(subscription.webhook_url),
        created_by=subscription.created_by,
        created_at=subscription.created_at,
        can_remove=subscription.created_by == user["github_login"],
        failure_count=subscription.failure_count,
        last_error=subscription.last_error,
        last_failed_at=subscription.last_failed_at,
        last_delivered_at=subscription.last_delivered_at,
    )


async def require_repo(db: AsyncSession, repo_id: uuid.UUID) -> None:
    if await get_repo(db, repo_id) is None:
        raise HTTPException(status_code=404, detail="Repository not found")


@router.get("/{repo_id}/slack-channels", response_model=list[SlackSubscriptionOut])
async def get_slack_channels(
    repo_id: uuid.UUID,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SlackSubscriptionOut]:
    """The Slack channels that get this repo's alerts."""
    await require_repo(db, repo_id)
    return [to_out(subscription, user) for subscription in await list_subscriptions(db, repo_id)]


@router.post("/{repo_id}/slack-channels", response_model=SlackSubscriptionOut, status_code=201)
async def add_slack_channel(
    repo_id: uuid.UUID,
    payload: SlackSubscriptionIn,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SlackSubscriptionOut:
    """Subscribe a channel: sends it a "now watching" message, then saves it."""
    try:
        subscription = await subscribe_channel(
            db, repo_id, payload.webhook_url, payload.channel_label, user["github_login"]
        )
    except SubscriptionError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err)) from err
    await db.commit()
    return to_out(subscription, user)


@router.delete("/{repo_id}/slack-channels/{subscription_id}", status_code=204)
async def remove_slack_channel(
    repo_id: uuid.UUID,
    subscription_id: uuid.UUID,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Unsubscribe a channel. Only whoever added it can."""
    try:
        await unsubscribe_channel(db, repo_id, subscription_id, user["github_login"])
    except SubscriptionError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err)) from err
    await db.commit()


@router.post("/{repo_id}/slack-channels/{subscription_id}/test", response_model=SlackSubscriptionOut)
async def test_slack_channel(
    repo_id: uuid.UUID,
    subscription_id: uuid.UUID,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SlackSubscriptionOut:
    """Send the channel a test message. Returns the channel with its updated
    delivery status, whether or not the message got through."""
    try:
        subscription = await send_test_message(db, repo_id, subscription_id)
    except SubscriptionError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err)) from err
    await db.commit()  # saves the outcome even when the send failed
    return to_out(subscription, user)


@router.post("/{repo_id}/digest", response_model=list[DigestResultOut])
async def send_digest_now(
    repo_id: uuid.UUID,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DigestResultOut]:
    """Send every subscribed channel its digest now (they're also sent after each analysis)."""
    await require_repo(db, repo_id)
    results = await run_digests(db, repo_id)
    await db.commit()
    return [
        DigestResultOut(channel_label=r.channel_label, status=r.status, files=r.files, error=r.error)
        for r in results
    ]
