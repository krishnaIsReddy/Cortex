"""Portfolio overview: roll up per-file risk and trend into one row per repo.

Pure Python helpers (no database / web), so they are easy to unit test.
Thresholds match the dashboard: High risk is score >= 0.7 (riskLevels.js /
trend.HIGH_RISK_THRESHOLD). Single-owner means topAuthorShare >= 0.9 among
those high-risk files.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass

from src.services.scoring.ownership import FileOwnership
from src.services.scoring.trend import HIGH_RISK_THRESHOLD, TrendPoint

# High-risk files owned almost entirely by one person.
SINGLE_OWNER_SHARE = 0.9

# Compare the latest high-risk share to this many months earlier.
TREND_LOOKBACK_MONTHS = 3

# |delta| below this counts as Stable rather than Rising/Falling.
STABLE_BAND = 0.02

# High-risk files changed on or after (now - this many days) count as recently active.
HIGH_RISK_RECENT_DAYS = 90


@dataclass(frozen=True)
class RepoOverviewMetrics:
    """Aggregated risk stats for one repository in the portfolio table."""

    file_count: int
    high_risk_file_count: int
    high_risk_share: float  # 0 to 1; 0 when file_count is 0
    single_owner_high_risk_count: int
    high_risk_changed_recent_count: int
    worst_file_path: str | None
    worst_file_score: float | None
    trend_delta: float | None  # latest share minus lookback; None if unknown
    trend_direction: str  # "rising" | "stable" | "falling" | "unknown"


def summarize_files(files: list[FileOwnership]) -> tuple[int, int, float, int]:
    """Return (file_count, high_risk_count, high_risk_share, single_owner_count)."""
    file_count = len(files)
    high_risk = [f for f in files if f.risk_score >= HIGH_RISK_THRESHOLD]
    high_risk_count = len(high_risk)
    high_risk_share = (high_risk_count / file_count) if file_count else 0.0
    single_owner_count = sum(
        1 for f in high_risk if f.top_author_share >= SINGLE_OWNER_SHARE
    )
    return file_count, high_risk_count, high_risk_share, single_owner_count


def worst_file(files: list[FileOwnership]) -> tuple[str | None, float | None]:
    """Return (path, risk_score) for the highest-scored file, or (None, None)."""
    if not files:
        return None, None
    top = max(files, key=lambda f: f.risk_score)
    return top.path, top.risk_score


def high_risk_changed_recent(
    files: list[FileOwnership],
    *,
    days: int = HIGH_RISK_RECENT_DAYS,
    now: datetime.datetime | None = None,
) -> int:
    """High-risk files whose last change falls within the last `days` days."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    cutoff = now - datetime.timedelta(days=days)
    count = 0
    for file in files:
        if file.risk_score < HIGH_RISK_THRESHOLD:
            continue
        changed = file.last_changed_at
        if changed.tzinfo is None:
            changed = changed.replace(tzinfo=datetime.timezone.utc)
        if changed >= cutoff:
            count += 1
    return count


def trend_delta_and_direction(
    points: list[TrendPoint],
    lookback_months: int = TREND_LOOKBACK_MONTHS,
    stable_band: float = STABLE_BAND,
) -> tuple[float | None, str]:
    """Compare the latest high_risk_share to ~lookback_months earlier.

    Needs at least two trend points. With a short history, compares against the
    oldest available point instead of inventing Stable.
    """
    if len(points) < 2:
        return None, "unknown"

    latest = points[-1]
    earlier_index = max(0, len(points) - 1 - lookback_months)
    earlier = points[earlier_index]
    delta = latest.high_risk_share - earlier.high_risk_share

    if abs(delta) < stable_band:
        direction = "stable"
    elif delta > 0:
        direction = "rising"
    else:
        direction = "falling"

    return delta, direction


def build_overview_metrics(
    files: list[FileOwnership],
    trend_points: list[TrendPoint],
) -> RepoOverviewMetrics:
    """Combine current file scores and monthly trend into one portfolio row."""
    file_count, high_risk_count, high_risk_share, single_owner = summarize_files(files)
    delta, direction = trend_delta_and_direction(trend_points)
    worst_path, worst_score = worst_file(files)
    return RepoOverviewMetrics(
        file_count=file_count,
        high_risk_file_count=high_risk_count,
        high_risk_share=high_risk_share,
        single_owner_high_risk_count=single_owner,
        high_risk_changed_recent_count=high_risk_changed_recent(files),
        worst_file_path=worst_path,
        worst_file_score=worst_score,
        trend_delta=delta,
        trend_direction=direction,
    )
