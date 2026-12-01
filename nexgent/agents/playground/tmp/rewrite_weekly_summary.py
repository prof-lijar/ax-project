"""Repair generic summaries for three wards from saved report data only.

Run with the workspace .venv Python. Preview is the default; --write commits.
Production opens a private SSH forward using the existing LIVE_PROD_* settings.
No full-report regeneration, migration, notifications, or timestamp updates.
"""

import argparse
import asyncio
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager, nullcontext
from datetime import date
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from ax_contracts import WeeklyReportTemplateData
from ax_integrations import get_default_chat_model

from workflows.weekly_report.agents.reporter.narrative import generate_narrative
from workflows.weekly_report.agents.reporter.policy import validate_summary_text
from workflows.weekly_report.domain.models import (
    FactPackage,
    WeeklySummaryData,
    WeeklySummarySection,
)

WARD_IDS = (20350, 22886, 23939)
GENERIC = "지난 한 주 생활 정보는 아래 항목에서 확인하실 수 있어요."
INCORRECT_OPENING = "지난 한 주 권성님은 "
TABLES = {
    "local": "archive.resources_ward_weekly_report",
    "prod": "ansimk.resources_ward_weekly_report",
}
SELECT = """
SELECT to_jsonb(r) AS snapshot FROM {table} AS r
WHERE ward_id = ANY($1::bigint[])
  AND report_data->>'weekly_summary' = $2
  AND ($3::date[] IS NULL OR week_start_date = ANY($3::date[]))
ORDER BY ward_id, week_start_date
"""
SELECT_NAME_FIX = """
SELECT to_jsonb(r) AS snapshot FROM {table} AS r
WHERE ward_id = 22886
  AND report_data->'basic_info'->>'subscriber_name' = '권성님'
  AND starts_with(report_data->>'weekly_summary', $1)
  AND week_start_date = ANY($2::date[])
ORDER BY week_start_date
"""
UPDATE = """
UPDATE {table} AS r
SET report_data = jsonb_set(report_data, '{{weekly_summary}}', to_jsonb($3::text), false)
WHERE ward_id = $1 AND week_start_date = $2
  AND to_jsonb(r) = $4::jsonb
  AND report_data->>'weekly_summary' = $5
RETURNING to_jsonb(r) AS snapshot
"""


def decode(value):
    return json.loads(value) if isinstance(value, str) else value


def saved_activity_section(signal, description):
    """Use saved status and wording; never reclassify numeric measurements."""
    status = signal.status
    if status in {"자료 없음", "판정 불가"}:
        summary = "비교 자료 없음"
    elif status == "GOOD":
        summary = "평소 수준"
    else:
        if "줄" in description:
            direction = "감소"
        elif "늘" in description:
            direction = "증가"
        else:
            raise ValueError("Unsupported saved activity wording")
        summary = f"{'조금' if status == 'CAUTION' else '많이'} {direction}"
    return WeeklySummarySection(
        status=status,
        description=description,
        summary=summary,
    )


def facts_from_saved_report(data):
    report = WeeklyReportTemplateData.model_validate(data)
    activity = report.living_activity
    descriptions = activity.descriptions
    if len(descriptions) == 1:
        if any(
            s.status != "자료 없음"
            for s in (
                activity.activity_detection,
                activity.remote_control_usage,
            )
        ):
            raise ValueError("Ambiguous saved activity descriptions")
        descriptions = descriptions * 2

    def section(value):
        return WeeklySummarySection(
            status=value.status,
            description=value.description,
            summary=value.tag,
        )

    weekly = WeeklySummaryData(
        subscriber=report.basic_info.subscriber_name,
        overall=WeeklySummarySection(
            status=report.basic_info.status,
            description=report.basic_info.status_description,
        ),
        living_activity=saved_activity_section(
            activity.activity_detection,
            descriptions[0],
        ),
        living_pattern=saved_activity_section(
            activity.remote_control_usage,
            descriptions[1],
        ),
        indoor_environment=section(report.indoor_environment),
        device_status=section(report.device_status),
        risk_management=WeeklySummarySection(
            status=report.risk_management.status,
            description=report.risk_management.description,
        ),
        guardian_actions=[item.title for item in report.guardian_actions.items],
    )
    days = report.device_status.metrics.current_covered_days
    return FactPackage(
        coverage="complete" if days == 7 else "absent" if days == 0 else "incomplete",
        facts=[
            weekly.living_activity.description,
            weekly.living_pattern.description,
            weekly.indoor_environment.description,
            weekly.device_status.description,
        ],
        allowed_topics=["활동", "실내 환경", "기기 상태"],
        suggested_actions=weekly.guardian_actions,
        weekly_report_data=weekly,
    )


async def make_plan(connection, table, model, weeks=None, fix_name_honorific=False):
    if fix_name_honorific and not weeks:
        raise ValueError("Name-only correction requires explicit --week-start dates")
    async with connection.transaction(isolation="repeatable_read", readonly=True):
        if fix_name_honorific:
            rows = await connection.fetch(
                SELECT_NAME_FIX.format(table=table), INCORRECT_OPENING, weeks
            )
        else:
            rows = await connection.fetch(
                SELECT.format(table=table), list(WARD_IDS), GENERIC, weeks
            )
    plans = []
    seen = set()
    for row in rows:
        snapshot = decode(row["snapshot"])
        ward, week = snapshot["ward_id"], snapshot["week_start_date"]
        data = snapshot["report_data"]
        old_summary = data["weekly_summary"]
        eligible = (
            (
                ward == 22886
                and data["basic_info"]["subscriber_name"] == "권성님"
                and old_summary.startswith(INCORRECT_OPENING)
            )
            if fix_name_honorific
            else old_summary == GENERIC
        )
        if ward not in WARD_IDS or not eligible or (ward, week) in seen:
            raise ValueError("Unexpected or duplicate selected report")
        seen.add((ward, week))
        if data["basic_info"]["period"]["start_date"] != week:
            raise ValueError("Saved report period does not match row")
        if weeks is not None and date.fromisoformat(week) not in weeks:
            raise ValueError("Selected report is outside the requested weeks")
        facts = facts_from_saved_report(data)
        fallback_reason = None
        if fix_name_honorific:
            summary = re.sub(r"(?<!\w)권성님(?!님)", "권성님님", old_summary)
            mode = "name_honorific_fix"
        else:
            print(f"Generating summary: ward={ward}, week={week}", flush=True)
            narrative, mode, metadata = await asyncio.wait_for(
                generate_narrative(model, facts),
                timeout=90,
            )
            summary = " ".join(
                filter(None, (narrative.headline, narrative.analysis_text))
            )
            fallback_reason = metadata.fallback_reason
        # Never replace one generic failure with another; abort before any writes.
        if summary == GENERIC:
            raise ValueError(f"No meaningful summary for ward {ward}, week {week}")
        validate_summary_text(summary, facts)
        plans.append((snapshot, summary))
        print(
            json.dumps(
                {
                    "ward_id": ward,
                    "week_start_date": week,
                    "before": old_summary,
                    "after": summary,
                    "generation_mode": mode,
                    "fallback_reason": fallback_reason,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
    return plans


async def apply_plan(connection, table, plans):
    # Short write transaction: generation has already finished. Any stale row or
    # unexpected trigger-side change rolls back the entire selected repair.
    async with connection.transaction():
        for before, summary in plans:
            rows = await connection.fetch(
                UPDATE.format(table=table),
                before["ward_id"],
                date.fromisoformat(before["week_start_date"]),
                summary,
                json.dumps(before, ensure_ascii=False),
                before["report_data"]["weekly_summary"],
            )
            expected = copy.deepcopy(before)
            expected["report_data"]["weekly_summary"] = summary
            if len(rows) != 1 or decode(rows[0]["snapshot"]) != expected:
                raise ValueError(
                    "Report changed concurrently or update changed other fields"
                )


def required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"Missing {name} in agents/.env")
    return value


async def connect(target, write):
    settings = {
        "statement_timeout": "30000",
        "lock_timeout": "5000",
        "default_transaction_read_only": "off" if write else "on",
    }
    if target == "local":
        dsn = os.environ.get("WEEKLY_REPORT_STORAGE_DATABASE_DSN") or required(
            "ANSIMK_DATABASE_DSN"
        )
        return await asyncpg.connect(dsn, timeout=15, server_settings=settings)
    return await asyncpg.connect(
        host="127.0.0.1",
        port=int(os.environ.get("LIVE_PROD_TUNNEL_PORT", "15432")),
        database=os.environ.get("LIVE_PROD_DB_NAME", "ansimk"),
        user=required("LIVE_PROD_DB_USER"),
        password=required("LIVE_PROD_DB_PASSWORD"),
        ssl=os.environ.get("LIVE_PROD_DB_SSL", "require"),
        timeout=15,
        server_settings=settings,
    )


@contextmanager
def production_tunnel():
    """Own only this invocation's SSH tunnel; keep passwords out of argv/logs."""
    for command in ("ssh", "sshpass"):
        if shutil.which(command) is None:
            raise ValueError(f"{command} is required to open the production tunnel")
    host = required("LIVE_PROD_SSH_HOST")
    user = os.environ.get("LIVE_PROD_SSH_ID", "root")
    remote_host = required("LIVE_PROD_DB_HOST")
    for value in (host, user, remote_host):
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", value):
            raise ValueError("Invalid production SSH host/user configuration")
    local_port = int(os.environ.get("LIVE_PROD_TUNNEL_PORT", "15432"))
    remote_port = int(os.environ.get("LIVE_PROD_DB_PORT", "5432"))
    if not all(1 <= port <= 65535 for port in (local_port, remote_port)):
        raise ValueError("Invalid production tunnel port")
    password = required("LIVE_PROD_SSH_PASSWORD")
    destination = f"{user}@{host}"
    with tempfile.TemporaryDirectory(prefix="weekly-summary-ssh-") as directory:
        control = str(Path(directory) / "control")
        read_fd, write_fd = os.pipe()
        try:
            with os.fdopen(write_fd, "w") as stream:
                stream.write(password + "\n")
            print(
                f"Opening production SSH tunnel on 127.0.0.1:{local_port}...",
                flush=True,
            )
            subprocess.run(
                [
                    "sshpass",
                    "-d",
                    str(read_fd),
                    "ssh",
                    "-F",
                    "/dev/null",
                    "-M",
                    "-S",
                    control,
                    "-fNT",
                    "-o",
                    "StrictHostKeyChecking=yes",
                    "-o",
                    "PreferredAuthentications=password,keyboard-interactive",
                    "-o",
                    "NumberOfPasswordPrompts=1",
                    "-o",
                    "ExitOnForwardFailure=yes",
                    "-o",
                    "ConnectTimeout=15",
                    "-o",
                    "ServerAliveInterval=30",
                    "-o",
                    "ServerAliveCountMax=3",
                    "-L",
                    f"127.0.0.1:{local_port}:{remote_host}:{remote_port}",
                    destination,
                ],
                pass_fds=(read_fd,),
                check=True,
                timeout=30,
                capture_output=True,
            )
            os.close(read_fd)
            read_fd = None
            yield
        finally:
            if read_fd is not None:
                os.close(read_fd)
            # A unique control socket ensures that existing tunnels are never closed.
            try:
                subprocess.run(
                    [
                        "ssh",
                        "-F",
                        "/dev/null",
                        "-S",
                        control,
                        "-O",
                        "exit",
                        destination,
                    ],
                    timeout=10,
                    capture_output=True,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass


async def run(args):
    load_dotenv(ROOT / ".env", override=False)
    tunnel = (
        production_tunnel()
        if args.target == "prod" and not args.existing_tunnel
        else nullcontext()
    )
    with tunnel:
        await repair_target(args)


async def repair_target(args):
    connection = await connect(args.target, args.write)
    model = None
    try:
        if not args.fix_name_honorific:
            model = get_default_chat_model()
        plans = await make_plan(
            connection,
            TABLES[args.target],
            model,
            args.week_start,
            args.fix_name_honorific,
        )
        if args.write:
            await apply_plan(connection, TABLES[args.target], plans)
        print(
            json.dumps(
                {
                    "mode": "committed" if args.write else "preview",
                    "target": args.target,
                    "reports": len(plans),
                }
            )
        )
    finally:
        if model is not None:
            await model.aclose()
        await connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=TABLES, required=True)
    parser.add_argument(
        "--write", action="store_true", help="Commit summary-only repairs"
    )
    parser.add_argument(
        "--fix-name-honorific",
        action="store_true",
        help="Only fix 권성님 → 권성님님 in already-repaired summaries; requires explicit weeks",
    )
    parser.add_argument(
        "--existing-tunnel",
        action="store_true",
        help="Use an operator-owned production SSH tunnel instead of opening one",
    )
    parser.add_argument(
        "--week-start",
        type=date.fromisoformat,
        action="append",
        help="YYYY-MM-DD filter; repeat for several weeks. Required for name-only correction.",
    )
    args = parser.parse_args()
    if args.fix_name_honorific and not args.week_start:
        parser.error("--fix-name-honorific requires at least one --week-start")
    try:
        asyncio.run(run(args))
    except (KeyboardInterrupt, Exception) as exc:  # noqa: BLE001 - redact provider errors
        # Database/model error messages can contain credentials or report contents.
        print(
            f"Repair stopped ({type(exc).__name__}); no automatic retry.",
            file=sys.stderr,
        )
        if isinstance(exc, (subprocess.CalledProcessError, subprocess.TimeoutExpired)):
            print(
                "SSH tunnel setup failed; check SSH credentials, the trusted host key, and tunnel port availability.",
                file=sys.stderr,
            )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
