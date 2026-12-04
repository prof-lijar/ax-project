import json
import os
from contextlib import asynccontextmanager
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import asyncpg
import pytest
from ax_contracts import (
    NarrativeGenerationMetadata,
    WardSleepWeek,
    WeeklyNarrative,
    WeeklyReportRequest,
)
from run import compute_sections, migrate_week, patch_week, refresh_report, run_weeks

from workflows.weekly_report.domain.rendering import render_report, render_sleep_section
from workflows.weekly_report.domain.sleep_policy import assess_sleep
from workflows.weekly_report.tools.source_repository import (
    MockWeeklyReportSourceRepository,
)

WEEK = date(2026, 11, 30)


@pytest.mark.asyncio
async def test_compute_sections_separates_weeks_and_preserves_zero():
    row = {
        "ward_id": 1,
        "night_date": WEEK,
        "sleep_at": datetime.fromisoformat("2026-11-30T22:00:00+09:00"),
        "wake_at": datetime.fromisoformat("2026-12-01T06:00:00+09:00"),
        "night_awake_count": 0,
        "usual_sleep": "22:00",
        "usual_wake": "06:00",
    }
    source = AsyncMock()
    source.fetch.return_value = [row]
    sections = await compute_sections(source, [1, 2], WEEK)
    current = sections[1][0].model_dump()
    assert current["average_sleep_duration"]["metrics"]["current_week"] == 480
    assert current["average_sleep_duration"]["metrics"]["previous_week"] is None
    assert current["average_night_awakenings"]["metrics"]["current_week"] == 0
    assert sections[2][0].tag == "정보 부족"


@pytest.mark.asyncio
async def test_refresh_rewrites_summary_and_prioritizes_sleep_guidance():
    request = WeeklyReportRequest(week_start=WEEK, ward_ids=[101])
    metrics = (await MockWeeklyReportSourceRepository().load(request)).items[0]
    report = render_report(
        metrics,
        WeeklyNarrative(headline="기존 총평입니다."),
        "llm",
        NarrativeGenerationMetadata(prompt_version="test", validation_status="passed"),
    )
    data = report.template_data.model_dump(mode="json")
    data["template_version"] = "weekly-report-v5"
    data.pop("sleep_pattern")
    current = WardSleepWeek(bedtime_large_days=3)
    previous = WardSleepWeek()
    sleep = render_sleep_section(current, previous)
    finding = assess_sleep(current, previous)
    patch = refresh_report(data, sleep, finding)
    assert set(patch) == {"sleep_pattern", "weekly_summary", "guardian_actions"}
    assert patch["sleep_pattern"]["template_id"] == "SLE_RISK_01"
    assert "잠드는 시간" in patch["weekly_summary"]
    assert "기존 총평" not in patch["weekly_summary"]
    assert any(
        card["template_id"] == "GUI_SLEEP_02"
        for card in patch["guardian_actions"]["items"]
    )
    assert len(patch["guardian_actions"]["items"]) <= 3
    no_sleep = refresh_report(data, render_sleep_section(previous, previous), None)
    assert not any(
        (card["template_id"] or "").startswith("GUI_SLEEP_")
        for card in no_sleep["guardian_actions"]["items"]
    )


@pytest.mark.asyncio
async def test_patch_missing_and_placeholder_sleep_in_selected_week(monkeypatch):
    dsn = os.getenv("WEEKLY_REPORT_TEST_DATABASE_DSN")
    if not dsn:
        pytest.skip("Set WEEKLY_REPORT_TEST_DATABASE_DSN to a test PostgreSQL instance")
    db = await asyncpg.connect(dsn)
    try:
        await db.execute("""
            CREATE TEMP TABLE resources_ward_weekly_report (
                ward_id bigint, week_start_date date, report_data jsonb,
                updated_at timestamptz, PRIMARY KEY (ward_id, week_start_date)
            );
            INSERT INTO resources_ward_weekly_report VALUES
                (1,'2026-11-30','{"weekly_summary":"preserve","template_version":"weekly-report-v5"}',NULL),
                (2,'2026-11-30','{"sleep_pattern":{"tag":"existing","average_night_awakenings":{"metrics":{"current_week":0}}}}',NULL),
                (3,'2026-11-30','{"sleep_pattern":null}',NULL),
                (1,'2026-11-23','{}',NULL),
                (4,'2026-11-30','[]',NULL),
                (5,'2026-11-30','{"sleep_pattern":{"tag":"정보 부족"}}',NULL)
        """)
        source = AsyncMock()
        source.fetch.return_value = []
        patch = {
            "sleep_pattern": {
                "tag": "added",
                "average_sleep_duration": {"metrics": {"current_week": 420}},
            },
            "weekly_summary": "refreshed",
            "guardian_actions": {"items": []},
        }
        monkeypatch.setattr("run.refresh_report", lambda *_: patch)
        options = {
            "schema": "pg_temp",
            "week": WEEK,
            "mode": "backfill",
            "missing_only": True,
        }
        all_reports = await patch_week(
            db, source, **(options | {"missing_only": False})
        )
        assert all_reports["ready"] == 4
        preview = await patch_week(db, source, **options)
        assert (
            preview["ready"],
            preview["already_present"],
            preview["invalid_report"],
            preview["placeholder_sleep"],
            preview["has_sleep_readings"],
        ) == (3, 2, 1, 1, 1)
        assert (
            await db.fetchval(
                "SELECT count(*) FROM resources_ward_weekly_report WHERE updated_at IS NOT NULL"
            )
            == 0
        )
        assert (await patch_week(db, source, **options, write=True))["updated"] == 3

        def refresh_again(data, *_):
            if data.get("sleep_pattern", {}).get("tag") == "existing":
                return patch | {"sleep_pattern": data["sleep_pattern"]}
            return patch

        monkeypatch.setattr("run.refresh_report", refresh_again)
        repeated = await patch_week(
            db, source, **(options | {"missing_only": False}), write=True
        )
        assert repeated["already_matched"] == 3
        assert repeated["updated"] == 4
        rows = await db.fetch(
            "SELECT * FROM resources_ward_weekly_report ORDER BY week_start_date, ward_id"
        )
        assert [bool(row["updated_at"]) for row in rows] == [
            False,
            True,
            True,
            True,
            False,
            True,
        ]
        data = json.loads(rows[1]["report_data"])
        assert data == {"template_version": "weekly-report-v5", **patch}
        assert json.loads(rows[2]["report_data"])["sleep_pattern"]["tag"] == "existing"
        assert json.loads(rows[5]["report_data"]) == patch
    finally:
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("requested", [None, WEEK])
async def test_week_scope_and_output(requested, monkeypatch, capsys):
    oldest = date(2026, 11, 2)
    target = AsyncMock()
    target.fetch.return_value = [
        {"week_start_date": oldest},
        {"week_start_date": WEEK},
    ]
    patch = AsyncMock(return_value={"updated": 2})
    monkeypatch.setattr("run.patch_week", patch)
    args = SimpleNamespace(
        week_start=requested,
        target="local",
        mode="backfill",
        write=True,
        missing_only=False,
    )
    await run_weeks(target, None, "archive", args)
    captured = capsys.readouterr()
    receipts = [json.loads(line) for line in captured.out.splitlines()]
    assert "starting backfill with writes enabled" in captured.err
    assert "committed" in captured.err
    if requested is None:
        assert "ORDER BY week_start_date" in target.fetch.await_args.args[0]
        assert [call.kwargs["week"] for call in patch.await_args_list] == [oldest, WEEK]
        assert receipts[-1]["weeks_processed"] == 2
        assert receipts[-1]["updated"] == 4
    else:
        target.fetch.assert_not_awaited()
        patch.assert_awaited_once()
        assert receipts[0]["week_start"] == WEEK.isoformat()
        assert len(receipts) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("write", [False, True])
async def test_migrate_inserts_missing_reports_and_patches_existing(monkeypatch, write):
    @asynccontextmanager
    async def transaction(**_kwargs):
        yield

    data = {
        "sleep_pattern": {"tag": "data"},
        "weekly_summary": "local",
        "guardian_actions": {},
        "living_activity": {"local": True},
    }
    source = AsyncMock()
    source.fetch.side_effect = [
        [
            {
                "ward_id": ward,
                "week_start_date": WEEK,
                "week_end_date": WEEK,
                "weekly_score": 80,
                "weekly_status": "GOOD",
                "created_at": None,
                "data": json.dumps(data),
            }
            for ward in (1, 2, 3)
        ],
        [],
    ]
    target = SimpleNamespace(
        transaction=transaction,
        fetch=AsyncMock(
            side_effect=[
                [
                    {"id": 1, "existing_id": None, "data": None, "has_readings": False},
                    {
                        "id": 2,
                        "existing_id": 2,
                        "data": json.dumps({"living_activity": {"live": True}}),
                        "has_readings": False,
                    },
                ],
                [{"ok": True}],
                [{"ok": True}],
            ]
        ),
    )
    monkeypatch.setattr("run.WeeklyReportTemplateData.model_validate", lambda _: None)
    result = await migrate_week(target, source, schema="ansimk", week=WEEK, write=write)
    assert (
        result["to_insert"],
        result["to_update"],
        result["skipped_missing_ward"],
    ) == (1, 1, 1)
    if not write:
        assert target.fetch.await_count == 1
        assert result["inserted"] == result["updated"] == 0
    else:
        assert result["inserted"] == result["updated"] == 1
        assert (
            json.loads(target.fetch.await_args_list[1].args[1])[0]["report_data"]
            == data
        )
        patched = json.loads(target.fetch.await_args_list[2].args[2])[0]["report_data"]
        assert patched == data | {"living_activity": {"live": True}}
