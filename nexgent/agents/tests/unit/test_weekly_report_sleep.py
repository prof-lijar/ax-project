from datetime import date, datetime, timedelta, timezone

import pytest
from ax_contracts import (
    NarrativeGenerationMetadata,
    WardSleepWeek,
    WeeklyReportTemplateData,
)

from workflows.weekly_report.agents.reporter.fallback import build_fallback
from workflows.weekly_report.agents.reporter.policy import validate_summary_text
from workflows.weekly_report.agents.reporter.prompt import build_messages
from workflows.weekly_report.domain.derived_metrics import build_fact_package
from workflows.weekly_report.domain.rendering import render_report
from workflows.weekly_report.domain.sleep_policy import assess_sleep
from workflows.weekly_report.source.calculator import calculate_metrics
from workflows.weekly_report.source.sleep import aggregate_sleep_week


@pytest.mark.parametrize(
    ("current", "previous", "rule"),
    [
        ({"bedtime_max_deviation": 60}, {}, "SLE_GOOD_01"),
        ({"wake_max_deviation": 60}, {}, "SLE_GOOD_02"),
        ({"duration_minutes": 450}, {"duration_minutes": 500}, "SLE_GOOD_03"),
        ({"awakenings": 1}, {"awakenings": 0}, "SLE_GOOD_04"),
        ({"bedtime_moderate_days": 1}, {}, "SLE_CAUTION_01"),
        (
            {"bedtime_mean_minutes": 1450},
            {"bedtime_mean_minutes": 1360},
            "SLE_CAUTION_01",
        ),
        ({"wake_moderate_days": 1}, {}, "SLE_CAUTION_02"),
        ({"wake_mean_minutes": 480}, {"wake_mean_minutes": 390}, "SLE_CAUTION_02"),
        ({"duration_minutes": 400}, {"duration_minutes": 500}, "SLE_CAUTION_03"),
        ({"awakenings": 2}, {"awakenings": 0}, "SLE_CAUTION_04"),
        ({"awakenings": 1.3}, {"awakenings": 1}, "SLE_CAUTION_04"),
        ({"bedtime_large_days": 3, "wake_moderate_days": 1}, {}, "SLE_RISK_01"),
        ({"bedtime_large_days": 2}, {}, None),
        ({"duration_minutes": 390}, {"duration_minutes": 500}, None),
        ({}, {}, None),
    ],
)
def test_sleep_rule_boundaries_and_priority(current, previous, rule):
    result = assess_sleep(WardSleepWeek(**current), WardSleepWeek(**previous))
    assert (result.template_id if result else None) == rule


START = date(2026, 11, 16)
KST = timezone(timedelta(hours=9))


def night(day, hour, count, duration=480, usual="22:00"):
    bedtime = datetime.combine(day, datetime.min.time(), KST) + timedelta(hours=hour)
    return {
        "ward_id": 1,
        "night_date": day,
        "sleep_at": bedtime,
        "wake_at": bedtime + timedelta(minutes=duration) if duration else None,
        "night_awake_count": count,
        "usual_sleep": usual,
        "usual_wake": None,
    }


def test_midnight_and_independent_weekly_denominators():
    rows = [
        night(START, 23.5, 0, 480, "00:30"),
        night(START + timedelta(days=1), 24.5, None, 420, "22:30"),
        night(START + timedelta(days=2), 25, 2, None, "22:30"),
    ]
    week = aggregate_sleep_week(rows)
    assert week.duration_minutes == 450
    assert week.awakenings == 1
    assert week.bedtime_moderate_days == 1
    assert week.bedtime_large_days == 1
    assert week.bedtime_mean_minutes == pytest.approx((23.5 + 24.5 + 25) * 60 / 3)


def report_from(nights, *, received=True):
    (metrics,) = calculate_metrics(
        ward_names={1: "민서"},
        week_start=START,
        daily_rows=[],
        risk_rows=[],
        dispatch_rows=[],
        previous_activity_totals={},
        sleep_rows=nights,
    )
    if received:
        metrics.current.daily_summary_count = 1
        metrics.current.device_good_count = 1
        metrics.current.device_power_count = metrics.current.device_position_count = 0
    facts = build_fact_package(metrics)
    narrative = build_fallback(facts)
    report = render_report(
        metrics,
        narrative,
        "template_fallback",
        NarrativeGenerationMetadata(
            prompt_version="test", validation_status="fallback"
        ),
    )
    return facts, report


@pytest.mark.parametrize("received", [True, False])
def test_sleep_survives_source_summary_fallback_and_report_json(received):
    nights = [night(START + timedelta(days=i), 25, 0) for i in range(3)]
    nights.append(night(START - timedelta(days=1), 22, 1, 420))
    facts, report = report_from(nights, received=received)
    payload = report.template_data
    assert payload.template_version == "weekly-report-v6"
    sleep = payload.sleep_pattern
    assert sleep.template_id == "SLE_RISK_01"
    assert sleep.average_sleep_duration.metrics.previous_week_display == "7시간 0분"
    assert sleep.average_night_awakenings.metrics.current_week_display == "0회"
    assert "GUI_SLEEP_02" in [
        item.template_id for item in payload.guardian_actions.items
    ]
    assert "잠드는 시간" in payload.weekly_summary
    assert (
        validate_summary_text(payload.weekly_summary, facts) == payload.weekly_summary
    )
    with pytest.raises(ValueError, match="sleep finding"):
        validate_summary_text(
            payload.weekly_summary.replace(
                facts.weekly_report_data.sleep_pattern.description,
                "수면 시간이 비슷했어요.",
            ),
            facts,
        )
    prompt = build_messages(facts)[0]["content"].split("<가입자_주간_데이터>")[-1]
    assert "잠드는 시간이" in prompt and "480" not in prompt and "01:00" not in prompt
    legacy = payload.model_dump(exclude={"sleep_pattern"})
    legacy["template_version"] = "weekly-report-v5"
    assert WeeklyReportTemplateData.model_validate(legacy).sleep_pattern is None


def test_partial_night_preserves_zero_and_does_not_invent_sleep_comparison():
    row = night(START, 21, 0, duration=None, usual=None)
    facts, report = report_from([row])
    sleep = report.template_data.sleep_pattern
    assert sleep.average_night_awakenings.metrics.current_week == 0
    assert sleep.average_sleep_duration.metrics.current_week_display == "-"
    assert sleep.description == "지난 주는 수면시간을 살펴볼 정보가 부족했어요."
    assert facts.weekly_report_data.sleep_pattern is None


@pytest.mark.asyncio
async def test_model_retries_when_it_omits_caution_finding():
    from workflows.weekly_report.agents.reporter.narrative import generate_narrative

    facts, report = report_from([night(START, 23.5, 1)])
    assert "GUI_SLEEP_01" in [
        c.template_id for c in report.template_data.guardian_actions.items
    ]
    valid = report.template_data.weekly_summary
    observation = facts.weekly_report_data.sleep_pattern.description
    responses = iter([valid.replace(observation, "").strip(), valid])

    class Model:
        async def complete(self, messages, **kwargs):
            return next(responses)

    narrative, mode, _ = await generate_narrative(Model(), facts)
    assert mode == "llm"
    assert observation in f"{narrative.headline} {narrative.analysis_text}"
