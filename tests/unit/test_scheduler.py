import asyncio

import pytest

import src.main
from src.services.scheduling.scheduler import JOB_ID, build_scheduler


def test_schedule_is_a_daily_cron_in_utc():
    scheduler = build_scheduler("0 3 * * *")
    job = scheduler.get_job(JOB_ID)

    fields = {field.name: str(field) for field in job.trigger.fields}
    assert (fields["hour"], fields["minute"], fields["day"]) == ("3", "0", "*")
    assert str(job.trigger.timezone) == "UTC"
    assert job.max_instances == 1  # never overlaps a run that's still going


def test_invalid_schedule_is_rejected():
    with pytest.raises(ValueError):
        build_scheduler("every night at 3")


class FakeScheduler:
    def __init__(self):
        self.started = self.stopped = False

    def start(self):
        self.started = True

    def shutdown(self, wait):
        self.stopped = True


def run_app_lifespan():
    async def go():
        async with src.main.lifespan(src.main.app):
            pass
    asyncio.run(go())


def test_app_starts_and_stops_the_schedule(monkeypatch):
    fake = FakeScheduler()
    monkeypatch.setattr(src.main.settings, "reanalyze_enabled", True)
    monkeypatch.setattr(src.main, "build_scheduler", lambda schedule: fake)

    run_app_lifespan()

    assert fake.started and fake.stopped


def test_disabled_means_no_schedule(monkeypatch):
    built = []
    monkeypatch.setattr(src.main.settings, "reanalyze_enabled", False)
    monkeypatch.setattr(src.main, "build_scheduler", lambda schedule: built.append(schedule))

    run_app_lifespan()

    assert built == []
