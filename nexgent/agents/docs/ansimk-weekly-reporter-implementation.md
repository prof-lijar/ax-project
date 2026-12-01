# Ansimk weekly reporter implementation

## Weekly sleep patterns (2026-11-23)

The private source service reads one bounded page of wards and two consecutive
weeks of `ansimk.analysis_wardsleepnight` by `night_date`. For each week,
duration is elapsed minutes between paired timestamps and awakenings are the
mean of recorded nightly counts. Each average has its own denominator. Zero
awakenings is an observation. The nightly source's Korean local clock and
learned `usual_sleep` / `usual_wake` baselines define clock deviations, using
the shortest distance across midnight. Weekly mean clock times are anchored to
the night date before comparing weeks.

New reports use `weekly-report-v6` and store `sleep_pattern` beside
`living_activity`. Its two metric cards contain current and previous numeric
averages and Korean display values. Missing values use JSON null and display
`-`. Historical v5 reports still deserialize. The same sleep finding supplies
the section tag, template, guardian guidance and qualitative summary input.

Select RISK before CAUTION before GOOD. Ties use sheet order (bedtime, wake
time, duration, awakenings). Equivalent duplicate GOOD entries use the first
template ID. Bedtime deviations above 120 minutes on at least three nights
trigger RISK. For either clock, any night above 60 through 120 minutes or a
weekly mean shift of at least 90 minutes qualifies for CAUTION. Stable clocks
require a measured maximum deviation of at most 60 minutes. A duration decrease
above 10% through 20% is CAUTION and an absolute change through 10% is GOOD.
An increase of at least two awakenings or at least 30% is CAUTION. Otherwise,
a difference through one awakening is GOOD. Percentage comparisons require
a positive baseline. Unlisted changes do not generate additional grades.
When no rule matches, show the available values and an ungraded section.

Sleep CAUTION and RISK produce `GUI_SLEEP_01` and `GUI_SLEEP_02` respectively,
after any device guidance and before activity and environment within the
three-card limit. Summary prompt v29 receives the qualitative finding only.
Both model validation and fallback include the selected observation. With
no verified sleep finding, the summary omits sleep.

## October 26 saved-count correction tool (2026-11-02)

`playground/fix-oct26-previous-counts/run.sh` previews or applies a fixed-week
repair for all saved October 26–November 1 reports. It copies each ward's
October 19–25 actual motion and remote-control totals into the newer report's
previous counts, then updates comparison percentages and displays. Current
counts, classifications, narrative, scores and guardian actions are preserved.
Local archive and production are separately selectable and default to both;
each reads its own prior saved report. The live preview confirmed identical
plans for both targets. This is an operator tool, not a scheduler or graph hook.

Writes use separate repeatable-read transactions, row locks, private flushed
backups, original-JSON checks and full patched-JSON verification before commit.
Missing baselines or invalid reports are skipped explicitly. Local commits
first; cross-database atomicity is not promised. Rerun preview after partial
failure and retry the failed target. Exports are not rewritten. Tests cover
scope, date/identity validation, field preservation, idempotence, missing/null/
zero/invalid values, backup failure, conflict rollback, readback failure and
partial-target cleanup. Applied and verified on 2026-11-02: each database
updated 5,571 reports, retained 717 already-matching reports and skipped nine
missing baselines. Post-commit previews showed zero eligible updates, and
before/after comparisons verified preservation of baseline and unrelated
fields. The 27 correction tests passed. See [commands, execution receipts and recovery](../playground/fix-oct26-previous-counts/README.md).


## Saved previous-week activity counts (2026-11-02)

The source API now copies previous motion and remote-control totals from the
same ward's saved report in local `archive.resources_ward_weekly_report` for
exactly the preceding Monday–Sunday. It reads
`living_activity.activity_detection.metrics.current_week` and
`living_activity.remote_control_usage.metrics.current_week`; it never
recalculates these two comparison totals from historical daily summaries.
Current-week totals still come from `ansimk.analysis_devicedailysummary`.
Percentages, classifications, narrative facts and guardian guidance use the
copied comparison totals through the existing deterministic policy.

The bounded, parameterized read uses the source API's `ANSIMK_DATABASE_DSN`
and requires SELECT on the local archive report table. This database must
contain the reports committed by the bulk writer (including when a separate
storage DSN is configured). Raw observations remain exclusively in `ansimk`;
this saved-report read is the explicit archive exception. Both interactive
and bulk generation share the source API. No full report JSON enters graph
state, and no new write path, connection setting or public schema is added.

Missing prior reports, missing/null fields and malformed, negative or
non-finite counts produce unavailable comparison values and the source warning
`ward-<id>: previous_activity_counts_unavailable`. Valid signals are copied
independently. Zero remains zero and retains the unavailable-ratio policy.
There is no raw-count fallback or lookup of an older report. A database read
failure follows the existing source error/retry path. Other previous-week
metrics, including risk events and compatibility activity averages, retain
their existing source calculations.

Acceptance: changing historical daily counts cannot change either saved
comparison total; current counts and risk metrics stay source-derived; exact
ward/week selection, null/zero/invalid counts and source failure are tested.
The regression reproduces the observed 2,278/1,123 saved counts versus
3,002/1,606 refreshed source totals with synthetic ward IDs.

Rollout: rebuild/recreate the source API between jobs and verify its archive
SELECT access. Start fresh jobs; already-staged bulk metrics and completed
reports retain their original values. Historical changes require explicit
regeneration, earliest week first when regenerating adjacent weeks, followed
by normal migration. Production-only manual corrections are not mirrored into
local archive reports, so reconcile the local baseline before expecting those
corrections to carry forward. Correcting incomplete current-week source data is
a separate concern; copying prior counts intentionally preserves the saved
report's value. Implementation does not deploy or rewrite stored reports.

Validation: 162 targeted source, graph, renderer, activity-policy, API and
quality tests passed. The PostgreSQL selection test passed with synthetic
inline rows in a read-only transaction. A read-only source-service check for
ward 13554 returned current 2,710/1,967 and copied previous 2,278/1,123, with
no warnings. Changed-file Ruff, LangGraph validation, local Compose rendering
and the weekly-reporter skill validator passed. Full-suite validation remains
incomplete: two existing notification deployment contracts fail against parent
Compose configuration, and broad runs stalled (including the existing bulk
source-timeout test). Whole-tree Ruff also reports existing ordering issues in
`packages/integrations/src/ax_integrations/__init__.py` and
`tests/unit/test_rag_chat_graph.py`. No parent Compose files were modified.

Configuration update (2026-10-27): all agent clients and migration scripts use
`agents/.env`. See [unified environment](unified-environment.md); this supersedes
the older separate notification and migration settings described below.

Date: 2026-08-24

Status: **Implemented backend compatibility graph and durable bulk reporting**

## Weekly-report schedule moved to 04:00 KST (2026-10-26)

The fixed Monday cron now starts at 04:00 Asia/Seoul (`0 4 * * 1`),
following the operator's backup/restore schedule change. The independent
monitor uses the same start time and detects missed starts from 04:15 KST.
The reporting period remains the previous completed Monday–Sunday week.
Rebuild/recreate both scheduler and monitor between jobs to activate this change;
see [scheduler deployment](../apps/weekly_report_scheduler/README.md#production-rollout-and-recovery).

## Local database for completion coverage (2026-10-26)

Completion notification coverage now reads only the local database configured
by `WEEKLY_REPORT_STORAGE_DATABASE_DSN` or `ANSIMK_DATABASE_DSN` in the process
environment/`agents/.env`. The local connection reads `ansimk` roster and device
links plus `archive.resources_ward_weekly_report`. Coverage export bypasses SSH,
playground target configuration and `SOURCE_DATABASE_DSN`. Migration still uses
its separate production target and must commit before notification submission.
The Slack footer labels success as local DB storage; it does not claim verified
production coverage. Existing frozen notification payloads and accepted receipts
retain their idempotency behavior. See [local notification coverage](../../docs/08-implementation/weekly-report-local-notification-coverage.md).

## Device relationship correction (2026-10-26)

The October 23 sections below incorrectly described `has_device` as a physical
ward column. The source schema has no such column. Current eligibility uses
`resources_device.location_id -> resources_location.id` and
`resources_location.ward_id -> resources_ward.id`, all in `ansimk`.
A shared `EXISTS` predicate filters discovery, derives `has_device` for explicit
requests, and determines completion coverage skips. Multiple devices/locations
do not duplicate wards. Offline but linked devices remain eligible; wards
without a linked device are skipped. This supersedes the earlier null-flag rule.
See [device relationship fix](../../docs/08-implementation/weekly-report-device-relationship-fix.md)
for validation, permissions, deployment, and failed-week recovery.

## Weekly-report skipped-device completion counts (2026-10-23)

Completion coverage snapshots now use version 2 and retain regional `skipped`
counts for production wards with `has_device=false`, alongside eligible totals
and successes. The same read-only snapshot covers both weeks; excluded wards
remain skipped even when historical reports exist. Null flags remain eligible.
Slack shows the overall skipped count in its summary and fallback text, plus
an eighth regional table column, `기기 미연결·제외(명)`. Missing rates continue
to use only eligible wards. Both weeks use the current production roster and
current device flags, rather than historical connection state or worker logs.

Version 1 snapshots retain their existing seven-column format. Frozen pending
payloads and accepted receipts are unchanged; no resend or new idempotency key
is introduced. Rebuild the scheduler for new snapshots and messages.

## Weekly-report device eligibility (2026-10-23)

Wards with `ansimk.resources_ward.has_device = false` are excluded before
metrics or narrative generation. Discovery filters them before applying the
page limit; explicit requests return `SkippedWard(reason="no_device")` and
bulk selection accepts that intentional exclusion. Missing wards and other
source skips still fail bulk completeness validation. Eligible wards without
observations continue to receive no-data reports. Null device flags retain
existing eligibility; only explicit false is excluded.

Production completion coverage uses the same exclusion for both reporting
weeks, so intentionally excluded wards do not count as missing reports.
Existing stored reports, staged bulk inputs, and scheduler receipts are not
rewritten. Rebuild the source API, worker, and scheduler together between jobs;
use fresh jobs to apply the new selection policy.

## One-time previous-count correction (2026-10-17)

The standalone operator tool in `playground/fix-oct5-previous-counts/` copies
each ward's published September 28–October 4 activity and remote-control totals
into the October 5–11 report's previous-week fields, recalculating the ratios
and display strings. It reads and writes the production report table directly
through its own SSH launcher, using the existing migration connection settings.
The normal migration scripts are unchanged. Preview is read-only; `--write`
saves a private original-row backup before committing one transaction.

Per operator instruction, classification changes do not block this numeric
correction. Existing classifications, summaries, and guardian guidance are
preserved, even where they no longer agree with the corrected comparison.
Missing September reports and malformed inputs are skipped explicitly. No
generation, local archive update, or permanent comparison-policy change occurs.
An ordinary regeneration or archive-to-production migration can overwrite this
one-time correction. See the [operator commands and recovery notes](../playground/fix-oct5-previous-counts/README.md).

The operator committed 5,546 corrections; 1,066 reports already matched and 42
had no September baseline. A subsequent read-only production fetch verified
both counts matched for all 6,612 comparable reports, with zero mismatches and
zero remaining updates. Validation: 22 focused tests and the full suite of
804 tests passed (25 opt-in skips), along with changed-file Ruff, LangGraph,
production Compose rendering, and weekly-reporter skill validation.

## Explicit weekly-report regeneration command (2026-10-17)

The scheduler CLI accepts `--week-start YYYY-MM-DD --regenerate RUN_KEY` to
regenerate a completed reporting week and then run the existing production
migration. The bounded run key creates a separate stable bulk idempotency
namespace, including cursor hashes for continuation batches, and a success
receipt under `regenerations/<RUN_KEY>/<Monday>.json`. Repeating the key reuses
jobs and resumes migration; a completed regeneration skips both stages. Original
cron receipts and default scheduler keys are preserved.

The existing global pipeline lock, heartbeat/failure tracking, all-batch storage
checks, 24-hour generation deadline and production migration gate remain in
force. No successful regeneration receipt is written before migration succeeds.
A terminal failed generation requires correction and a new run key; a failed
migration can reuse its completed jobs with the same key. Existing per-week
completion notification receipts are reused without a new correction message.
Rebuild the scheduler image before using the new option; no live generation,
production writes or deployment were performed while implementing the CLI.
See [scheduler commands](../apps/weekly_report_scheduler/README.md).

Validation: 115 focused scheduler/notification tests passed; the full suite
passed with 782 tests and 25 opt-in skips. Changed-file Ruff, CLI help,
LangGraph validation, production Compose rendering, skill validation, and
whitespace checks passed. Tests cover existing-receipt bypass, distinct stable
job keys, continuation batches, migration retry, failed-generation gating,
unsafe-key rejection, and explicit reporting-week selection.

## Weekly-report source restored to ansimk (2026-10-17)

Per operator instruction, all five source queries now explicitly read
`ansimk.resources_ward`, `ansimk.analysis_devicedailysummary`,
`ansimk.analysis_wardevaluation`, and `ansimk.dispatch_dispatchrequest`.
This supersedes only the source-read portion of the October 6 archive decision.
The connection remains `ANSIMK_DATABASE_DSN`; no search-path fallback is used.

Investigation of October 5–11 found archive daily summaries with seven dates
but partial-day counts. For the investigated ward, each summary matched exactly
the raw measurements before 04:00 KST (48 samples/day), while raw measurements
continued through approximately 23:58 (287 samples/day). The archive weekly
activity/remote totals were 530/268; full-day raw totals and ansimk daily totals
were 8,193/3,175. Date coverage alone does not establish full-day completeness.
The upstream archive synchronization cause remains unconfirmed.

Local report storage and recovery remain in `archive.resources_ward_weekly_report`;
production migration/delivery and the optional outbox retain their existing
boundaries. Source wards therefore still need archive ward parents for local
storage. A read-only check found all 6,656 ansimk wards had archive parents.
No database schema, credentials, calculation rules, or report content are changed
by this source switch itself.

Rebuild/recreate the source API between jobs and use fresh jobs so staged
archive snapshots are not reused. Existing reports and scheduler success
receipts are unchanged; affected weeks require explicit regeneration and
migration. Regression tests bind each query to ansimk and exercise roster
selection with a competing archive roster.

## Guardian-action template catalog correction (2026-10-16)

Guardian-action cards use the approved `GUI_` template IDs, and the
activity-decrease and device-position descriptions match the catalog.
Selection rules and variant numbers are unchanged. The complete-reception-
absence card still has no template ID. Parameterized regression coverage
checks the corrected descriptions and IDs in both JSON cards and Markdown.
Previously stored reports require regeneration to adopt these corrections;
no production regeneration or live service validation was performed.

Validation: 100 focused unit tests passed, changed-file Ruff checks passed,
and `git diff --check` passed. Pytest reported dependency deprecation warnings.
Run the same checks from `nexgent/agents`:

```bash
.venv/bin/pytest tests/unit/test_weekly_report_guardian_guidance_policy.py tests/unit/test_weekly_report_rendering.py tests/unit/test_weekly_report_graph.py tests/unit/test_weekly_report_nodes.py
.venv/bin/ruff check workflows/weekly_report/domain/guardian_guidance_policy.py tests/unit/test_weekly_report_guardian_guidance_policy.py
git diff --check
```

## Shared backend notification settings (2026-10-06)

The production scheduler and monitor read notification settings only from a
read-only mount of `backend/prod.env`. Backend `NEXGENT_SLACK_ENABLED=true`
enables both reporter completion and failure notifications without a second
toggle. Both reuse `NEXGENT_NOTIFICATION_SERVICE_TOKEN`, the backend `default`
channel alias, and the fixed internal backend API. Legacy scheduler-specific
notification keys are removed from the example and ignored by the loader.
Production Compose and the monitor overlay mount the same file used by backend
and notification worker; development stacks do not receive these credentials.

Rebuild/recreate the scheduler and monitor using the command in
[notification deployment](weekly-report-failure-notification.md#deployment-and-recovery).
No generation, migration, notification replay, or live Slack test was triggered.
Docker deployment remains pending because daemon access requires interactive
sudo authentication. Existing report-schema changes and production delivery
gates are preserved.

Validation: 767 tests passed and 25 opt-in tests skipped; changed-file Ruff,
production/monitor and agent-only Compose rendering, LangGraph validation,
skill validation, and whitespace checks passed. Loading the actual backend
`prod.env` with the new parser confirmed notifications enabled, the default
destination, and a configured service token without printing secrets. Tests
verify both completion/failure submission, disabled behavior, ignored legacy
overrides, redacted invalid settings, and shared production mount wiring.

## Local archive schema (2026-10-06)

Source reads and local report writes now use `archive` in the existing source
database. Local output is `archive.resources_ward_weekly_report`, with a ward
foreign key to `archive.resources_ward`. Migration `004` creates the local
table if absent and preserves existing archive tables. This supersedes the
local storage schema recorded in the September 3/4 sections below.

The scheduler migration reads archive reports and writes the existing
production `ansimk.resources_ward_weekly_report`. Production ward checks,
coverage SQL, and schema are unchanged. Recovery follows the local archive
writer. The optional operational outbox stays in local
`ansimk.weekly_report_sync_outbox`, preserving pending deliveries and atomic
enqueue within the same database. No historical reports are moved.

Live read-only checks confirmed source column compatibility, all five queries,
one bounded source-service request, and the archive report foreign/unique keys.
Archive contained 6,646 wards, including 34 absent from the local `ansimk`
roster. Rebuild source API, worker, and scheduler together between jobs; use
fresh job keys and do not resume pre-switch partial jobs. Existing scheduler
receipts still prevent automatic regeneration. No live writes or deployment
were performed during implementation.

Validation: 745 tests passed and 25 opt-in tests skipped in the full suite;
16 storage/sync integration tests passed against a disposable PostgreSQL
instance. Changed-file Ruff, LangGraph validation, Compose rendering, skill
validation, and whitespace checks passed. Whole-tree Ruff retains two unrelated
import/export-order findings in integrations and the RAG graph test.

Deployment prerequisite: the configured source role can SELECT but cannot
INSERT or UPDATE archive reports. Supply a writer through
`WEEKLY_REPORT_STORAGE_DATABASE_DSN` with archive schema/table permissions.
The live upsert was prepared successfully but never executed. Database grants
and production data were not changed.

## Operational failure notification (2026-09-29)

Scheduler attempts now persist stage, safe batch status/counts and heartbeat.
Generation, migration, configuration, notification and termination errors can
send Korean native-block failure alerts through the existing backend API.
A separate process detects scheduler heartbeat loss, excessive runtime and
missed scheduled starts without querying production report data. Durable
idempotent failure-event retries do not repeat generation or migration. The
monitor is included in agent-only scheduled Compose and an agents-owned
production overlay. See [failure monitoring](weekly-report-failure-notification.md)
for rollout, recovery and the external-monitor requirement for host outages.

## Operational completion notification (2026-09-29)

After scheduled production DB migration commits, the scheduler can submit an
aggregate Slack notification through the backend notification API. The workflow
owns address-based regional coverage and deterministic formatting for the two
completed weeks. A separate read-only target query, frozen payload, per-week
idempotency key and acceptance receipt let operators retry notification without
regeneration or database migration. See [counting policy, configuration and
recovery](weekly-report-completion-notification.md). Graph execution and existing
per-report Slack approval are unchanged.

The operational message uses the backend's native Block Kit contract with a
Korean header, summary, date context, table, dividers and complete calculation
notes. Each region has two rows with subscriber counts, successes, missing
counts, missing rates and percentage-point changes. All information is retained;
the actual backend schema and renderer are tested. Pending immutable requests
keep their original layout during recovery.

## Source reliability and diagnostics (2026-09-28)

Source pages retry transient failures up to three attempts within the same job,
with bounded deadlines and backoff. Worker JSON diagnostics preserve job/stage,
attempts and content-free cause information; scheduler failure events expose job
identity and progress. Permanent errors remain terminal. See
[retry policy, tests and deployment](weekly-report-retries-and-diagnostics.md).

## All-ward reporting and internal fallback metadata (2026-09-21)

The operator requires every ward, including those without weekly source data,
to receive a report. Record-only discovery and successful partial batches are
superseded. The scheduler follows bounded continuation jobs to exhaustion and
requires complete counts before migration. Narrative failures retain reports
through deterministic fallback, with a neutral fixed summary if prose-policy
validation itself fails. Fallback mode/reason remain internal; Markdown omits
the generation notice and frontend `generation_notice` stays null. See
[acceptance, validation, and rollout](weekly-report-completeness.md).

## Activity-caution fallback correction (2026-09-21)

Read-only source reproduction for ward `13554`, reporting September 14–20,
2026, failed with `weekly summary uses a contradictory stable close`. The
lifestyle-pattern section was CAUTION, while the overall score was GOOD.
Activity CAUTION descriptions contain observations without action sentences,
so the fallback selected the overall GOOD closing, `평소처럼 안부를 확인해
주세요.`, which the existing attention validator correctly rejected. The same
branch with an unavailable overall score omitted the required closing action.

The fallback now uses `안부를 한 번 확인해 주세요.` when an activity or
lifestyle-pattern attention signal has no selected section/overall action.
Specific device/environment actions and overall attention actions retain their
priority. The validator, classifications, model prompt, report schema, and
storage behavior are unchanged.

Acceptance: fallback generation must succeed for activity/pattern CAUTION in
either direction with GOOD or unavailable overall score, retain one closing
action, and continue rejecting contradictory routine reassurance. Nine new
regression cases failed before the fix. After the fix, 101 focused tests and
the full suite (637 passed, 21 skipped) passed. Actual ward data also passed
local fallback validation and structured rendering for the requested dates.
Changed-file Ruff, LangGraph validation, Compose rendering, and skill
validation passed. Whole-tree Ruff retains two unrelated import/export
ordering findings in the integrations exports and RAG graph tests.

The configured local report database had no row for this ward/week. Original
job metadata and worker logs could not be inspected because Docker requires
interactive sudo authentication, so the historical model failure/validation
reason is unconfirmed. No database writes, report delivery, or deployment were
performed. Rebuild the deployed weekly-report worker, regenerate this ward for
`2026-09-14` using a fresh selected-ward ZIP-only job, and verify completion.
The existing [storage recovery command](weekly-report-database-recovery.md)
can then validate that new single-report job with `--expected-count 1` and
explicitly persist it with `--write`. Production migration is a separate step;
the migration script selects the whole week, not a single ward. Resuming the
old terminal job or scheduler receipt does not regenerate a failed item.

## Update: selective database recovery (2026-09-08)

Operator recovery supports `--write --skip-not-null`: bounded batch savepoints
fall back to individual row savepoints only for NOT NULL violations (23502).
Valid rows commit together; other errors still roll back. Output identifies
skipped ward IDs and columns; exit code 2 indicates skipped rows, including
all-skipped runs. Regular bulk finalization retains atomic storage. See
[database recovery](weekly-report-database-recovery.md) for commands and status
semantics. No source/model calls or queue status changes occur in recovery.

## Update: Fixed Weekly Cron Scheduler

Date: 2026-09-04

`apps/weekly_report_scheduler` is a new independently deployable cron service.
Its container timezone is fixed to `Asia/Seoul`, and BusyBox cron executes the
submission command with `0 4 * * 1`: every Monday at 04:00 KST. The command
selects the previous fully completed Monday-through-Sunday reporting period
and submits a maximum 10,000-report job to the existing private bulk API.

The idempotency key `cron-weekly-report-<week_start>` makes bounded transient
retries safe and prevents duplicate jobs for the same reporting week. The
response is size-limited and checked for a valid job ID, state, and matching
week. Structured logs contain only content-free attempt, status, week, and job
metadata. The scheduler has no database credentials and neither generates
reports nor calls the model itself.

The production Compose topology (`../compose.prod.yaml`) starts the service
by default and owns the
automatic schedule. Agent-only and complete development topologies include it
behind the opt-in `scheduled` profile, preventing duplicate weekly generation
when environments share external source, writer, or model systems. Every
enabled scheduler waits for the private bulk API to become healthy. Existing
manual bulk controls remain unchanged. Cron does not provide a durable
missed-run ledger: after all bounded delivery attempts fail, an operator must
submit that week manually.

The page schedule card now labels the configured server-cron default. Its weekday,
time, and enabled interactions remain local UI previews, and Save remains
disabled; changing the card does not reconfigure the fixed cron service.

Validation completed on 2026-09-04:

```text
Scheduler/API/deployment focused tests      14 passed
Agent test suite                            361 passed, 1 optional skip
Scheduler-focused Ruff                       passed
Frontend Vitest suite                       203 passed (20 files)
TypeScript/Vite production build             passed
LangGraph configuration                      valid, 4 graphs found
Agent/development/stable Compose rendering   passed
Project skill validation                     passed
Scheduler image build                        blocked: Docker socket permission
```

The repository-wide Ruff command also ran. It is currently blocked by two
pre-existing import/export ordering findings in `ax_integrations.__init__` and
`test_rag_chat_graph.py`; neither file is part of this scheduler change.

## Update: Frontend Bulk-Only Workflow

Date: 2026-09-04

The first-party frontend now exposes Weekly Reporter only through the durable
bulk control plane at `/agents/1`. Quick Preview, interactive per-ward report
review, the Chat-triggered reporter run, the `/test-agent` sidebar route, and
the frontend Agent Server SSE parser/types for `ansimk_weekly_reporter` were
removed. `/test-agent` redirects to `/agents/1` for old bookmarks. The catalog
keeps Weekly Reporter visible but marks it as non-Chat-capable.

The bulk browser client remains responsible for job submission, content-free
status polling, recent-job selection, cancellation, and verified ZIP download.
The registered LangGraph workflow remains available as a backend compatibility
surface and continues to be covered by backend tests; this change does not
remove or alter its source, calculation, rendering, or Slack boundaries.

Validation completed on 2026-09-04:

```text
Frontend Vitest suite                       202 passed (20 files)
TypeScript/Vite production build            passed
Tauri cargo check                           passed
npm audit --audit-level=moderate            0 vulnerabilities
LangGraph configuration                     valid, 4 graphs found
Root development Compose rendering          passed
Git whitespace validation                   passed
```

## Update: Report Storage Table Rename

Date: 2026-09-04

The approved durable frontend JSON target is now
`ansimk.resources_ward_weekly_report`. The bulk writer UPSERT, canonical schema
migration, contract test, workflow documentation, and project-local source
contract use the new name. This supersedes the original
`ansimk.ward_weekly_report` name recorded in the 2026-09-03 storage
implementation below; columns, foreign key, unique ward/week key, transaction
behavior, and stored `template_data` are unchanged.

Validation completed on 2026-09-04:

```text
Focused storage tests                         4 passed
Targeted Ruff                                passed
LangGraph configuration                      valid, 4 graphs found
Root development Compose rendering           passed
Root production-server Compose rendering     passed
Standalone Agent Server Compose rendering    passed
Weekly Reporter skill validation             passed
Git whitespace validation                    passed
```

The complete 351-test agent suite reached the unrelated
`test_reader_builds_delimited_document_content` attachment-reader test after
39 results and then exceeded a 90-second diagnostic timeout. Full Ruff also
reported two pre-existing ordering findings in
`packages/integrations/src/ax_integrations/__init__.py` and
`tests/unit/test_rag_chat_graph.py`; neither file is part of this table rename.

No live storage query or write was performed against the configured database.
After supplying the writer DSN, the remaining read-only deployment check is:

```bash
psql "$WEEKLY_REPORT_STORAGE_DATABASE_DSN" --no-psqlrc --tuples-only \
  --command "SELECT to_regclass('ansimk.resources_ward_weekly_report');"
```

It must return `ansimk.resources_ward_weekly_report` before restarting a bulk
worker with this code.

## Update: Concurrent Bulk Job Admission

Date: 2026-09-04

The `serve` worker now admits up to four distinct bulk jobs concurrently instead
of awaiting the oldest job to completion. The limit is configurable with
`WEEKLY_REPORT_ACTIVE_JOB_LIMIT`. A single process-wide semaphore preserves
`WEEKLY_REPORT_WORKER_CONCURRENCY` as the aggregate ceiling across all admitted
jobs, and the scheduler excludes its active job IDs when selecting the next
oldest job. Per-job producer, item, finalizer, cancellation, and terminal-failure
boundaries remain unchanged.

Validation completed:

```text
Focused bulk/runtime/contract tests            18 passed
Suite excluding two Chat attachment test modules 336 passed, 1 skipped
Targeted Ruff                                  passed
LangGraph configuration                        valid, 4 graphs found
Development and standalone Compose rendering   passed
Git whitespace validation                      passed
```

The unfiltered suite still stalls in an existing Chat attachment graph test, and
full Ruff still reports the two unrelated pre-existing import-order findings
listed in the storage-table update above. No live worker was rebuilt because
the pending storage-table change requires its documented database migration
check before restart.

## Outcome

`ansimk_weekly_reporter` calculates a current and previous seven-day snapshot
for each selected ward, creates a grounded qualitative fact package, asks the
configured LLM for warm Korean prose, validates it, and renders deterministic
Markdown in the guardian-facing weekly-life-report template. The spreadsheet
wording tab is a tone and safety reference only; its field names, scores, and
thresholds are not calculation rules.

## Boundaries

```text
PostgreSQL raw tables
  -> reusable read-only asyncpg pool
  -> private weekly-report FastAPI source API
  -> typed workflow-local HTTP client
  -> deterministic qualitative facts
  -> warm Korean reporter agent
  -> narrative validation or template fallback
  -> grounded Markdown and versioned result
  -> optional human-approved Slack reports destination
```

- `apps/weekly_report_api` owns the private HTTP process, health endpoints,
  database lifecycle, and safe error mapping.
- `apps/weekly_report_bulk_api` owns the private operator control plane for
  job submission, recent-job discovery, progress, cancellation, and verified
  ZIP download. It does not execute reports itself.
- `apps/workers/weekly_report.py` owns the independently scalable producer,
  consumer, and finalizer process.
- `packages/integrations` owns the reusable read-only PostgreSQL pool.
- `workflows/weekly_report/source` owns source SQL and exact calculations.
- `workflows/weekly_report/tools` owns the workflow-specific source client.
- `workflows/weekly_report/agents/reporter` owns prompt, policy, retry, and
  fallback behavior.
- `workflows/weekly_report/domain` owns qualitative fact selection and Markdown.
- `packages/integrations` also owns reusable outbound Slack transport and
  destination validation.
- `workflows/weekly_report/slack_delivery.py` owns explicit, post-generation
  delivery approval and per-report sending.
- `.agents/skills/weekly-reporter` teaches future development agents these
  boundaries without adding global configuration.

## Source and calculations

Candidate wards are every row in `ansimk.resources_ward`, ordered by ID,
irrespective of weekly records. Explicit ward IDs are also supported; missing
IDs are returned in `skipped` by the source and cause the bulk run to fail.
Automatic selection returns an opaque cursor bound to the week and timezone.
The compatibility graph caps requests at 25 wards; bulk source pages cap at 100.

The source service reads fourteen days so both current and previous values use
raw data. It implements the verified server semantics:

- weighted environment averages using measurement counts;
- minima and maxima over stored daily extrema;
- per-date environment departure counts after collapsing multiple device rows;
- arithmetic activity and sleep averages over non-null rows;
- weekly movement and remote-control totals over non-null rows;
- per-row good, power, and weak-position device-reception occurrence counts;
- linear clock-time averages;
- risk-event count for `DANGER` evaluations;
- distinct local danger dates for compatibility;
- `DANGER` to `STABLE` resolution transitions seeded from the last prior event;
- average non-null risk score, rendered through the approved score policy;
- dispatches created in the period and their current resolution flag.

Management notes, evaluation notes, dispatch descriptions, admin history, and
raw rows never enter the model prompt.

Every source relation is schema-qualified with `ansimk`, restored on
2026-10-17. Matching relations in `ansimk_clone` and `archive` cannot be selected
by the connection's PostgreSQL `search_path`. The source database remains
selected by `ANSIMK_DATABASE_DSN`. Production delivery and coverage remain
bound to production schema `ansimk`.

## Private API

Endpoints:

- `GET /health/live`
- `GET /health/ready`
- `POST /internal/v1/weekly-report/source`

The POST body is `WeeklyReportRequest`; the response is
`WeeklyReportSourceResponse`. Both reject unknown fields and carry
`schema_version`. The endpoint is available only on the private Compose network.

## Narrative contract

Prompt version `weekly-korean-free-summary-v28` receives validated,
report-facing weekly data and returns the complete `한주 총평` as plain Korean
body text. The payload contains the subscriber name as summary identity and
deterministic `생활 활동`, `생활 패턴`, `실내 환경`, and `기기 상태`
results and approved guardian actions. It does
not contain raw rows, totals, ratios, thresholds, dates, measurements, sleep or
dispatch fields, `summary_outline`, `required_topics`, or a Python-selected
activity-combination sentence. Report `기본 정보`, overall score-band,
risk-management, and separate-record data are not part of the summary payload.

The model starts with `지난 한 주 [이름]님은`, places the core activity and
everyday lifestyle-pattern flow in that first sentence, and then connects
indoor environment, device state, and a grounded close as one short paragraph. It should sound like an
experienced guardian-support adviser, not a field list or machine-generated
report. Missing and incomparable data remain limitations rather than abnormal
conditions, and the model may not invent causes, diagnoses, risks, or actions.
It must synthesize related findings, state each fact once, and merge
same-purpose actions. Sparse reports remain concise rather than adding generic
reassurance.

Overall score-band status is not a safety determination, and device reception
is only the reliability of incoming information. Risk management and separate
records are omitted from the model payload and summary in every case; the
deterministic detail section is unchanged. Any attention signal prevents a contradictory
`평소처럼 지켜봐 주세요` close; the summary instead uses a relevant approved
action once.

The writer persona is an experienced customer-support adviser describing a
parent living alone to an adult child who lives apart. It says `활동` and
`TV 이용 등 일상적인 생활 패턴`, never `TV 이용 시간`. All observations
precede one consolidated final action sentence. Validation rejects emotional
directions such as `다정하게`, action requests before the last sentence, and
new facts added after an action.

Normal summaries use two to four sentences and reject a sequence of short
single-fact section copies. Related GOOD activity/pattern findings and related
GOOD device/environment findings are combined. For summary presentation only,
an underscore after a bracketed service label is normalized to a space; stored
identity and the deterministic basic-information section are unchanged.

The fixed opening already carries the topic particle in `[이름]님은`, so its
first clause may not immediately repeat `은/는` with `활동은`, `생활 활동은`,
or `생활 패턴은`. It uses an `이/가` subject form such as `활동이`; later
contrastive topic particles are still allowed. Validation sends a specific
bounded correction for this defect, and fallback wording follows the same rule.

When the subscriber has a usable supplied name, validation requires that name
in the opening and rejects generic substitute honorifics in later references.
For deterministic complete lifestyle-information reception absence
(`기기 상태: 자료 없음`), the prompt omits all other report areas and provides
only the subscriber, reception absence, and power check. Validation requires
the approved two-sentence copy and rejects generic overall-state or unrelated
sensor interpretation.

Validation requires one body-only Korean paragraph in warm `해요체`. It rejects
titles, labels, Markdown, line breaks, every digit, `움직임`, `리모컨`, `GOOD`,
`CAUTION`, `RISK`, formal administrative endings, excluded topics, urgent
terms, unsupported claims, and omission of any material deterministic
CAUTION/RISK area. It also rejects all risk-management references, repeated
sentences, repeated check-in intent, unsupported safety reassurance, a stable
close that conflicts with an attention signal, persona-misaligned wording,
actions before the final sentence, and new facts after an action, plus `위험`,
rushed or alarm-amplifying words, and exclamation marks. Invalid output receives
one bounded correction attempt. Remaining model or validation failures use a
deterministic fallback built from the same report-facing section descriptions
with duplicated local actions removed. If that prose also fails validation,
a fixed neutral summary preserves the deterministic detail report. Generation
metadata identifies fallback internally; no generation notice appears in the
guardian-facing report.

Guardian action-card titles use the 2026-09-01 observation-style copy:
`평소와 비슷하게 지내셨어요`, activity/pattern increase or decrease, the
applicable environment statement, or the device check-needed statement.
Directional environment variants one through four select the same
`ENV_CAUTION_01` through `ENV_CAUTION_04` card for either CAUTION or RISK;
combined variants five through eight remain RISK-only. Card titles supplied to
the summary prompt are qualitative headings rather than action requests, so
the model and deterministic fallback ground their closing check in verified
section descriptions.

`WeeklyNarrative` remains the versioned compatibility contract. Python splits
the first validated sentence into `headline` and stores the remainder in
`analysis_text`; `observations` and model `suggestions` are empty. The renderer
joins the two text fields with one space, preserving the exact model-authored
paragraph. Deterministic guardian action cards remain separate. A zero-source
device week keeps its approved power-check guide; an unmatched received-row
combination does not create one.

Numbers are rendered only from `WardWeeklyMetrics`; generated prose is never
parsed to create calculations.

## Rendered report template

The deterministic renderer uses the following order:

1. `주간 생활 리포트` basic information and `한주 총평`, where practical
   guidance appears beside the finding that supports it;
2. one `생활 활동` section containing `활동감지` and `리모컨 이용`, followed by
   indoor environment, device-data reception, and risk management, with no
   numbering on any main detail heading;
3. up to three deterministic guardian action cards, each with its approved
   description, tag, and supplied template ID.

For the approved activity, environment, and device statuses, the third stage
uses code-owned guardian guides instead of model-authored mappings. Each guide
includes an exact internal condition, displayed title, description, tag, and
optional template ID. Guardian-action IDs use the approved `GUI_` namespace:
`GUI_GOOD_01`, `GUI_ACT_RISK_01`–`04`, `GUI_ENV_CAUTION_01`–`04`,
`GUI_ENV_RISK_05`–`08`, `GUI_DEV_POWER_01`, and `GUI_DEV_POS_01`.
Complete reception absence retains its separate power-check card with no
template ID because the catalog supplies no ID for that case. Existing saved
reports require regeneration to adopt the corrected IDs and approved copy.
The condition is not rendered; the remaining approved
fields form the action card. An unavailable-reception power check comes first;
otherwise guides are ordered device, movement, remote control, then environment
and capped at three. Model suggestions do not fill unused rendered slots
because they have no approved tag or template ID. A separate summary policy
owns the integrated closing action for `한주 총평`. Increase actions apply only
to CAUTION, while decrease actions use the specified RISK mappings.

The basic information shows the grounded weekly-average status score and its
calm classification but omits the full score-band legend. Sleep and dispatch
are not report topics and are never rendered.

The contract's exclusive Monday `week_end` is displayed as the inclusive
Sunday reporting date. The `활동감지` and `리모컨 이용` children compare current
and previous weekly totals independently. Each child shows its uppercase
status and metric values. Their exact guidance is combined once at the parent,
where one `태그` uses the worse status and its approved short summary:
`GOOD` for 70% up to but not including 150%, `CAUTION` for 40% up to 70% or
150% through 250%, and `RISK` below 40% or above 250%. Exactly 150% and 250%
are `CAUTION`; missing totals or a zero previous total
are disclosed as unavailable. The resulting qualitative guidance may enter the
model fact package, but totals, percentages, and thresholds do not. Indoor
temperature and humidity use inclusive year-round product-approved ranges:
`15℃ ≤ daily maximum temperature ≤ 31℃` and
`30% ≤ daily maximum humidity ≤ 70%`. Exact boundary values remain inside the
recommended range. All device rows are collapsed by date, then the highest
stored maximum temperature and humidity on each date are used to count range
departures. Zero or one departure day selects `GOOD`; two or three repeated
directional departure days select `CAUTION`; four or more select `RISK`.
Combined variants require both explicitly stated directional counters to meet
the threshold. The cool-humid CAUTION variant uses maximum temperature below
18℃, and the cold-humid RISK variant uses maximum humidity at or above 70%.
The private snapshot adds optional `cool_temperature_days` and
`humidity_at_or_above_70_days` counters while retaining compatibility with
older snapshots that omit them.
The renderer exposes exact approved copy, summary, counts, and extrema, while
the model receives only the qualitative description. Numeric ranges are
internal evaluation rules and are not rendered. The current week's average
`risk_score` is rounded to the nearest whole point using half-up rounding and
rendered with the product-approved `76–100 GOOD`, `26–75 CAUTION`, and
`0–25 RISK` statuses and their exact Korean guidance. The score, uppercase
status, guidance, and classification come only from deterministic Python;
the full legend is omitted, and missing or invalid values are marked unavailable
without delegating interpretation to the model.

The device-data reception section evaluates `temperature_count`,
`humidity_count`, `light_count`, `remote_control_count`, and `movement_count`
on each raw device-day row. At least two numeric counts in 0–10 inclusive
form a position occurrence, including rows with all-positive counts. Check
position first, then power (null temperature, humidity, and light), then good
(non-null/non-zero temperature, humidity, light, and movement). Null values
do not count as low. These categories remain mutually exclusive. The position
result uses `일부 생활 정보가 적게 들어온 날이 있었어요. 기기가 제자리에 있는지 확인해 주세요.`
and tag `위치 확인`.
Two repeated occurrences produce `CAUTION`, with power taking weekly
precedence; otherwise one or more good occurrences produce `GOOD`. Good
occurrences do not need to equal every source row. Unmatched rows are rendered
as `기타 수신 패턴` and do not override a matched weekly status. If source rows
exist but no weekly rule matches, the section says `판정 불가` without a power
claim. For a zero-source week,
the deterministic detail section displays
`기기 전원이 연결되어 있는지 확인해 주세요.` while leaving occurrence counts
unavailable rather than inventing a power event. Python renders status, exact
copy, summary, and counts; the model sees only qualitative section assessments
and exact deterministic guardian candidates.
Signal-loss counts and risk-management notes are not present in the source
contract; the report does not invent them, expose raw management text, or
render an empty `위험 관리 기록` placeholder subsection.

## Configuration and operation

Database settings:

```text
ANSIMK_DATABASE_DSN
ANSIMK_DATABASE_MIN_POOL_SIZE
ANSIMK_DATABASE_MAX_POOL_SIZE
ANSIMK_DATABASE_CONNECT_TIMEOUT_SECONDS
ANSIMK_DATABASE_COMMAND_TIMEOUT_SECONDS
```

Workflow source-client settings:

```text
WEEKLY_REPORT_SOURCE_URL
WEEKLY_REPORT_SOURCE_TIMEOUT_SECONDS
```

Outbound Slack settings:

```text
SLACK_BOT_TOKEN
SLACK_DEFAULT_CHANNEL_ID
SLACK_REQUEST_TIMEOUT_SECONDS
```

`SLACK_CHANNEL_REPORTS` is an optional logical destination.

Both report paths remain manually triggered and never write to the source
database. The interactive graph does not persist rendered reports. The bulk
worker stores temporary private artifacts for seven days solely to support
resume and export. An operator may send a completed interactive batch through
the approved default or configured logical destination only after passing the
explicit sensitive-delivery confirmation. Bulk Slack delivery is not
implemented. Delivery remains outside generation so retries cannot duplicate
messages. Slack setup is documented in `docs/slack-outbound-messaging.md`.

## Frontend execution boundary

The frontend no longer starts the interactive Weekly Reporter graph from Chat
or the agent page. Normal Chat owns one cancellable request, while Weekly
Reporter jobs run only through the independently scalable durable bulk worker.
Both services may still share an inference endpoint, so bulk worker concurrency
must be benchmarked and interactive capacity reserved when necessary.

## Bulk jobs: operation and recovery

The bulk path targets 10,000 LLM-first reports in two hours, with a healthy
target of ninety minutes. It reuses the source API's opaque cursor and a bulk
page size of one hundred. The interactive compatibility graph remains capped
at twenty-five; one durable job repeatedly advances the cursor until it reaches
its configured maximum or the source has no more eligible wards. PostgreSQL
coordinates idempotent jobs, producer and
finalizer leases, and per-ward `SKIP LOCKED` leases. Report payloads never enter
PostgreSQL or LangGraph state. The private artifact volume holds validated
input snapshots, report JSON, and a terminal ZIP containing:

- `manifest.json`, including counts, safe failures, prompt/model metadata, and
  the `reports.jsonl` checksum;
- `reports.jsonl`, one validated report contract per line;
- `reports/<ward_id>.md`, one guardian-facing Markdown report per ward; and
- `json/<ward_id>.json`, one frontend-ready `template_data` object per ward.

`WardWeeklyReport` retains the existing `markdown` field and also generates
`template_data` with template version `weekly-report-v5`. Its stable keys are
`basic_info`, `weekly_summary`, `living_activity`, `indoor_environment`,
`device_status`, `risk_management`, and `guardian_actions`. The combined
`living_activity` object contains descriptions, one tag, `activity_detection`,
and `remote_control_usage`. Raw numeric values sit beside approved display strings
so a frontend does not need to parse Markdown, units, or percentages. The typed
object is returned in interactive graph results and included in each existing
report JSON artifact and `reports.jsonl` record. PostgreSQL persistence of this
template is intentionally not part of this change. ZIP download additionally
places the same object in `json/<ward_id>.json`; existing Markdown paths and
archive entries remain available.

The v3 display policy distinguishes missing temperature-only, humidity-only,
and combined indoor-environment data. Missing environment metrics display `-`;
missing count-based device metrics display `0`. Their JSON raw values remain
null, so the presentation fallback cannot be mistaken for a measured or
classified value.

The v4 presentation contract renames the indoor-environment and device-status
`summary` keys to `tag` and renders `태그` throughout the Markdown detail
sections. The deterministic stable-week guardian card now outputs template ID
`GUI_GOOD_01` when no CAUTION/RISK action card is selected. A truly empty
guardian-action result keeps its message and exposes the same code as
`template_id` in both JSON and Markdown.

The v5 device-detail contract renders `정보 수신` from the current
`covered_days` value and calculates `전원 확인` as the seven-day selected period
minus that value. These JSON metrics are named `normal_reception_days` and
`power_check_days` and render with day units. The prior source-derived power
pattern count remains available only to the existing status classifier.

An approved forward SQL migration defines
`ansimk.ward_weekly_report` for JSON report persistence. The table has
an identity primary key, a restricted foreign key to `ansimk.resources_ward`,
weekly start/end dates, optional score and status metadata, non-null JSONB
`report_data`, timestamps, and a unique ward/week-start constraint. Interactive
previews remain non-writing. After bulk JSONL and ZIP artifacts are generated,
the finalizer uses the dedicated `WEEKLY_REPORT_STORAGE_DATABASE_DSN` connection
to upsert frontend `template_data`. It sends bounded batches inside one
transaction, uses the inclusive Sunday report date as `week_end_date`, and
updates score, status, JSON, and `updated_at` on a ward/week conflict. A write
failure rolls the operation back and prevents the job from completing.

The default development Compose stack now starts the job database, worker, and
private control API. The API is not published on a host port; the current Vite
development server proxies `/weekly-report-bulk-api` from the Weekly Reporter
UI. This is a trusted-development path, not a production authentication
boundary.

Control API endpoints:

- `GET /health/live` and `GET /health/ready`;
- `GET /v1/weekly-report/bulk/runtime`;
- `POST /v1/weekly-report/bulk/jobs`;
- `GET /v1/weekly-report/bulk/jobs` and
  `GET /v1/weekly-report/bulk/jobs/{job_id}`;
- `POST /v1/weekly-report/bulk/jobs/{job_id}/cancel`; and
- `GET /v1/weekly-report/bulk/jobs/{job_id}/export`.

Start the complete development stack with:

```bash
cd /home/nextor-ai-02/nextor_ai/ax-project/nexgent
sudo docker compose up --build -d
sudo docker compose logs -f weekly-report-worker weekly-report-bulk-api
```

Open `/agents/1`, approve the live private-model run, and start with 100–1,000
reports before attempting 10,000. The UI polls
content-free status, shows discovered/queued/running/completed/fallback/failed
counts, observed reports per second, projected finish, recent durable jobs,
in-flight cancellation, and the terminal ZIP download. Cancel and stop-and-refresh
persist a cancellation request; page refresh and navigation send the same
request with browser keepalive. The worker cancels active model awaits and
marks every pending or leased item cancelled, while preserving reports that
completed before the stop request.

The same CLI can run on an operator host configured with
`WEEKLY_REPORT_JOB_DATABASE_DSN`, `WEEKLY_REPORT_ARTIFACT_ROOT`, source, and
model settings:

```bash
uv run python -m apps.workers.weekly_report submit \
  --week-start 2026-08-17 --idempotency-key weekly-2026-08-17
uv run python -m apps.workers.weekly_report status <job-id>
uv run python -m apps.workers.weekly_report run <job-id> --concurrency 32
uv run python -m apps.workers.weekly_report export <job-id> ./weekly-reports.zip
uv run python -m apps.workers.weekly_report cancel <job-id>
uv run python -m apps.workers.weekly_report cleanup
uv run python -m apps.workers.weekly_report capacity \
  --reports 1000 --elapsed-seconds 600
```

Multiple `serve` containers may share one PostgreSQL database and artifact
volume. Each process admits up to `WEEKLY_REPORT_ACTIVE_JOB_LIMIT` distinct jobs
(four by default), oldest first, so a second submitted job starts without
waiting for the first job to finish. All jobs in that process share the single
`WEEKLY_REPORT_WORKER_CONCURRENCY` item semaphore; four active jobs therefore do
not turn the default thirty-two report/model-call ceiling into one hundred
twenty-eight. Expired producer, item, and finalizer leases are reclaimed.
The runner also terminalizes producer, consumer, and finalizer exceptions so a
failed oldest job cannot remain active and block every later job. Individual
model calls use `WEEKLY_REPORT_ITEM_TIMEOUT_SECONDS` (default 60 seconds); a
timeout produces the normal grounded template fallback for that ward while the
batch continues. The worker catches terminal job failures and returns to its
poll loop. Export responses send the verified ZIP in bounded chunks.
The response advertises the verified artifact's actual byte size; initializing
the stream with an empty response must never leave `Content-Length: 0`, because
browsers may then save a zero-byte download even when the streamed body exists.
Completed items are immutable and idempotent; a process restart continues from
the last committed source cursor. Cancellation stops discovery, marks unstarted
or leased items cancelled, and still produces a manifest for completed work.

Use a representative model-backed load run to measure end-to-end reports per
second. The release evaluator requires at least 1.389 reports/second for the
two-hour SLA and 1.852 reports/second for ninety-minute headroom. Raise bounded
worker concurrency until the source or inference service saturates. If the
healthy gate still fails, add private OpenAI-compatible/vLLM replicas behind a
load-balanced endpoint; do not compensate with unbounded tasks or Python
threads. Keep vLLM structured output and prefix caching enabled only after the
deployed model/version passes the narrative quality evaluation.

The configured worker concurrency (32 by default) is a process-wide
application-side upper bound across active jobs, not a guarantee of 32
simultaneous GPU sequences. The inference server still owns continuous batching
and admission. When bulk and Chat share one model endpoint, a load run can
increase Chat latency; production must reserve interactive inference capacity
or use a separate bulk endpoint. The UI requires explicit confirmation and
displays this limitation before submission.

## Verification gates

- Contract tests cover strict request/response validation and FastAPI behavior.
- Unit tests cover weighted and linear averages, daily-extrema environment
  counts, classification precedence, and exact feedback; risk-score rounding
  and band boundaries; device-reception overlap, precedence, and exact copy; conditional
  deterministic guardian-guide copy, semantic mapping, priority, cap, and rendering;
  report-topic exclusion and section numbering, warm summary suggestions, prior deltas,
  fact priority, opaque cursors, model retry,
  forbidden language, fallback, and progress-event redaction. Slack unit tests
  cover destination authorization, thread replies,
  blocks, rate limits, timeout, provider failures, redaction, and the weekly
  delivery approval gate without contacting Slack.
- Evaluations require sorted batches, Korean Markdown structure, identity,
  numeric grounding, narrative safety, fallback disclosure, and explicit bulk
  two-hour/ninety-minute capacity projections.
- Bulk unit and contract tests cover idempotent submission, leased claims,
  atomic private artifacts, manifest/JSONL/Markdown/per-ward JSON export, safe
  partial failure, cancellation, recent-job ordering, private control API validation,
  checksum-verified download, non-zero response length, and lease recovery. A PostgreSQL-backed
  integration run and a representative 10,000-report model benchmark remain
  deployment release gates.
- Deployment checks require Ruff, pytest, LangGraph validation, Compose config,
  and a live readiness check with operator-supplied secrets.


## Database recovery — 2026-09-08

Completed bulk artifacts can be recovered into the report table using the
[operator recovery command](weekly-report-database-recovery.md). It verifies
terminal job state, expected count, checksums, ward identity, and reporting week
before using the existing transactional upsert; it does not regenerate reports.

## Explicit insert timestamps (2026-09-08)

Production recovery identified `created_at` NOT NULL failures for all 6,437
reports. The writer now supplies `NOW()` for both `created_at` and `updated_at`
on INSERT, without depending on table defaults. Conflicting ward/week updates
preserve `created_at` and refresh `updated_at`. This applies to regular bulk
finalization and recovery, and requires rebuilding the worker image. No table
alteration or report regeneration is required. Retry recovery with `--write`
after rebuilding; `--skip-not-null` remains optional for other rejected rows.

## Production database delivery (2026-09-11)

The production-only sync overlay extends local report storage with an atomic
outbox and runs an independent delivery worker through an SSH forwarder. The
writer queues immutable report payloads only with explicit production flags;
UI ZIP-only requests never enqueue. Production inserts use the ward/week key,
accept identical content, and block different content without replacing it.
Missing production wards are terminal skips with ward/week output, separate
status counts, and no automatic retry or delivered timestamp. Explicit retry
revalidates them. Apply local migration `003_weekly_report_sync_skipped.sql`
before deploying the updated sync worker; existing blocked rows are retained.
The scheduler's shared migration script also skips and counts missing target
wards. Source roster generation and local storage completeness are unchanged.
Local acknowledgements follow target commit; leases and bounded retries recover
interruptions. Per-report delivery status is separate from bulk generation.
See [production delivery](weekly-report-production-sync.md) for the local schema
migration, verified identity/TLS prerequisites, commands, tests, and activation.

Sync `check` and `dry-run` verify database/schema readiness without writes,
including when no deliveries exist. Missing outbox columns, target tables, or
the required immediate ward/week unique index, or the outbox skipped-status
migration fail the check.


Operator historical migration is available through
[`playground/weekly-reporter/migrate.sh`](../playground/weekly-reporter/README.md).
It previews by default and explicitly updates all matching ward/week reports
with `--write`, preserving production `created_at` and refreshing `updated_at`
even for identical content, independently of conservative outbox delivery. Live migration
is pending credentials and connection verification.

## Scheduled migration after local storage (2026-09-13)

The fixed Monday 04:00 Asia/Seoul cron now runs the scheduler pipeline. It
submits the previous completed week, polls until the bulk finalizer confirms
committed local storage (`completed` with every discovered ward reported), and executes
`playground/weekly-reporter/migrate.sh --write --week-start <reporting Monday>`.
Failed/partial/cancelled generation does not migrate. Continuation batches are
completed before migration. A policy-versioned success receipt prevents
repeat migration; failure leaves generation and local storage intact. The
production Compose file directly supplies runtime credential mounts and
durable state for the scheduler; no additional migration overlay is needed. See [deployment and recovery](../apps/weekly_report_scheduler/README.md).

Validation: 38 focused scheduler, migration, and deployment tests pass. Changed
Python files pass Ruff; both Compose configurations, LangGraph configuration,
the weekly-reporter skill validator, and diff whitespace checks pass. The full
suite stalls in an unrelated async test and did not complete; whole-tree Ruff
has two existing import/export ordering violations outside this change. The
scheduler image has not been built or deployed, and no live migration was run.


## Saved guardian template ID migration (2026-10-19)

[The operator script](../playground/migrate-guardian-template-ids/README.md)
reuses the current guardian selection function to correct legacy item IDs in
local archive and live reports independently. Activity is recalculated from
saved totals; environment/device use saved assessed status/tag because the
rendered JSON omits required daily classification inputs. Matching card meaning
and eligible conditions determine the new ID, not an old-ID prefix rewrite.
No-data nulls, already-GUI IDs, parent IDs, text, and metrics are preserved.
A read-only preview, flushed original/proposed JSON backups, target-local atomic
updates, and conflict checks support review and idempotent recovery. The normal
report generation policy is unchanged.
