# AX768 desktop response contract

Date: 2026-11-26 (Asia/Seoul)

## Behavior and ownership

`backend/app/ax768_dispatch.py` formats every accepted `/api/ax768/runs`
workflow outcome after the selected handler validates its receipts. The shared
envelope includes `api_version: "1"`, a nonempty execution `id`, `workflow_id`,
`status`, `ok`, `verified`, `issues`, `sms`, and identical `response` and
`kakao-reply` strings. Replies are nonempty, contain no disallowed control
characters, and are limited to 2,000 characters.

Only completed, receipt-validated outcomes receive `ok: true`,
`verified: true`, and `issues: []`. Other outcomes receive false flags and at
least one issue containing `code`, `stage`, `message`, and `next_action`.
Unknown save receipts produce `SAVE_UNVERIFIED` at the affected stage. Valid
partial receipts remain available; the formatter does not invent evidence for
an upstream result that failed validation. Device responses retain `signal`,
`as_lookup`, `as_update`, and `member_note` whenever validated evidence exists.

All dispatcher paths, including early Kakao clarification returns, pass through
the formatter. Handler HTTP 409 becomes a blocked workflow result; 502/503/504
become failed results with a Korean instruction to inspect storage before
resubmitting. These outcomes use HTTP 200 so the desktop reaches its result
parser. Authentication, CSRF, and malformed-request errors keep their existing
HTTP error status. No execution retry is added. Workflow-specific endpoints
retain their existing behavior.

New-installation `kakao-reply` is now ready-to-send text. The former ordered
presentation list is retained as `reply_items`; installation failure text
includes the stopping issue summary. Existing validated installation and
guardian-addition SMS instructions remain available on success; other outcomes
receive the canonical empty SMS instruction. Legacy numbered cases receive
`workflow_id: "ax768_case"` and retain their case evidence. A legacy no-match
or disconnected result is no longer labeled completed in the unified envelope.

## Acceptance checks

Validation on 2026-11-26: all 403 AX768 backend tests passed, including 42
desktop-parser parity cases. The suite ran against an isolated copy before
the tested files were applied to the backend, with concurrent-edit checks.

Backend tests exercise the real FastAPI route, authentication/CSRF boundary,
dispatch logic, and receipt validators against simulated Agent Server HTTP
responses. `backend/tests/test_ax768_desktop_contract.py` passes the resulting
HTTP JSON bodies into the unchanged desktop `parse_unified_result()` in a
separate process, avoiding the two projects' conflicting `app` import names.
The sibling desktop checkout is auto-discovered; `AX768_DESKTOP_ROOT` can select
another checkout. Parser tests explicitly skip when that checkout is absent.

Coverage includes power/location completion and verified AS skips, disconnected
signals, missing targets, uncertain member saves, malformed receipts, timeouts,
stale graph versions, unique clarification IDs, all Kakao workflow completions,
installation success/failure/SMS cases, guardian additions, whitespace-only
issues, bounded replies, and legacy case outcomes. No live sheets, member
records, SMS, or KakaoTalk messages are modified by these tests.

From `nexgent/backend`:

```bash
AX768_DESKTOP_ROOT=../../software/kakao-capture-agent \
  .venv/bin/python -m pytest -q tests/test_ax768*.py
```

## Activation and recovery

The development Compose service bind-mounts `backend/` at `/app` and runs
Uvicorn with source reload. Applying this source change should activate it
without rebuilding Agent Server. If reload is unavailable, run from `nexgent/`:

```bash
sudo docker compose restart backend
curl --fail http://127.0.0.1:8000/health
```

The tested source files are applied. Docker access in this session is denied
and `sudo -n` requires interactive authentication. The user elected to handle
deployment later. The health endpoint was reachable before applying the patch,
but a healthy process alone does not prove that it loaded the new formatter.
Authenticated live response verification and explicit container restart remain
pending; automatic source reload was not independently verified.

After activation, use an administrator session to POST a harmless ambiguous
message such as `{"message":"안녕하세요"}` with the normal Origin and CSRF
headers. Expect `needs_confirmation`, false flags, a unique ID, one structured
issue, empty SMS instructions, and identical reply strings. Parse that actual
response with the desktop parser. Verify the next authorized power workflow
the same way, without repeating a real write merely to test deployment.

For rollback, restore only this change to the dispatcher and restart the backend;
preserve other work in the checkout. No database migration or graph deployment
is required. Never automatically rerun a timed-out workflow: its writes may
have continued after the response was lost.
