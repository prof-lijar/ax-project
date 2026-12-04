# Backfill sleep on saved weekly reports

This refreshes exactly three report fields together:

- `sleep_pattern` from the same nightly observations and two-week comparison
  as new reports.
- `weekly_summary` regenerated from verified saved report facts and the new
  sleep finding, using the reporter's deterministic fallback writer. No LLM
  is called.
- `guardian_actions` reselected with the normal guardian policy. A sleep
  action is added only when the verified sleep finding warrants one. Device
  checks keep their priority and the three-card cap still applies.

Backfill does not regenerate the entire report or trigger delivery. Migration
inserts a full saved local report when its ward/week is missing from live, and
copies only the three fields above when the live report already exists.

## Commands

Run from this folder (`playground/backfill-weekly-sleep`). Replace the
example Monday to run one week. Omit `--week-start` to process all saved weeks
oldest first. Backfill selects weeks from the target, while migration selects
weeks from the local archive.

```bash
# Preview all available local weeks, then apply.
../../.venv/bin/python run.py backfill
../../.venv/bin/python run.py backfill --write
```

### Migrate to live dev

After refreshing the local archive, preview and copy the saved reports to
live dev. A missing live week is included even if it has no existing rows:

```bash
# Preview all saved weeks, oldest first
../../.venv/bin/python run.py migrate --target live-dev

# Apply to all saved weeks
../../.venv/bin/python run.py migrate --target live-dev --write

# Apply to just one week
../../.venv/bin/python run.py migrate --target live-dev --week-start 2026-11-23 --write
```

Remove `--write` for a read-only preview. Use `--target live-prod` for
production. Run `../../.venv/bin/python run.py --help` to see all options.

### Live logs

Progress logs stream live to stderr, including the active week, reports checked,
updates staged, and a heartbeat every 15 seconds while a week is running.
JSON results are printed to stdout after each week, with a final total for
all-weeks runs. To see progress and save both streams to one file:

```bash
set -o pipefail
../../.venv/bin/python run.py backfill --write 2>&1 | tee -a weekly-sleep-backfill.log
```

An all-weeks write commits
one week at a time. If a week fails, later weeks are not processed and earlier
successful commits remain in place.

### One week

```bash
# Count missing sections, placeholders, and sections with readings locally.
../../.venv/bin/python run.py status --week-start 2026-11-16

# Preview and then refresh all three fields locally.
../../.venv/bin/python run.py backfill --week-start 2026-11-16
../../.venv/bin/python run.py backfill --week-start 2026-11-16 --write

# Copy those three fields from the refreshed local rows to live.
../../.venv/bin/python run.py migrate --week-start 2026-11-16 --target live-dev
../../.venv/bin/python run.py migrate --week-start 2026-11-16 --target live-dev --write
../../.venv/bin/python run.py migrate --week-start 2026-11-16 --target live-prod
../../.venv/bin/python run.py migrate --week-start 2026-11-16 --target live-prod --write

# Or compute directly for a live target using that target's saved report facts.
../../.venv/bin/python run.py backfill --week-start 2026-11-16 --target live-dev
../../.venv/bin/python run.py backfill --week-start 2026-11-16 --target live-dev --write
../../.venv/bin/python run.py backfill --week-start 2026-11-16 --target live-prod
../../.venv/bin/python run.py backfill --week-start 2026-11-16 --target live-prod --write
```

By default, both `backfill` and `migrate` consider all existing reports in
the selected week, even if a sleep section already exists. Use
`--missing-only` if you want to limit the update to missing or placeholder
sleep sections. A section is a placeholder when it has neither a numeric
current-week average sleep duration nor a numeric current-week average
awakening count. Zero awakenings counts as an actual reading.

For migration, use a local week whose three fields are already consistent.
Migration transfers the saved values and
does not check whether the summary was previously regenerated.

## What to check

Only `--write` commits. Migration matches ward ID and exact week. It inserts
missing reports only for wards already in the live roster, and preserves all
other JSON and the template version when updating an existing report.
`to_insert` and `to_update` are preview counts. `inserted` and `updated`
are write counts, and `skipped_missing_ward` counts local wards missing from live.
Write mode updates every eligible row, including rows whose three fields
already match, and refreshes `updated_at`. Writes verify the full resulting
JSON before commit. `already_matched` is a subset of `ready`, not a skip count.

- `status` distinguishes `missing_sleep`, `placeholder_sleep`, and
  `has_sleep_readings`. It does not certify the summary and actions. Use the equivalent backfill or migration preview to
  see `ready` and `already_matched` for all three fields.
- `unsupported_report` counts rows whose saved facts cannot safely be used to
  refresh all three fields. No changes are made to those rows.
- `missing_local_section` counts migration candidates with no local sleep
  section to patch onto an existing live report. `invalid_report` counts invalid report JSON.
- An absence of nightly observations renders the standard `정보 부족`
  sleep section. It does not produce a sleep-related guardian action.

Configuration comes from the workspace `.env`, with exported values taking
precedence. Backfill reads observations from `ANSIMK_DATABASE_DSN`, even when
its destination is live. Local reports live in
`archive.resources_ward_weekly_report` using
`WEEKLY_REPORT_STORAGE_DATABASE_DSN` (falling back to `ANSIMK_DATABASE_DSN`).
Live targets use the existing `LIVE_DEV_*` or `LIVE_PROD_*` SSH and database
settings and the configured live schema (default `ansimk`). Ward IDs must
identify the same people in the local and live databases.
