# Weekly Report Sleep Backfill

Date: 2026-12-04

The backfill refreshes the sleep section, weekly summary, and guardian actions
of saved reports together. It reuses the reporter's sleep and guardian-action
renderers and generates the summary deterministically. Migration inserts
missing ward/week reports for wards in the destination roster and patches
only those three fields on existing reports. Writes require `--write` and
commit one week at a time.

From the Nexgent root, preview the backfill and live development migration:

```bash
agents/.venv/bin/python agents/playground/backfill-weekly-sleep/run.py backfill
agents/.venv/bin/python agents/playground/backfill-weekly-sleep/run.py migrate --target live-dev
```

See the [operator guide](../../agents/playground/backfill-weekly-sleep/README.md)
for configuration, week selection, and write commands.

Six focused tests passed. The PostgreSQL integration test skipped because
`WEEKLY_REPORT_TEST_DATABASE_DSN` was unset. No live database operations were
performed during commit verification. Run the remaining test against a
disposable PostgreSQL database:

```bash
WEEKLY_REPORT_TEST_DATABASE_DSN='<test-postgresql-dsn>' agents/.venv/bin/python -m pytest -q agents/playground/backfill-weekly-sleep/test_backfill.py
```
