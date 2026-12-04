"""Refresh sleep, summary, and guardian actions on saved weekly reports."""

import argparse
import asyncio
import json
import os
import re
import sys
from collections import Counter, defaultdict
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from datetime import date, datetime, timedelta
from importlib import import_module
from pathlib import Path

import asyncpg
from dotenv import load_dotenv
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from ax_contracts import WeeklyReportTemplateData

from workflows.daily_risk_counts.live_copy import (
    DevSettings,
    MigrationError,
    dev_tunnel,
)
from workflows.weekly_report.agents.reporter.fallback import build_fallback
from workflows.weekly_report.domain.guardian_guidance_policy import (
    select_guardian_guides,
)
from workflows.weekly_report.domain.models import WeeklySummarySection
from workflows.weekly_report.domain.rendering import (
    render_guardian_actions,
    render_sleep_section,
)
from workflows.weekly_report.domain.sleep_policy import assess_sleep
from workflows.weekly_report.source.queries import SLEEP_NIGHTS_SQL
from workflows.weekly_report.source.sleep import aggregate_sleep_week

BATCH = 100
HEARTBEAT_SECONDS = 15
LOG_EVERY_BATCHES = 5
MISSING = "COALESCE(report_data->'sleep_pattern', 'null'::jsonb) = 'null'::jsonb"
# Zero awakenings is a measured value, not an empty placeholder.
HAS_CURRENT_SLEEP = """(
    jsonb_typeof(report_data #> '{sleep_pattern,average_sleep_duration,metrics,current_week}')
        IS NOT DISTINCT FROM 'number'
    OR jsonb_typeof(report_data #> '{sleep_pattern,average_night_awakenings,metrics,current_week}')
        IS NOT DISTINCT FROM 'number'
)"""
LOCAL = '"archive"."resources_ward_weekly_report"'
KEYS = ("sleep_pattern", "weekly_summary", "guardian_actions")
assess_saved = import_module(
    "playground.migrate-guardian-template-ids.migrate"
).assessed_conditions
saved_facts = import_module(
    "playground.tmp.rewrite_weekly_summary"
).facts_from_saved_report
IDENTITY = "SELECT current_database(), inet_server_addr(), inet_server_port()"


def log(message):
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    print(f"[{timestamp}] {message}", file=sys.stderr, flush=True)


@asynccontextmanager
async def heartbeat(label):
    async def pulse():
        started = asyncio.get_running_loop().time()
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            elapsed = int(asyncio.get_running_loop().time() - started)
            log(f"{label} still running ({elapsed}s elapsed).")

    task = asyncio.create_task(pulse())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def compute_sections(source, wards, week):
    rows = await source.fetch(
        SLEEP_NIGHTS_SQL, wards, week - timedelta(days=7), week + timedelta(days=7)
    )
    nights = defaultdict(list)
    for row in rows:
        nights[row["ward_id"], row["night_date"] >= week].append(dict(row))
    result = {}
    for ward in wards:
        current = aggregate_sleep_week(nights[ward, True])
        previous = aggregate_sleep_week(nights[ward, False])
        result[ward] = (
            render_sleep_section(current, previous),
            assess_sleep(current, previous),
        )
    return result


def refresh_report(data, sleep, finding):
    """Rewrite the report's narrative from verified saved facts and nightly sleep."""
    sleep_data = sleep.model_dump(mode="json")
    guides = select_guardian_guides(
        **assess_saved(data), sleep_status=finding.status if finding else None
    )
    actions = render_guardian_actions(guides).model_dump(mode="json")
    facts = saved_facts(
        data | {"sleep_pattern": sleep_data, "guardian_actions": actions}
    )
    if finding:
        sleep_fact = WeeklySummarySection(
            status=finding.status,
            summary=finding.tag,
            description=finding.description.replace("크게 달라진", "달라진"),
        )
        weekly = facts.weekly_report_data.model_copy(
            update={"sleep_pattern": sleep_fact}
        )
        facts = facts.model_copy(update={"weekly_report_data": weekly})
    narrative = build_fallback(facts)
    summary = " ".join(
        part for part in (narrative.headline, narrative.analysis_text) if part
    )
    patch = dict(zip(KEYS, (sleep_data, summary, actions), strict=True))
    WeeklyReportTemplateData.model_validate(data | patch)
    return patch


async def migrate_week(
    target, source, *, schema, week, write=False, missing_only=False
):
    """Copy saved reports into missing live rows, and patch existing rows."""
    table = report_table(schema)
    roster = f'"{schema}"."resources_ward"'
    counts = Counter(
        total=0,
        ready=0,
        to_insert=0,
        to_update=0,
        inserted=0,
        updated=0,
        already_matched=0,
        skipped_missing_ward=0,
        missing_local_section=0,
        invalid_report=0,
        skipped_has_readings=0,
    )
    last = batches = 0
    async with target.transaction(isolation="repeatable_read", readonly=not write):
        while True:
            batch = await source.fetch(
                f"""SELECT ward_id, week_start_date, week_end_date, weekly_score,
                           weekly_status, report_data::text AS data, created_at
                    FROM {LOCAL} WHERE week_start_date=$1 AND ward_id>$2
                    ORDER BY ward_id LIMIT $3""",
                week,
                last,
                BATCH,
            )
            if not batch:
                break
            batches += 1
            last = batch[-1]["ward_id"]
            counts["total"] += len(batch)
            destinations = {
                row["id"]: row
                for row in await target.fetch(
                    f"""SELECT w.id, r.ward_id AS existing_id, r.report_data::text AS data,
                             {HAS_CURRENT_SLEEP.replace("report_data", "r.report_data")} AS has_readings
                        FROM {roster} w LEFT JOIN {table} r
                            ON r.ward_id=w.id AND r.week_start_date=$1
                        WHERE w.id=ANY($2::bigint[])""",
                    week,
                    [row["ward_id"] for row in batch],
                )
            }
            inserts, updates = [], []
            for row in batch:
                ward = row["ward_id"]
                dest = destinations.get(ward)
                if dest is None:
                    counts["skipped_missing_ward"] += 1
                    continue
                existing = dest["existing_id"] is not None
                if existing and missing_only and dest["has_readings"]:
                    counts["skipped_has_readings"] += 1
                    continue
                data = json.loads(row["data"]) if row["data"] is not None else None
                if not isinstance(data, dict):
                    counts["invalid_report"] += 1
                    continue
                try:
                    WeeklyReportTemplateData.model_validate(data)
                except ValidationError:
                    counts["invalid_report"] += 1
                    continue
                if not existing:
                    payload = dict(row)
                    payload.pop("data")
                    payload["report_data"] = data
                    inserts.append(payload)
                    continue
                if not data.get("sleep_pattern"):
                    counts["missing_local_section"] += 1
                    continue
                current = json.loads(dest["data"]) if dest["data"] is not None else None
                if not isinstance(current, dict):
                    counts["invalid_report"] += 1
                    continue
                delta = {key: data[key] for key in KEYS}
                if all(current.get(key) == value for key, value in delta.items()):
                    counts["already_matched"] += 1
                updates.append({"ward_id": ward, "report_data": current | delta})
            counts["to_insert"] += len(inserts)
            counts["to_update"] += len(updates)
            counts["ready"] += len(inserts) + len(updates)
            if write and inserts:
                inserted = await target.fetch(
                    f"""WITH staged AS (
                        SELECT * FROM jsonb_populate_recordset(NULL::{table}, $1::jsonb)
                    ), written AS (
                        INSERT INTO {table} (
                            ward_id, week_start_date, week_end_date, weekly_score,
                            weekly_status, report_data, created_at, updated_at
                        )
                        SELECT ward_id, week_start_date, week_end_date, weekly_score,
                               weekly_status, report_data, COALESCE(created_at, now()), now()
                        FROM staged
                        RETURNING ward_id, week_end_date, weekly_score, weekly_status, report_data
                    )
                    SELECT w.report_data = s.report_data
                        AND ROW(w.week_end_date, w.weekly_score, w.weekly_status)
                            IS NOT DISTINCT FROM ROW(s.week_end_date, s.weekly_score, s.weekly_status) AS ok
                    FROM written w JOIN staged s USING (ward_id)""",
                    json.dumps(inserts, ensure_ascii=False, default=str),
                )
                if len(inserted) != len(inserts) or not all(
                    row["ok"] for row in inserted
                ):
                    raise ValueError("Inserted report verification failed")
                counts["inserted"] += len(inserted)
            if write and updates:
                updated = await target.fetch(
                    f"""UPDATE {table} AS r
                        SET report_data=s.report_data, updated_at=now()
                        FROM jsonb_populate_recordset(NULL::{table}, $2::jsonb) AS s
                        WHERE r.week_start_date=$1 AND r.ward_id=s.ward_id
                        RETURNING r.report_data=s.report_data AS ok""",
                    week,
                    json.dumps(updates, ensure_ascii=False),
                )
                if len(updated) != len(updates) or not all(
                    row["ok"] for row in updated
                ):
                    raise ValueError("Updated report verification failed")
                counts["updated"] += len(updated)
            if batches == 1 or batches % LOG_EVERY_BATCHES == 0:
                log(
                    f"{week} checked {counts['total']} local reports, "
                    f"{counts['to_insert']} to insert, {counts['to_update']} to update."
                )
        if write:
            log(
                f"{week} committing {counts['inserted']} inserts and {counts['updated']} updates."
            )
    return dict(counts)


async def patch_week(
    target, source, *, schema, week, mode, write=False, missing_only=False
):
    table = report_table(schema)
    eligible = f"NOT {HAS_CURRENT_SLEEP}" if missing_only else "TRUE"
    counts = Counter(
        total=0,
        already_present=0,
        invalid_report=0,
        missing_sleep=0,
        placeholder_sleep=0,
        has_sleep_readings=0,
        missing_local_section=0,
        ready=0,
        already_matched=0,
        unsupported_report=0,
        updated=0,
    )
    async with target.transaction(isolation="repeatable_read", readonly=not write):
        counts.update(
            dict(
                await target.fetchrow(
                    f"""SELECT count(*) AS total,
                count(*) FILTER (WHERE jsonb_typeof(report_data) IS DISTINCT FROM 'object')
                    AS invalid_report,
                count(*) FILTER (WHERE jsonb_typeof(report_data) = 'object' AND NOT ({MISSING}))
                    AS already_present,
                count(*) FILTER (WHERE jsonb_typeof(report_data) = 'object' AND ({MISSING}))
                    AS missing_sleep,
                count(*) FILTER (
                    WHERE jsonb_typeof(report_data) = 'object'
                      AND NOT ({MISSING}) AND NOT {HAS_CURRENT_SLEEP}
                ) AS placeholder_sleep,
                count(*) FILTER (
                    WHERE jsonb_typeof(report_data) = 'object' AND {HAS_CURRENT_SLEEP}
                ) AS has_sleep_readings
            FROM {table} WHERE week_start_date=$1""",
                    week,
                )
            )
        )
        if mode == "status":
            return dict(counts)
        last = processed = batches = 0
        log(
            f"{week} found {counts['total']} saved reports "
            f"({counts['missing_sleep']} missing sleep, {counts['placeholder_sleep']} placeholders)."
        )
        while True:
            batch = await target.fetch(
                f"""SELECT ward_id, report_data::text AS data FROM {table}
                WHERE week_start_date=$1 AND ward_id>$2
                AND jsonb_typeof(report_data)='object' AND ({eligible})
                ORDER BY ward_id LIMIT $3""",
                week,
                last,
                BATCH,
            )
            if not batch:
                break
            batches += 1
            if batches == 1:
                log(f"{week} processing first batch ({len(batch)} reports).")
            wards = [row["ward_id"] for row in batch]
            last = wards[-1]
            computed = await compute_sections(source, wards, week)
            patches = {}
            for row in batch:
                ward = row["ward_id"]
                try:
                    patches[ward] = refresh_report(
                        json.loads(row["data"]), *computed[ward]
                    )
                except (ValueError, KeyError, TypeError):
                    counts["unsupported_report"] += 1
            sections = {}
            for row in batch:
                ward = row["ward_id"]
                if ward not in patches:
                    continue
                data = json.loads(row["data"])
                patch = patches[ward]
                if all(data.get(key) == patch[key] for key in KEYS):
                    counts["already_matched"] += 1
                sections[ward] = json.dumps(patch, ensure_ascii=False)
            counts["ready"] += len(sections)
            if write and sections:
                # Compare the entire expected JSON to verify all three fields and their complement.
                rows = await target.fetch(
                    f"""WITH patch AS (
                        SELECT t.ward_id, t.report_data AS old_data, p.payload::jsonb AS delta
                        FROM {table} t
                        JOIN unnest($2::bigint[], $3::text[]) p(ward_id, payload)
                          ON p.ward_id=t.ward_id
                        WHERE t.week_start_date=$1
                    )
                    UPDATE {table} t SET report_data=t.report_data || p.delta, updated_at=now()
                    FROM patch p WHERE t.ward_id=p.ward_id AND t.week_start_date=$1
                      AND jsonb_typeof(t.report_data)='object' AND ({eligible.replace("report_data", "t.report_data")})
                      AND t.report_data=p.old_data
                    RETURNING t.report_data = (p.old_data || p.delta) AS ok""",
                    week,
                    list(sections),
                    list(sections.values()),
                )
                if len(rows) != len(sections) or not all(row["ok"] for row in rows):
                    raise ValueError("Report readback verification failed")
                counts["updated"] += len(rows)
            processed += len(batch)
            if batches == 1 or batches % LOG_EVERY_BATCHES == 0:
                message = f"{week} checked {processed}/{counts['total']} reports, {counts['ready']} ready"
                if write:
                    message += f", {counts['updated']} staged"
                log(message + ".")
        if write:
            log(f"{week} committing {counts['updated']} updates.")
    return dict(counts)


def report_table(schema):
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", schema):
        raise ValueError("Invalid report schema")
    return f'"{schema}"."resources_ward_weekly_report"'


async def run_weeks(target, source, schema, args):
    if args.week_start is not None:
        weeks = [args.week_start]
    else:
        from_local = args.mode == "migrate"
        table = LOCAL if from_local else report_table(schema)
        catalog = source if from_local else target
        log(
            f"Finding available weeks on {'the local archive' if from_local else args.target}."
        )
        rows = await catalog.fetch(
            f"""SELECT DISTINCT week_start_date FROM {table}
            WHERE week_start_date IS NOT NULL ORDER BY week_start_date"""
        )
        weeks = [row["week_start_date"] for row in rows]

    totals = Counter()
    mode = "committed" if args.write else args.mode
    log(f"Selected {len(weeks)} week(s) on {args.target}.")
    for index, week in enumerate(weeks, start=1):
        label = f"{week} ({index}/{len(weeks)})"
        log(
            f"{label} starting {args.mode}{' with writes enabled' if args.write else ' (read-only)'}."
        )
        try:
            async with heartbeat(label), AsyncExitStack() as stack:
                if source is not None:
                    await stack.enter_async_context(
                        source.transaction(isolation="repeatable_read", readonly=True)
                    )
                options = {
                    "schema": schema,
                    "week": week,
                    "write": args.write,
                    "missing_only": args.missing_only,
                }
                if args.mode == "migrate":
                    counts = await migrate_week(target, source, **options)
                else:
                    counts = await patch_week(target, source, mode=args.mode, **options)
        except (OSError, TimeoutError, asyncpg.PostgresError, ValueError) as exc:
            print(
                f"Stopped at week {week.isoformat()} ({type(exc).__name__}).",
                file=sys.stderr,
                flush=True,
            )
            raise
        totals.update(counts)
        log(f"{label} {'committed' if args.write else 'finished'}.")
        print(
            json.dumps(
                {
                    "mode": mode,
                    "target": args.target,
                    "week_start": week.isoformat(),
                    **counts,
                }
            ),
            flush=True,
        )

    if args.week_start is None:
        print(
            json.dumps(
                {
                    "mode": mode,
                    "target": args.target,
                    "scope": "all_available_weeks",
                    "weeks_processed": len(weeks),
                    "first_week": weeks[0].isoformat() if weeks else None,
                    "last_week": weeks[-1].isoformat() if weeks else None,
                    **totals,
                }
            ),
            flush=True,
        )


def dsn(*keys):
    for key in keys:
        if value := os.getenv(key, "").strip():
            return value
    raise ValueError(f"Missing database configuration ({', '.join(keys)})")


async def run(args):
    load_dotenv(ROOT / ".env", override=False)
    async with AsyncExitStack() as stack:

        async def connect(*pos, **kw):
            conn = await asyncpg.connect(
                *pos,
                **kw,
                timeout=15,
                command_timeout=120,
                server_settings={"lock_timeout": "10s"},
            )
            stack.push_async_callback(conn.close)
            return conn

        local_keys = ("WEEKLY_REPORT_STORAGE_DATABASE_DSN", "ANSIMK_DATABASE_DSN")
        if args.target == "local":
            log("Connecting to the local report archive.")
            target = await connect(dsn(*local_keys))
            schema = "archive"
        else:
            settings = DevSettings.from_env(target=args.target.removeprefix("live-"))
            log(f"Opening {args.target} SSH tunnel.")
            port = await stack.enter_async_context(dev_tunnel(settings))
            log(f"Connecting to {args.target} report database.")
            target = await connect(
                host="127.0.0.1",
                port=port,
                database=settings.db_name,
                user=settings.db_user,
                password=settings.db_password,
                ssl=settings.db_ssl,
            )
            schema = settings.db_schema
        source = None
        if args.mode != "status":
            log("Connecting to the read-only source.")
            source = await connect(
                dsn(*local_keys if args.mode == "migrate" else ("ANSIMK_DATABASE_DSN",))
            )
            if args.target != "local" and await source.fetchrow(
                IDENTITY
            ) == await target.fetchrow(IDENTITY):
                raise ValueError(
                    "Local source and live target resolve to the same database"
                )
        await run_weeks(target, source, schema, args)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Run from playground/backfill-weekly-sleep:

  Preview all saved weeks on live dev:
    ../../.venv/bin/python run.py migrate --target live-dev

  Copy all saved local weeks to live dev:
    ../../.venv/bin/python run.py migrate --target live-dev --write

  Apply to just one week on live dev:
    ../../.venv/bin/python run.py migrate --target live-dev --week-start 2026-11-23 --write

  For production, use --target live-prod. Omit --write to preview.""",
    )
    parser.add_argument(
        "mode",
        choices=("status", "backfill", "migrate"),
        help="Inspect saved reports, refresh from observations, or copy local reports to live",
    )
    parser.add_argument(
        "--week-start",
        type=date.fromisoformat,
        help="One Monday only; omitted processes all saved weeks oldest first",
    )
    parser.add_argument(
        "--target", choices=("local", "live-dev", "live-prod"), default="local"
    )
    parser.add_argument(
        "--write", action="store_true", help="Commit changes instead of previewing"
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument(
        "--missing-only",
        action="store_true",
        help="Only refresh reports with missing or placeholder sleep sections",
    )
    scope.add_argument("--include-present", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.week_start is not None and args.week_start.weekday() != 0:
        parser.error("--week-start must be a Monday")
    if args.mode == "migrate" and args.target == "local":
        parser.error("migrate requires --target live-dev or live-prod")
    if args.mode == "status" and (
        args.write or args.include_present or args.missing_only
    ):
        parser.error("status does not accept write or selection options")
    try:
        asyncio.run(run(args))
    except (OSError, TimeoutError, asyncpg.PostgresError, ValidationError) as exc:
        parser.exit(
            1,
            f"Backfill failed ({type(exc).__name__}). Check connectivity, grants, and saved data.\n",
        )
    except (MigrationError, ValueError) as exc:
        parser.exit(1, f"Backfill failed: {exc}\n")


if __name__ == "__main__":
    main()
