"""Offline checks; no database or model credentials needed."""

import copy
import json
from contextlib import asynccontextmanager
from datetime import date

import pytest
from ax_contracts import NarrativeGenerationMetadata, WardWeeklyMetrics

from playground.tmp import rewrite_weekly_summary as repair
from workflows.weekly_report.agents.reporter.fallback import build_fallback
from workflows.weekly_report.domain.derived_metrics import build_fact_package
from workflows.weekly_report.domain.rendering import render_report
from workflows.weekly_report.tools.source_repository import _mock_delta, _snapshot


def saved_row(ward=20350, name="신잠선", week=date(2026, 11, 9)):
    current = _snapshot(ward, current=True)
    previous = _snapshot(ward, current=False)
    metrics = WardWeeklyMetrics(
        ward_id=ward,
        display_name=name,
        week_start=week,
        week_end=date.fromordinal(week.toordinal() + 7),
        current=current,
        previous=previous,
        delta=_mock_delta(current, previous),
    )
    report = render_report(
        metrics,
        build_fallback(build_fact_package(metrics)),
        "template_fallback",
        NarrativeGenerationMetadata(
            prompt_version="test", validation_status="fallback"
        ),
    )
    data = report.template_data.model_dump(mode="json")
    data["weekly_summary"] = repair.GENERIC
    return {
        "ward_id": ward,
        "week_start_date": week.isoformat(),
        "report_data": data,
        "updated_at": "2026-11-16T00:00:00+00:00",
    }


class Database:
    def __init__(self, rows):
        self.rows = copy.deepcopy(rows)
        self.writes = 0

    @asynccontextmanager
    async def transaction(self, **kwargs):
        before = copy.deepcopy(self.rows)
        try:
            yield
        except Exception:
            self.rows = before
            raise

    async def fetch(self, query, *args):
        if query.lstrip().startswith("SELECT"):
            if "starts_with" in query:
                opening, weeks = args
                return [
                    {"snapshot": json.dumps(row)}
                    for row in self.rows
                    if row["ward_id"] == 22886
                    and row["report_data"]["basic_info"]["subscriber_name"] == "권성님"
                    and row["report_data"]["weekly_summary"].startswith(opening)
                    and date.fromisoformat(row["week_start_date"]) in weeks
                ]
            wards, generic, weeks = args
            assert wards == list(repair.WARD_IDS)
            assert "report_data->>'weekly_summary' = $2" in query
            return [
                {"snapshot": json.dumps(row)}
                for row in self.rows
                if row["ward_id"] in wards
                and row["report_data"]["weekly_summary"] == generic
                and (
                    weeks is None or date.fromisoformat(row["week_start_date"]) in weeks
                )
            ]
        self.writes += 1
        ward, week, summary, snapshot, generic = args
        assert "jsonb_set(report_data, '{weekly_summary}'" in query
        assert "to_jsonb(r) = $4::jsonb" in query
        assert "updated_at=" not in query
        matches = [
            row
            for row in self.rows
            if row == json.loads(snapshot)
            and row["ward_id"] == ward
            and row["week_start_date"] == week.isoformat()
            and row["report_data"]["weekly_summary"] == generic
        ]
        for row in matches:
            row["report_data"]["weekly_summary"] = summary
        return [{"snapshot": json.dumps(row)} for row in matches]


class BrokenModel:
    async def complete(self, *args, **kwargs):
        raise RuntimeError("Offline model failure")


@pytest.mark.asyncio
async def test_repairs_only_matching_wards_weeks_and_summary_field():
    rows = [
        saved_row(ward, name)
        for ward, name in [(20350, "신잠선"), (22886, "권성님"), (23939, "어르신")]
    ]
    rows += [saved_row(999, "다른분"), saved_row(20350, week=date(2026, 11, 2))]
    rows[-1]["report_data"]["weekly_summary"] = "이미 의미 있는 총평이에요."
    db = Database(rows)
    plans = await repair.make_plan(db, repair.TABLES["local"], BrokenModel())
    assert len(plans) == 3
    assert db.writes == 0 and db.rows == rows  # Preview is read-only.
    await repair.apply_plan(db, repair.TABLES["local"], plans)
    for index, row in enumerate(db.rows):
        if index < 3:
            assert row["report_data"]["weekly_summary"] != repair.GENERIC
            assert "활동" in row["report_data"]["weekly_summary"]
            if row["ward_id"] == 22886:
                assert row["report_data"]["weekly_summary"].startswith(
                    "지난 한 주 권성님님은"
                )
            restored = copy.deepcopy(row)
            restored["report_data"]["weekly_summary"] = repair.GENERIC
            assert restored == rows[index]
        else:
            assert row == rows[index]
    assert await repair.make_plan(db, repair.TABLES["local"], BrokenModel()) == []


@pytest.mark.asyncio
async def test_week_filter_and_concurrent_change_roll_back_all_updates():
    db = Database(
        [
            saved_row(),
            saved_row(22886, "권성님"),
            saved_row(20350, week=date(2026, 11, 2)),
        ]
    )
    plans = await repair.make_plan(
        db,
        repair.TABLES["local"],
        BrokenModel(),
        [date(2026, 11, 9)],
    )
    assert len(plans) == 2
    db.rows[1]["report_data"]["weekly_summary"] = "다른 작업에서 고친 총평이에요."
    before = copy.deepcopy(db.rows)
    with pytest.raises(ValueError, match="concurrently"):
        await repair.apply_plan(db, repair.TABLES["local"], plans)
    assert db.rows == before


@pytest.mark.asyncio
async def test_generic_generation_never_reaches_write(monkeypatch):
    from ax_contracts import WeeklyNarrative

    async def generic(*args):
        return (
            WeeklyNarrative(headline=repair.GENERIC, analysis_text=""),
            "template_fallback",
            NarrativeGenerationMetadata(
                prompt_version="test", validation_status="fallback"
            ),
        )

    monkeypatch.setattr(repair, "generate_narrative", generic)
    db = Database([saved_row()])
    with pytest.raises(ValueError, match="No meaningful summary"):
        await repair.make_plan(db, repair.TABLES["local"], BrokenModel())
    assert db.writes == 0


@pytest.mark.asyncio
async def test_model_receives_saved_findings_without_raw_report_or_measurements():
    row = saved_row()
    # Deliberately change a stored number without changing its saved finding.
    # Repair must use the finding, never recompute or pass raw numbers to the LLM.
    row["report_data"]["living_activity"]["activity_detection"]["metrics"][
        "current_week"
    ] = 987654
    facts = repair.facts_from_saved_report(row["report_data"])
    narrative = build_fallback(facts)
    expected = f"{narrative.headline} {narrative.analysis_text}"

    class Model:
        async def complete(self, messages, **kwargs):
            payload = messages[0]["content"].split("<가입자_주간_데이터>")[1]
            assert "신잠선" in payload
            assert facts.weekly_report_data.living_activity.description in payload
            assert "987654" not in payload
            assert "weekly_summary" not in payload
            assert "위험 관리" not in payload
            return expected

    db = Database([row])
    plans = await repair.make_plan(db, repair.TABLES["local"], Model())
    assert plans[0][1] == expected
    assert db.rows == [row]


@pytest.mark.asyncio
async def test_name_only_repair_is_week_scoped_and_preserves_every_other_word():
    row = saved_row(22886, "권성님")
    facts = repair.facts_from_saved_report(row["report_data"])
    narrative = build_fallback(facts)
    correct = f"{narrative.headline} {narrative.analysis_text}"
    row["report_data"]["weekly_summary"] = correct.replace("권성님님", "권성님")
    other_week = copy.deepcopy(row)
    other_week["week_start_date"] = "2026-11-02"
    db = Database([row, other_week, saved_row()])
    plans = await repair.make_plan(
        db,
        repair.TABLES["local"],
        None,
        [date(2026, 11, 9)],
        True,
    )
    assert len(plans) == 1 and plans[0][1] == correct
    await repair.apply_plan(db, repair.TABLES["local"], plans)
    assert db.rows[0]["report_data"]["weekly_summary"] == correct
    assert db.rows[1:] == [other_week, saved_row()]
    assert (
        await repair.make_plan(
            db,
            repair.TABLES["local"],
            None,
            [date(2026, 11, 9)],
            True,
        )
        == []
    )
    with pytest.raises(ValueError, match="explicit"):
        await repair.make_plan(db, repair.TABLES["local"], None, None, True)


@pytest.mark.parametrize("fail_start", [False, True])
def test_production_tunnel_uses_private_password_pipe_and_always_cleans_up(
    monkeypatch,
    fail_start,
):
    settings = {
        "LIVE_PROD_SSH_HOST": "example.test",
        "LIVE_PROD_SSH_ID": "operator",
        "LIVE_PROD_DB_HOST": "db.internal",
        "LIVE_PROD_SSH_PASSWORD": "private-test-password",
        "LIVE_PROD_TUNNEL_PORT": "15432",
        "LIVE_PROD_DB_PORT": "5432",
    }
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(repair.shutil, "which", lambda name: f"/usr/bin/{name}")
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        assert settings["LIVE_PROD_SSH_PASSWORD"] not in " ".join(command)
        if command[0] == "sshpass":
            (fd,) = kwargs["pass_fds"]
            assert repair.os.read(fd, 100) == b"private-test-password\n"
            assert "StrictHostKeyChecking=yes" in command
            assert "ExitOnForwardFailure=yes" in command
            if fail_start:
                raise repair.subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(repair.subprocess, "run", run)
    error = repair.subprocess.CalledProcessError if fail_start else RuntimeError
    with pytest.raises(error), repair.production_tunnel():
        raise RuntimeError("simulated database failure")
    assert len(calls) == 2
    assert calls[1][-3:-1] == ["-O", "exit"]
    assert calls[0][calls[0].index("-S") + 1] == calls[1][calls[1].index("-S") + 1]
