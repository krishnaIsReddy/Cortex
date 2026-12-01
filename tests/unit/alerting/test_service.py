import asyncio
import datetime
import uuid
from types import SimpleNamespace

from src.services.alerting import service
import pytest

from src.services.alerting.service import (
    SubscriptionError,
    check_webhook_url,
    mask_webhook_url,
    plan_digest,
    run_digests,
    send_test_message,
    subscribe_channel,
    unsubscribe_channel,
)
from src.services.alerting.notifiers.base import SendResult
from src.services.scoring.ownership import AuthorShare, FileOwnership

WHEN = datetime.datetime(2026, 1, 15, tzinfo=datetime.timezone.utc)
REPO_ID = uuid.uuid4()
WEBHOOK = "https://hooks.slack.com/services/T0/B0/X"
OTHER_WEBHOOK = "https://hooks.slack.com/services/T0/B1/Y"


def risk(path, score):
    return FileOwnership(
        path=path,
        risk_score=score,
        top_author="alice",
        top_author_share=score,
        last_changed_at=WHEN,
        authors=[
            AuthorShare(name="alice", share=score, historical_share=score, commit_count=1, last_commit_at=WHEN)
        ],
    )


# --- plan_digest: deciding what to send ---

def test_first_digest_is_a_baseline_of_every_high_risk_file():
    files = [risk("a.py", 0.75), risk("b.py", 0.95), risk("c.py", 0.3)]

    plan = plan_digest("org/repo", files, watching=False, already_alerted=set())

    assert plan.kind == "baseline"
    assert plan.to_record == ["b.py", "a.py"]  # riskiest first, below 0.7 left out
    assert plan.message["text"] == "Cortex is now watching org/repo: 2 of 3 files are high-risk"


def test_baseline_is_sent_even_with_no_high_risk_files():
    plan = plan_digest("org/repo", [risk("a.py", 0.2)], watching=False, already_alerted=set())

    assert plan.kind == "baseline" and plan.to_record == []
    assert plan.message is not None


def test_later_digest_lists_only_newly_high_risk_files():
    files = [risk("old.py", 0.9), risk("new.py", 0.8), risk("calm.py", 0.2)]

    plan = plan_digest("org/repo", files, watching=True, already_alerted={"old.py"})

    assert plan.kind == "digest"
    assert plan.to_record == ["new.py"]
    assert plan.message["text"] == "Cortex: 1 file in org/repo became high-risk"


def test_threshold_is_the_dashboards_high_level():
    plan = plan_digest("org/repo", [risk("a.py", 0.7), risk("b.py", 0.69)], watching=True, already_alerted=set())

    assert plan.to_record == ["a.py"]


def test_nothing_new_sends_nothing_but_still_clears_resolved_files():
    plan = plan_digest("org/repo", [risk("a.py", 0.9), risk("b.py", 0.3)], watching=True,
                       already_alerted={"a.py", "b.py", "deleted.py"})

    assert (plan.kind, plan.message) == ("nothing_new", None)
    assert plan.to_clear == ["b.py", "deleted.py"]


# --- webhook checks ---

def test_accepts_slack_incoming_webhooks():
    assert check_webhook_url(f"  {WEBHOOK}\n") == WEBHOOK


@pytest.mark.parametrize("url", [
    "http://hooks.slack.com/services/T0/B0/X",  # not https
    "https://hooks.slack.com.evil.example/services/T0/B0/X",  # look-alike host
    "https://evil.example/https://hooks.slack.com/services/T0/B0/X",
    "https://hooks.slack.com/services/T0/B0/X/../../../api",  # extra path
    "https://hooks.slack.com/services/T0/B0/X?redirect=1",
    "https://hooks.slack.com/workflows/T0/A0/1/X",  # not an incoming webhook
    "http://169.254.169.254/latest/meta-data",  # internal address
    "",
])
def test_rejects_anything_else(url):
    with pytest.raises(SubscriptionError) as err:
        check_webhook_url(url)
    assert err.value.status_code == 400


def test_mask_hides_the_secret_part():
    assert mask_webhook_url("https://hooks.slack.com/services/T01/B02/abc123") == (
        "https://hooks.slack.com/services/T01/B02/••••"
    )


# --- channels and digests, with an in-memory database ---

class FakeAlertDb:
    """Stands in for the database functions the service uses."""

    def __init__(self, files):
        self.files = files
        self.subscriptions = []  # SimpleNamespace(id, repo_id, webhook_url, channel_label, created_by)
        self.alerted = {}  # subscription id -> set of paths

    def install(self, monkeypatch):
        async def get_repo(db, repo_id):
            return SimpleNamespace(id=repo_id, url="https://github.com/org/repo")

        async def get_contributions(db, repo_id):
            return []

        async def list_subscriptions(db, repo_id):
            return list(self.subscriptions)

        async def get_subscription(db, repo_id, subscription_id):
            return next((s for s in self.subscriptions if s.id == subscription_id), None)

        async def webhook_already_subscribed(db, repo_id, webhook_url):
            return any(s.webhook_url == webhook_url for s in self.subscriptions)

        async def create_subscription(db, repo_id, webhook_url, channel_label, created_by):
            sub = SimpleNamespace(id=uuid.uuid4(), repo_id=repo_id, webhook_url=webhook_url,
                                  channel_label=channel_label, created_by=created_by,
                                  failure_count=0, last_error=None,
                                  last_failed_at=None, last_delivered_at=None)
            self.subscriptions.append(sub)
            self.alerted[sub.id] = set()
            return sub

        async def delete_subscription(db, subscription):
            self.subscriptions.remove(subscription)
            del self.alerted[subscription.id]

        async def get_alerted_paths(db, subscription_id):
            return set(self.alerted[subscription_id])

        async def record_alerted(db, subscription_id, paths):
            self.alerted[subscription_id] |= set(paths)

        async def clear_alerted(db, subscription_id, paths):
            self.alerted[subscription_id] -= set(paths)

        async def record_delivered(db, subscription):
            subscription.failure_count, subscription.last_error = 0, None
            subscription.last_delivered_at = WHEN

        async def record_failed(db, subscription, error):
            subscription.failure_count += 1
            subscription.last_error, subscription.last_failed_at = error, WHEN

        fakes = {
            "get_repo": get_repo,
            "get_contributions": get_contributions,
            "list_subscriptions": list_subscriptions,
            "get_subscription": get_subscription,
            "webhook_already_subscribed": webhook_already_subscribed,
            "create_subscription": create_subscription,
            "delete_subscription": delete_subscription,
            "get_alerted_paths": get_alerted_paths,
            "record_alerted": record_alerted,
            "clear_alerted": clear_alerted,
            "record_delivered": record_delivered,
            "record_failed": record_failed,
            "score_files": lambda contributions: self.files,
        }
        for name, fake in fakes.items():
            monkeypatch.setattr(service, name, fake)
        return self


ARCHIVED = "the channel is archived (HTTP 410)"


class FakeSlack:
    """Records (webhook, message text); webhooks in `broken` reject messages."""

    def __init__(self, broken=()):
        self.broken = set(broken)
        self.sent = []

    def send(self, destination, message):
        if destination in self.broken:
            return SendResult(False, ARCHIVED)
        self.sent.append((destination, message["text"]))
        return SendResult(True)


def run(coro):
    return asyncio.run(coro)


def subscribe(db, slack, webhook=WEBHOOK, label="#backend", user="ana"):
    return run(subscribe_channel(None, REPO_ID, webhook, label, user, slack))


def test_subscribing_sends_the_baseline_then_saves_the_channel(monkeypatch):
    db = FakeAlertDb([risk("a.py", 0.9), risk("b.py", 0.2)]).install(monkeypatch)
    slack = FakeSlack()

    sub = subscribe(db, slack)

    assert slack.sent == [(WEBHOOK, "Cortex is now watching org/repo: 1 of 2 files are high-risk")]
    assert (sub.channel_label, sub.created_by) == ("#backend", "ana")
    assert db.alerted[sub.id] == {"a.py"}


def test_channel_is_not_saved_if_slack_rejects_the_baseline(monkeypatch):
    db = FakeAlertDb([risk("a.py", 0.9)]).install(monkeypatch)

    with pytest.raises(SubscriptionError) as err:
        subscribe(db, FakeSlack(broken={WEBHOOK}))

    assert err.value.status_code == 502
    assert ARCHIVED in str(err.value)  # tells the user why
    assert db.subscriptions == []


def test_bad_url_duplicate_or_empty_label_are_rejected_without_sending(monkeypatch):
    db = FakeAlertDb([risk("a.py", 0.9)]).install(monkeypatch)
    slack = FakeSlack()
    subscribe(db, slack)

    for webhook, label, code in [
        ("https://example.com/hook", "#x", 400),
        (OTHER_WEBHOOK, "   ", 400),
        (WEBHOOK, "#again", 409),
    ]:
        with pytest.raises(SubscriptionError) as err:
            subscribe(db, slack, webhook=webhook, label=label)
        assert err.value.status_code == code

    assert len(slack.sent) == 1 and len(db.subscriptions) == 1


def test_each_channel_gets_its_own_digest(monkeypatch):
    db = FakeAlertDb([risk("a.py", 0.9)]).install(monkeypatch)
    slack = FakeSlack()
    subscribe(db, slack, WEBHOOK, "#backend")

    # A channel added later gets its own baseline, so it starts with a.py too.
    db.files = [risk("a.py", 0.9), risk("b.py", 0.8)]
    subscribe(db, slack, OTHER_WEBHOOK, "#leads")
    assert slack.sent[-1][1] == "Cortex is now watching org/repo: 2 of 2 files are high-risk"

    results = run(run_digests(None, REPO_ID, slack))

    # Only #backend hadn't heard about b.py yet.
    assert [(r.channel_label, r.status, r.files) for r in results] == [
        ("#backend", "digest_sent", ["b.py"]),
        ("#leads", "nothing_new", []),
    ]


def test_a_broken_channel_does_not_stop_the_others_and_catches_up_later(monkeypatch):
    db = FakeAlertDb([]).install(monkeypatch)
    slack = FakeSlack()
    subscribe(db, slack, WEBHOOK, "#backend")
    subscribe(db, slack, OTHER_WEBHOOK, "#leads")

    db.files = [risk("a.py", 0.9)]
    slack.broken = {WEBHOOK}
    results = run(run_digests(None, REPO_ID, slack))
    assert [(r.channel_label, r.status) for r in results] == [("#backend", "send_failed"), ("#leads", "digest_sent")]

    slack.broken = set()
    results = run(run_digests(None, REPO_ID, slack))
    assert [(r.channel_label, r.status) for r in results] == [("#backend", "digest_sent"), ("#leads", "nothing_new")]


def test_file_that_drops_and_returns_is_reported_again(monkeypatch):
    db = FakeAlertDb([risk("a.py", 0.9)]).install(monkeypatch)
    slack = FakeSlack()
    sub = subscribe(db, slack)

    db.files = [risk("a.py", 0.3)]
    assert run(run_digests(None, REPO_ID, slack))[0].status == "nothing_new"
    assert db.alerted[sub.id] == set()

    db.files = [risk("a.py", 0.9)]
    assert run(run_digests(None, REPO_ID, slack))[0].files == ["a.py"]


def test_no_channels_means_nothing_to_do(monkeypatch):
    FakeAlertDb([risk("a.py", 0.9)]).install(monkeypatch)
    slack = FakeSlack()

    assert run(run_digests(None, REPO_ID, slack)) == []
    assert slack.sent == []


def test_only_whoever_added_a_channel_can_remove_it(monkeypatch):
    db = FakeAlertDb([]).install(monkeypatch)
    sub = subscribe(db, FakeSlack(), user="ana")

    with pytest.raises(SubscriptionError) as err:
        run(unsubscribe_channel(None, REPO_ID, sub.id, "ben"))
    assert err.value.status_code == 403 and "ana" in str(err.value)

    run(unsubscribe_channel(None, REPO_ID, sub.id, "ana"))
    assert db.subscriptions == []

    with pytest.raises(SubscriptionError) as err:
        run(unsubscribe_channel(None, REPO_ID, sub.id, "ana"))
    assert err.value.status_code == 404


def test_failed_digest_records_why_until_a_message_gets_through(monkeypatch):
    db = FakeAlertDb([]).install(monkeypatch)
    slack = FakeSlack()
    sub = subscribe(db, slack)
    assert (sub.failure_count, sub.last_delivered_at) == (0, WHEN)

    db.files = [risk("a.py", 0.9)]
    slack.broken = {WEBHOOK}
    [result] = run(run_digests(None, REPO_ID, slack))
    run(run_digests(None, REPO_ID, slack))

    assert (result.status, result.error) == ("send_failed", ARCHIVED)
    assert (sub.failure_count, sub.last_error) == (2, ARCHIVED)

    slack.broken = set()
    run(run_digests(None, REPO_ID, slack))
    assert (sub.failure_count, sub.last_error) == (0, None)


def test_nothing_new_leaves_the_status_alone(monkeypatch):
    db = FakeAlertDb([]).install(monkeypatch)
    slack = FakeSlack()
    sub = subscribe(db, slack)
    sub.failure_count, sub.last_error = 3, ARCHIVED

    assert run(run_digests(None, REPO_ID, slack))[0].status == "nothing_new"
    assert sub.failure_count == 3  # nothing was sent, so nothing was learned


def test_test_message_records_the_outcome_either_way(monkeypatch):
    db = FakeAlertDb([]).install(monkeypatch)
    slack = FakeSlack()
    sub = subscribe(db, slack)

    slack.broken = {WEBHOOK}
    after_failure = run(send_test_message(None, REPO_ID, sub.id, slack))
    assert (after_failure.failure_count, after_failure.last_error) == (1, ARCHIVED)

    slack.broken = set()
    after_fix = run(send_test_message(None, REPO_ID, sub.id, slack))
    assert (after_fix.failure_count, after_fix.last_error) == (0, None)
    assert slack.sent[-1][1] == "Test from Cortex: risk alerts for org/repo are posted to this channel."

    with pytest.raises(SubscriptionError) as err:
        run(send_test_message(None, REPO_ID, uuid.uuid4(), slack))
    assert err.value.status_code == 404

