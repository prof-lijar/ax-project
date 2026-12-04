"""Regenerate the last completed week locally, then copy those reports to live-dev."""

import argparse
import asyncio
import json
import subprocess
import sys
from contextlib import AsyncExitStack
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from generate import digest

from apps.weekly_report_scheduler.submit import (
    previous_completed_week_start,
    validate_regeneration_key,
)
from playground.migrate.migrate_weekly_risk_counts import log, progress
from workflows.daily_risk_counts.live_copy import (
    DevSettings,
    MigrationError,
    dev_tunnel,
)
from workflows.weekly_report.bulk.report_store import (
    WeeklyReportStorageSettings,
)

LOCAL = "archive.resources_ward_weekly_report"
COLUMNS = (
    "ward_id, week_start_date, week_end_date, weekly_score, weekly_status, report_data"
)
VALUES = "week_end_date", "weekly_score", "weekly_status", "report_data"


class CopyError(RuntimeError):
    """Operator-facing failure without connection or report contents."""


def generate_local(week, run_key, sudo):
    compose = ROOT.parent / "compose.yaml"
    cmd = [
        "docker",
        "compose",
        "-p",
        "nexgent",
        "-f",
        str(compose),
        "exec",
        "-T",
        "weekly-report-worker",
        "/app/.venv/bin/python",
        "-u",
        "-",
        str(week),
        run_key,
    ]
    if sudo:
        # Validate sudo before redirecting stdin to the worker's Python script.
        subprocess.run(["sudo", "-v"], check=True)
        cmd[:0] = ["sudo", "-n"]
    with (HERE / "generate.py").open("rb") as script:
        result = subprocess.run(cmd, stdin=script, stdout=subprocess.PIPE, check=True)
    return {int(k): v for k, v in json.loads(result.stdout).items()}


async def stage_reports(source, target, week, receipts, table):
    await target.execute(
        f"CREATE TEMP TABLE report_stage ON COMMIT DROP AS SELECT {COLUMNS}, created_at FROM {table} WITH NO DATA"
    )
    ids = sorted(receipts)
    for offset in range(0, len(ids), 300):
        selected = ids[offset : offset + 300]
        rows = await source.fetch(
            f"SELECT {COLUMNS}, created_at FROM {LOCAL} WHERE week_start_date=$1 AND ward_id=ANY($2::bigint[])",
            week,
            selected,
        )
        if len(rows) != len(selected):
            raise CopyError(
                "Local DB is missing generated reports; check the worker storage DSN."
            )
        for row in rows:
            data = json.loads(row["report_data"])
            info = data["basic_info"]
            if (
                digest(data) != receipts[row["ward_id"]]
                or row["week_end_date"] != week + timedelta(days=6)
                or row["weekly_score"] != info["risk_score"]
                or row["weekly_status"] != info["status"]
            ):
                raise CopyError(
                    "Local report differs from the verified generation result."
                )
        await target.executemany(
            "INSERT INTO pg_temp.report_stage VALUES ($1,$2,$3,$4,$5,$6::jsonb,$7)",
            rows,
        )
        log(f"Verified and staged {offset + len(rows)}/{len(ids)} local v6 reports.")


async def copy_week(source, target, week, receipts, schema):
    # DevSettings validates schema as a single identifier before opening the tunnel.
    table = f'"{schema}".resources_ward_weekly_report'
    wards = f'"{schema}".resources_ward'
    async with (
        source.transaction(readonly=True, isolation="repeatable_read"),
        target.transaction(),
    ):
        await stage_reports(source, target, week, receipts, table)
        log("Acquiring the live-dev report table lock.")
        await target.execute(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE")
        eligible = f"FROM pg_temp.report_stage s JOIN {wards} w ON w.id=s.ward_id"
        count = await target.fetchval(f"SELECT count(*) {eligible}")
        if not count:
            raise CopyError("No generated wards exist on live-dev.")

        def values(alias):
            return "(" + ",".join(f"{alias}.{col}" for col in VALUES) + ")"

        log(
            f"Applying {count} eligible reports on live-dev ({len(receipts) - count} missing wards)."
        )
        changed = await target.execute(f"""
            INSERT INTO {table} AS t ({COLUMNS}, created_at, updated_at)
            SELECT s.ward_id,s.week_start_date,s.week_end_date,s.weekly_score,s.weekly_status,
                   s.report_data,s.created_at,now() {eligible}
            ON CONFLICT (ward_id,week_start_date) DO UPDATE SET
               week_end_date=excluded.week_end_date, weekly_score=excluded.weekly_score,
               weekly_status=excluded.weekly_status, report_data=excluded.report_data, updated_at=now()
            WHERE {values("t")} IS DISTINCT FROM {values("excluded")}
        """)
        log("Verifying live-dev rows before commit.")
        matched = await target.fetchval(f"""
            SELECT count(*) {eligible} JOIN {table} t ON t.ward_id=s.ward_id
            AND t.week_start_date=s.week_start_date AND {values("t")} IS NOT DISTINCT FROM {values("s")}
        """)
        if matched != count:
            raise CopyError("Live-dev verification failed; rolling back.")
    log(f"Live-dev commit complete. Verified {matched} reports.")
    return {
        "verified_on_dev": matched,
        "inserted_or_updated": int(changed.split()[-1]),
        "unchanged": count - int(changed.split()[-1]),
        "missing_dev_wards": len(receipts) - count,
    }


async def migrate(week, receipts, settings, local_dsn):
    async with (
        progress(f"Migrating {len(receipts)} reports to live-dev"),
        AsyncExitStack() as stack,
    ):
        log("Connecting to local report storage.")
        source = await asyncpg.connect(local_dsn, timeout=15, command_timeout=120)
        stack.push_async_callback(source.close)
        log("Opening live-dev SSH tunnel.")
        port = await stack.enter_async_context(dev_tunnel(settings))
        log("Connecting to live-dev PostgreSQL.")
        target = await asyncpg.connect(
            host="127.0.0.1",
            port=port,
            database=settings.db_name,
            user=settings.db_user,
            password=settings.db_password,
            ssl=settings.db_ssl,
            timeout=15,
            command_timeout=600,
            server_settings={"lock_timeout": "15s"},
        )
        stack.push_async_callback(target.close)
        identity = (
            "SELECT current_database(), inet_server_addr()::text, inet_server_port()"
        )
        if await source.fetchrow(identity) == await target.fetchrow(identity):
            raise CopyError(
                "Local and live-dev connections resolve to the same database."
            )
        return await copy_week(source, target, week, receipts, settings.db_schema)


def main():
    latest = previous_completed_week_start(datetime.now(UTC))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--week-start",
        type=date.fromisoformat,
        default=latest,
        help="completed reporting Monday (KST)",
    )
    parser.add_argument(
        "--run-key",
        type=validate_regeneration_key,
        default="sleep-v6-live-dev",
        help="same week and key resumes the job",
    )
    parser.add_argument(
        "--sudo-docker", action="store_true", help="use sudo for dev Docker access only"
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="submit generation, save local reports, then commit verified live-dev upserts",
    )
    args = parser.parse_args()
    if args.week_start.weekday() or args.week_start > latest:
        parser.error("choose the Monday of a completed week")
    print(
        f"{args.week_start} through {args.week_start + timedelta(days=6)} (Asia/Seoul), all eligible wards; "
        f"local archive → live-dev; run key {args.run_key}",
        flush=True,
    )
    if not args.apply:
        print("Plan only. Pass --apply to generate and migrate.")
        return
    load_dotenv(ROOT / ".env", override=False)
    dev = DevSettings.from_env(target="dev")
    storage = WeeklyReportStorageSettings.from_env()
    log("Starting generation in the dev weekly-report-worker.")
    receipts = generate_local(args.week_start, args.run_key, args.sudo_docker)
    print(
        json.dumps(asyncio.run(migrate(args.week_start, receipts, dev, storage.dsn))),
        flush=True,
    )


if __name__ == "__main__":
    try:
        main()
    except (CopyError, MigrationError) as exc:
        sys.exit(str(exc))
    except Exception as exc:  # noqa: BLE001 - database diagnostics may include report data
        sys.exit(
            f"Stopped ({type(exc).__name__}, SQLSTATE {getattr(exc, 'sqlstate', None)}). Retry the same week and run key to resume."
        )
