# Kakao Current API Response Delivery

Date: 2026-11-26

## Behavior

VoyagerI replies to each newly received request using the API response returned
during that execution. Identical messages received as separate jobs each make
their own API call. Unified and device processors retain API receipts and reply
text for history. They skip previously claimed API operations when a job resumes,
and log the reason locally. A connection or response-validation failure produces
an activity message.

The dedicated device-action button forwards its current API response, including
successful results. The client preserves whitespace and responses up to the
2,000-character composer limit. Multiple current responses are joined with blank
lines. Oversized replies require review.

Installation and guardian-addition workflows use the API's `response` text and
append the observed SMS outcome. They preserve the existing recipient checks,
test routing, sandbox handling and protection against repeating SMS operations.
When SMS is skipped, they return the API response. A previously claimed SMS
operation adds an outcome-verification notice to the current API response.

An already processed saved image shows a local notice. An interrupted image with
an existing API attempt requires review. The software never uses the retained
response as the result of a fresh image test.

## Implementation

Changes are in the sibling `software/kakao-capture-agent` project, principally
`app/automation/unified_workflow.py`, `device_workflow.py`, `installation_sms.py`,
`saved_image_workflow.py`, and `app/api/operations_client.py`. Atomic journal
claims still prevent concurrent or resumed jobs from repeating external writes.
The reply sent to KakaoTalk comes from the in-memory result of the current call.
Stored messages are not a delivery source.

The resume decision intentionally skips a previously attempted job, including
an interruption after the API completed but before chat delivery. The operator
can inspect the operation history and submit a new request after checking its
result. New incoming messages have separate job identities.

## Validation and operation

The full desktop suite passed with 694 tests passing and 27 skipped in an isolated
copy of the software. Tests use simulated HTTP endpoints and desktop input.
Coverage includes two identical new power requests receiving different current
API responses, resumed jobs, API failures, exact response text, SMS additions,
and saved-image reuse. The final interrupted-image retry refinement passed all
30 image tests. Lint checks passed for the changed Python files.

Run from `software/kakao-capture-agent` with the existing environment.

```bash
uv run python -m pytest -q
```

The installed Windows executable still requires a rebuild. Native KakaoTalk
delivery and authenticated live workflow execution remain unverified. On the
Windows test machine, start the updated source with the existing settings.

```powershell
uv run python -m app.main
```

Send the same power request as two new incoming bubbles and compare each chat
reply with its corresponding API response. Restart with an already attempted
queued job and confirm the activity notice. For installation and guardian
addition, verify that the current API text precedes the actual SMS outcome.
