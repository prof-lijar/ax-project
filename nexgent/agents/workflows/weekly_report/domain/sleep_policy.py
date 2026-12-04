"""Select the primary sleep finding from the product's ordered templates."""

from dataclasses import dataclass

from ax_contracts import WardSleepWeek


@dataclass(frozen=True)
class SleepFinding:
    template_id: str
    description: str
    tag: str

    @property
    def status(self) -> str:
        return self.template_id.split("_")[1]


def clock_distance(first: float, second: float) -> float:
    """Shortest distance in minutes between two local clock readings."""
    return abs((first - second + 720) % 1440 - 720)


def _clock_shift(current: float | None, previous: float | None) -> bool:
    if current is None or previous is None:
        return False
    return clock_distance(current, previous) >= 90


def assess_sleep(
    current: WardSleepWeek, previous: WardSleepWeek
) -> SleepFinding | None:
    if current.bedtime_large_days >= 3:
        return SleepFinding(
            "SLE_RISK_01",
            "잠드는 시간이 평소와 크게 달라진 날이 여러 번 있었어요.",
            "취침시간 큰 변화",
        )

    if current.bedtime_moderate_days or _clock_shift(
        current.bedtime_mean_minutes, previous.bedtime_mean_minutes
    ):
        return SleepFinding(
            "SLE_CAUTION_01",
            "잠드는 시간이 평소보다 달라진 날이 있었어요.",
            "취침시간 변화",
        )
    if current.wake_moderate_days or _clock_shift(
        current.wake_mean_minutes, previous.wake_mean_minutes
    ):
        return SleepFinding(
            "SLE_CAUTION_02",
            "일어나는 시간이 평소보다 달라진 날이 있었어요.",
            "기상시간 변화",
        )

    duration = current.duration_minutes
    baseline = previous.duration_minutes
    comparable_duration = duration is not None and baseline is not None and baseline > 0
    if comparable_duration and baseline * 0.8 <= duration < baseline * 0.9:
        return SleepFinding(
            "SLE_CAUTION_03", "수면 시간이 평소보다 조금 줄었어요.", "수면시간 감소"
        )
    count = current.awakenings
    prior = previous.awakenings
    comparable_count = count is not None and prior is not None
    if comparable_count and (
        count - prior >= 2 or (prior > 0 and count >= prior * 1.3)
    ):
        return SleepFinding(
            "SLE_CAUTION_04",
            "새벽에 깨는 횟수가 평소보다 조금 늘었어요.",
            "새벽 깸 증가",
        )

    if (
        current.bedtime_max_deviation is not None
        and current.bedtime_max_deviation <= 60
    ):
        return SleepFinding(
            "SLE_GOOD_01", "잠드는 시간이 평소와 비슷했어요.", "취침시간 일정"
        )
    if current.wake_max_deviation is not None and current.wake_max_deviation <= 60:
        return SleepFinding(
            "SLE_GOOD_02",
            "일어나는 시간이 평소와 비슷하게 유지됐어요.",
            "기상시간 일정",
        )
    if comparable_duration and baseline * 0.9 <= duration <= baseline * 1.1:
        return SleepFinding(
            "SLE_GOOD_03", "수면 시간이 평소와 비슷했어요.", "수면시간 일정"
        )
    if comparable_count and abs(count - prior) <= 1:
        return SleepFinding(
            "SLE_GOOD_04", "새벽에 깬 횟수가 평소와 비슷했어요.", "새벽 깸 평소 수준"
        )
    return None
