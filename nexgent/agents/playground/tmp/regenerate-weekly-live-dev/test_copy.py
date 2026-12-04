"""Exercise the real copy SQL using connection-private tables on the local DB."""

import json
import os
from datetime import date, timedelta

import asyncpg
import pytest
import run
from dotenv import load_dotenv

pytestmark = pytest.mark.skipif(
    os.getenv("TEST_WEEKLY_DEV_COPY") != "1",
    reason="requires local PostgreSQL TEMP permission",
)


@pytest.mark.asyncio
async def test_exact_ward_scope_retry_and_rollback(monkeypatch):
    load_dotenv(run.ROOT / ".env")
    dsn = run.WeeklyReportStorageSettings.from_env().dsn
    src = await asyncpg.connect(dsn)
    dst = await asyncpg.connect(dsn)
    week = date(2026, 11, 16)
    records = "ward_id bigint, week_start_date date, week_end_date date, weekly_score smallint, weekly_status text, report_data jsonb, created_at timestamptz default now(), updated_at timestamptz default now(), primary key(ward_id,week_start_date)"
    try:
        monkeypatch.setattr(run, "LOCAL", "pg_temp.fixture_reports")
        await src.execute(f"CREATE TEMP TABLE fixture_reports ({records})")
        await dst.execute(f"CREATE TEMP TABLE resources_ward_weekly_report ({records})")
        await dst.execute("CREATE TEMP TABLE resources_ward (id bigint primary key)")
        await dst.execute("INSERT INTO resources_ward VALUES (1),(2),(3)")
        data = {
            "basic_info": {"risk_score": None, "status": "자료 없음"},
            "sleep_pattern": {"tag": "정보 부족"},
        }
        await src.executemany(
            f"INSERT INTO pg_temp.fixture_reports ({run.COLUMNS}) VALUES ($1,$2,$3,NULL,'자료 없음',$4::jsonb)",
            [
                (i, week, week + timedelta(days=6), json.dumps(data))
                for i in (1, 2, 3, 4)
            ],
        )
        await dst.execute(
            "INSERT INTO pg_temp.resources_ward_weekly_report (ward_id,week_start_date,report_data) VALUES(1,$1,'{}')",
            week,
        )
        receipts = dict.fromkeys((1, 2, 4), run.digest(data))
        with pytest.raises(run.CopyError, match="differs"):
            await run.copy_week(src, dst, week, {**receipts, 2: "bad"}, "pg_temp")
        assert (
            await dst.fetchval(
                "SELECT report_data FROM pg_temp.resources_ward_weekly_report"
            )
            == "{}"
        )
        result = await run.copy_week(src, dst, week, receipts, "pg_temp")
        assert result == {
            "verified_on_dev": 2,
            "inserted_or_updated": 2,
            "unchanged": 0,
            "missing_dev_wards": 1,
        }
        assert await dst.fetchval(
            "SELECT array_agg(ward_id ORDER BY ward_id) FROM pg_temp.resources_ward_weekly_report"
        ) == [1, 2]
        assert (await run.copy_week(src, dst, week, receipts, "pg_temp"))[
            "unchanged"
        ] == 2
    finally:
        await dst.close()
        await src.close()
