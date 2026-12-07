"""Runs the nightly re-analysis on a schedule, inside the API process.

Started and stopped with the app (see the lifespan in src/main.py). The
schedule is a cron expression in UTC from REANALYZE_SCHEDULE, e.g. the
default "0 3 * * *" is every day at 03:00 UTC.
"""

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from src.services.scheduling.reanalyze import reanalyze_all_repos

JOB_ID = "nightly-reanalysis"


def build_scheduler(schedule: str) -> AsyncIOScheduler:
    """A scheduler that runs the re-analysis on `schedule` (cron, UTC).
    Raises ValueError for an invalid cron expression."""
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        reanalyze_all_repos,
        CronTrigger.from_crontab(schedule, timezone="UTC"),
        id=JOB_ID,
        max_instances=1,  # never overlap with a run that's still going
        coalesce=True,  # if runs were missed (e.g. the server was down), do one, not several
        misfire_grace_time=60 * 60,  # still run if the server was busy or restarting, up to an hour late
    )
    return scheduler
