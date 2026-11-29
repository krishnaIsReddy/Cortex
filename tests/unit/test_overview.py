"""Unit tests for portfolio overview aggregation helpers."""

import datetime

from src.services.scoring.overview import (
    HIGH_RISK_RECENT_DAYS,
    SINGLE_OWNER_SHARE,
    STABLE_BAND,
    build_overview_metrics,
    high_risk_changed_recent,
    summarize_files,
    trend_delta_and_direction,
    worst_file,
)
from src.services.scoring.ownership import AuthorShare, FileOwnership
from src.services.scoring.trend import HIGH_RISK_THRESHOLD, TrendPoint

UTC = datetime.timezone.utc


def _file(path: str, score: float, when: datetime.datetime | None = None) -> FileOwnership:
    """Minimal FileOwnership with matching risk_score and top_author_share."""
    when = when or datetime.datetime(2026, 1, 15, tzinfo=UTC)
    return FileOwnership(
        path=path,
        risk_score=score,
        top_author="Ada",
        top_author_share=score,
        last_changed_at=when,
        authors=[
            AuthorShare(
                name="Ada",
                share=score,
                historical_share=score,
                commit_count=1,
                last_commit_at=when,
            )
        ],
    )


def _point(year: int, month: int, share: float) -> TrendPoint:
    last_day = 28 if month == 2 else 30 if month in (4, 6, 9, 11) else 31
    return TrendPoint(
        period_end=datetime.date(year, month, last_day),
        high_risk_share=share,
        high_risk_file_count=int(round(share * 10)),
        file_count=10,
        commit_count=100,
    )


def test_summarize_files_empty():
    assert summarize_files([]) == (0, 0, 0.0, 0)


def test_summarize_files_counts_high_and_single_owner():
    files = [
        _file("a.py", HIGH_RISK_THRESHOLD),  # high, not single-owner (0.7 < 0.9)
        _file("b.py", SINGLE_OWNER_SHARE),  # high + single-owner
        _file("c.py", 0.95),  # high + single-owner
        _file("d.py", 0.3),  # low
    ]

    file_count, high_count, share, single_owner = summarize_files(files)

    assert file_count == 4
    assert high_count == 3
    assert share == 0.75
    assert single_owner == 2


def test_trend_unknown_with_fewer_than_two_points():
    assert trend_delta_and_direction([]) == (None, "unknown")
    assert trend_delta_and_direction([_point(2026, 1, 0.4)]) == (None, "unknown")


def test_trend_rising_over_lookback():
    points = [
        _point(2025, 10, 0.20),
        _point(2025, 11, 0.25),
        _point(2025, 12, 0.30),
        _point(2026, 1, 0.50),  # +0.30 vs Oct
    ]
    delta, direction = trend_delta_and_direction(points)
    assert direction == "rising"
    assert abs(delta - 0.30) < 1e-9


def test_trend_falling_and_stable_band():
    falling = [
        _point(2025, 10, 0.50),
        _point(2025, 11, 0.45),
        _point(2025, 12, 0.40),
        _point(2026, 1, 0.30),
    ]
    delta, direction = trend_delta_and_direction(falling)
    assert direction == "falling"
    assert abs(delta - (-0.20)) < 1e-9

    # Within STABLE_BAND of the lookback point.
    stable_share = 0.40 + (STABLE_BAND / 2)
    stable = [
        _point(2025, 10, 0.40),
        _point(2025, 11, 0.40),
        _point(2025, 12, 0.40),
        _point(2026, 1, stable_share),
    ]
    delta, direction = trend_delta_and_direction(stable)
    assert direction == "stable"
    assert abs(delta) < STABLE_BAND


def test_trend_short_history_uses_oldest_point():
    points = [_point(2026, 1, 0.20), _point(2026, 2, 0.35)]
    delta, direction = trend_delta_and_direction(points)
    assert direction == "rising"
    assert abs(delta - 0.15) < 1e-9


def test_worst_file_picks_highest_score():
    files = [_file("low.py", 0.2), _file("high.py", 0.88)]
    path, score = worst_file(files)
    assert path == "high.py"
    assert score == 0.88


def test_high_risk_changed_recent_counts_within_window():
    now = datetime.datetime(2026, 6, 1, tzinfo=UTC)
    recent = now - datetime.timedelta(days=30)
    old = now - datetime.timedelta(days=120)
    files = [
        _file("recent-high.py", 0.95, recent),
        _file("old-high.py", 0.8, old),
        _file("recent-low.py", 0.3, recent),
    ]
    assert high_risk_changed_recent(files, now=now) == 1


def test_high_risk_changed_recent_respects_custom_window():
    now = datetime.datetime(2026, 6, 1, tzinfo=UTC)
    within_90 = now - datetime.timedelta(days=HIGH_RISK_RECENT_DAYS - 1)
    files = [_file("edge.py", 0.9, within_90)]
    assert high_risk_changed_recent(files, now=now) == 1


def test_build_overview_metrics_combines_files_and_trend():
    files = [_file("a.py", 0.95), _file("b.py", 0.2)]
    points = [_point(2025, 10, 0.1), _point(2026, 1, 0.5)]

    metrics = build_overview_metrics(files, points)

    assert metrics.file_count == 2
    assert metrics.high_risk_file_count == 1
    assert metrics.high_risk_share == 0.5
    assert metrics.single_owner_high_risk_count == 1
    assert metrics.worst_file_path == "a.py"
    assert metrics.worst_file_score == 0.95
    assert metrics.trend_direction == "rising"
    assert metrics.trend_delta is not None
