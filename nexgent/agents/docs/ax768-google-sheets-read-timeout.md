# AX768 Google Sheets read timeout

Date: 2026-11-30

A live read-only replacement test reproduced an AS `values:batchGet`
`httpx.ReadTimeout` after 20.02 seconds. The workflow stopped during preflight,
before business writes. A previous read-only run succeeded, so the problem is
intermittent rather than a deterministic serial or subscriber mismatch.

## Behavior

The shared Google Sheets adapter gives GET requests at least 60 seconds of
read inactivity time when the caller's finite read timeout is shorter. This
covers metadata, roster/AS values and readback calls across sheet workflows.
It copies the client timeout so connect, pool and write limits, unrelated API
requests and the shared client's settings are preserved. Longer or disabled
client read limits and explicit request-level overrides are honored.

POST/PUT mutations retain the caller's timeout and are not retried. No retries
are introduced for reads either. Existing outer workflow deadlines remain in
force, including replacement's 480-second limit. This change requires no desktop
EXE update, credentials, API/schema or graph-version changes. A slow read can
still time out after the larger budget.

## Validation and activation

The focused adapter, bounded sheet-read, replacement, AS-update and new-installation
regression suite passed. New tests cover the 60-second GET budget, unchanged
mutation/other-service limits, preserved longer/disabled client timeouts and
explicit per-request overrides. Ruff and diff whitespace checks passed. The first
restricted-sandbox run stalled in a LangGraph test; the same suite passed outside
that sandbox with tracing disabled and a 120-second process limit.

```sh
PYTHONDONTWRITEBYTECODE=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
  timeout 120 .venv/bin/python -m pytest -q -p no:cacheprovider \
  tests/unit/test_ax768_sheets_timeout.py tests/unit/test_ax768.py \
  tests/unit/test_ax768_information_sheet_reads.py \
  tests/unit/test_ax768_device_replacement.py tests/unit/test_ax768_as_update.py \
  tests/unit/test_ax768_new_installation.py
```

The updated source passed the exact reported replacement request's live preflight
and stopped at the first inventory write, blocked by the test's HTTP guard.
All 45 observed Google GETs carried a 60-second read timeout. Four AS reads
succeeded in 0.34–0.52 seconds in that run; this verifies configuration and current
preflight, not guaranteed recovery from every slow response. No business records
were changed.

The production Agent Server packages this adapter into its image; changing the host source does not update the running service. Docker
access is denied to this account, and sudo requires interactive authentication.
An administrator must activate the tested source from the nexgent directory:

```sh
sudo docker compose -f compose.yaml up -d --build --no-deps agent-server
sudo docker compose -f compose.yaml exec -T agent-server .venv/bin/python -c \
  'from ax_integrations.google_sheets import MIN_READ_TIMEOUT_SECONDS; print(MIN_READ_TIMEOUT_SECONDS)'
```

The verification command must print `60.0`. Do not execute a real device swap
as an activation test; use the write-blocked read-only harness.
