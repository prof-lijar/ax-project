"""Run inside the dev worker. Stdout is a receipt; progress goes to stderr."""

import hashlib
import json
import os
import sys
import time
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from ax_contracts import WeeklyReportBulkManifest, WeeklyReportTemplateData
from ax_persistence import LocalBulkArtifactStore

from apps.weekly_report_scheduler.pipeline import wait_for_storage
from apps.weekly_report_scheduler.submit import SchedulerSettings, submit_scheduled_job
from workflows.weekly_report.agents.reporter.prompt import PROMPT_VERSION
from workflows.weekly_report.bulk.report_store import WeeklyReportStorageSettings


class GenerationError(RuntimeError):
    """Safe operator message."""


def digest(data):
    canonical = json.dumps(
        data, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def collect_export(job, artifacts, week, expected_key):
    export = job.get("export") or {}
    if not export.get("uri"):
        raise GenerationError("export unavailable; start a new run key")
    path = artifacts.local_path(export["uri"])
    if artifacts.describe(path).sha256 != export["checksum"]:
        raise GenerationError("export checksum mismatch")
    receipts = {}
    with ZipFile(path) as archive:
        manifest = WeeklyReportBulkManifest.model_validate_json(
            archive.read("manifest.json")
        )
        if (
            str(manifest.job_id) != job["job_id"]
            or manifest.request.week_start != week
            or manifest.request.idempotency_key != expected_key
            or not manifest.request.persist_reports
            or manifest.status != "completed"
            or manifest.failures
        ):
            raise GenerationError("export does not match the persistent generation job")
        for name in archive.namelist():
            if not name.startswith("json/"):
                continue
            ward = int(Path(name).stem)
            data = json.loads(archive.read(name))
            report = WeeklyReportTemplateData.model_validate(data)
            if (
                ward in receipts
                or report.template_version != "weekly-report-v6"
                or not report.sleep_pattern
                or report.basic_info.period.start_date != week
            ):
                raise GenerationError(
                    "duplicate ward, wrong week, or missing v6 sleep report"
                )
            receipts[ward] = digest(data)
        if (
            len(receipts) != manifest.report_count
            or len(receipts) != job["completed_count"]
        ):
            raise GenerationError("incomplete export")
    return receipts


def generate(week, key):
    from apps.weekly_report_scheduler.submit import build_job_payload

    if (
        WeeklyReportStorageSettings.from_env().enqueue_sync
        or os.getenv("WEEKLY_REPORT_DEPLOYMENT") == "production"
    ):
        raise GenerationError(
            "expected local dev storage with production delivery disabled"
        )
    if PROMPT_VERSION != "weekly-korean-free-summary-v29":
        raise GenerationError(
            "rebuild the dev weekly-report-worker with the sleep update"
        )
    settings = SchedulerSettings()
    source_url = os.environ["WEEKLY_REPORT_SOURCE_URL"].rstrip("/")
    with urlopen(source_url + "/openapi.json", timeout=15) as response:
        snapshot = json.load(response)["components"]["schemas"][
            "WardWeeklyMetricSnapshot"
        ]
    if "sleep" not in snapshot["properties"]:
        raise GenerationError("rebuild the dev weekly-report-api with the sleep update")
    artifacts = LocalBulkArtifactStore(Path(os.environ["WEEKLY_REPORT_ARTIFACT_ROOT"]))
    now = datetime.combine(
        week + timedelta(days=7), datetime.min.time(), ZoneInfo("Asia/Seoul")
    )
    deadline = time.monotonic() + 86400
    cursor = None
    seen = set()
    receipts = {}
    while True:
        options = {"now": now, "cursor": cursor, "regeneration_key": key}
        expected = build_job_payload(max_reports=settings.max_reports, **options)
        print(f"Submitting persistent batch for {week}.", file=sys.stderr, flush=True)
        job = submit_scheduled_job(settings, **options)
        print(f"Job {job['job_id']}: {job['status']}", file=sys.stderr, flush=True)
        job = wait_for_storage(
            settings, job, wait_seconds=max(0, deadline - time.monotonic())
        )
        print(
            f"Job {job['job_id']}: verifying export of {job['completed_count']} saved reports.",
            file=sys.stderr,
            flush=True,
        )
        batch = collect_export(job, artifacts, week, expected["idempotency_key"])
        if receipts.keys() & batch.keys():
            raise GenerationError("repeated wards in continuation")
        receipts.update(batch)
        cursor = job["next_cursor"]
        if cursor is None:
            break
        if cursor in seen:
            raise GenerationError("repeated continuation cursor")
        seen.add(cursor)
    if not receipts:
        raise GenerationError("no reports generated")
    return receipts


if __name__ == "__main__":
    try:
        with redirect_stdout(sys.stderr):
            result = generate(date.fromisoformat(sys.argv[1]), sys.argv[2])
        print(json.dumps(result))
    except GenerationError as exc:
        sys.exit(str(exc))
    except Exception as exc:  # noqa: BLE001 - validation errors can contain private reports
        sys.exit(
            f"Generation or export verification failed ({type(exc).__name__}). Check the dev job status."
        )
