"""Aggregate each signal over the nights that actually supplied it."""

from datetime import time
from statistics import fmean
from typing import Any
from zoneinfo import ZoneInfo

from ax_contracts import WardSleepWeek

from ..domain.sleep_policy import clock_distance

# night_date and the learned HH:MM baselines are Korean local observations.
_LOCAL = ZoneInfo("Asia/Seoul")


def _clock_values(
    rows: list[dict[str, Any]], column: str, baseline: str
) -> tuple[list[float], list[float]]:
    offsets, deviations = [], []
    for row in rows:
        if row[column] is None:
            continue
        local = row[column].astimezone(_LOCAL)
        minutes = local.hour * 60 + local.minute + local.second / 60
        # Anchor to the night, so 23:50 and the following 00:10 average to midnight.
        offsets.append((local.date() - row["night_date"]).days * 1440 + minutes)
        try:
            usual = time.fromisoformat(row[baseline])
        except (ValueError, TypeError):
            continue
        deviations.append(clock_distance(minutes, usual.hour * 60 + usual.minute))
    return offsets, deviations


def aggregate_sleep_week(rows: list[dict[str, Any]]) -> WardSleepWeek:
    bedtime, bed_deviation = _clock_values(rows, "sleep_at", "usual_sleep")
    wake, wake_deviation = _clock_values(rows, "wake_at", "usual_wake")
    durations = [
        (r["wake_at"] - r["sleep_at"]).total_seconds() / 60
        for r in rows
        if r["sleep_at"] and r["wake_at"] and r["wake_at"] > r["sleep_at"]
    ]
    counts = [
        r["night_awake_count"] for r in rows if r["night_awake_count"] is not None
    ]
    return WardSleepWeek(
        duration_minutes=fmean(durations) if durations else None,
        awakenings=fmean(counts) if counts else None,
        bedtime_mean_minutes=fmean(bedtime) if bedtime else None,
        wake_mean_minutes=fmean(wake) if wake else None,
        bedtime_max_deviation=max(bed_deviation, default=None),
        wake_max_deviation=max(wake_deviation, default=None),
        bedtime_moderate_days=sum(60 < d <= 120 for d in bed_deviation),
        wake_moderate_days=sum(60 < d <= 120 for d in wake_deviation),
        bedtime_large_days=sum(d > 120 for d in bed_deviation),
    )
