# AX768 LLM address typo correction

Date: 2026-11-26

## Stable routing for loss address checks (2026-11-27)

The reported `기기분실/이은경/헌릉로8길58` and
`기기분실/이은경/현릉로8길58` exposed a routing gap: generic address comparison
could return `uncertain` before the name-grounded typo reviewer ran. A generic
`match` could instead accept a changed road spelling without correction evidence.
A same-name row on another road could also interrupt a search containing an
ordinary exact match. These paths depended on an unnecessary model judgment.

The shared address facts now include the normalized road name, including numbered
road segments. Different road spellings are excluded from ordinary equivalence
deterministically; if no ordinary match exists, the existing LLM typo reviewer
chooses among actual name-matched roster addresses. Formatting-only differences
retain their deterministic match path. No road-name substitutions or subscriber
IDs are hardcoded. Numeric/unit/region conflicts, ambiguous candidates, failed
reads and invalid or uncertain typo-review results still cannot authorize writes.

The chosen stored address remains the downstream AS/master reference. This change
does not retry mutations, alter receipt dates or guarantee completion when another
stage fails. It removes one reproducible source of address-path variability; the
reported failed live execution was not supplied for an exact trace comparison.

Regression cases vary the generic model's verdict among match/different/uncertain,
repeat both loss spellings three times, verify one master update, and include an
exact match alongside a same-name row on a different road. Rebuild Agent Server to
activate the correction; no deployment or live business writes ran in this fix.

Validation: all **986 AX768 unit tests** passed, including loss replay and the
shared-guardian collection policy; targeted lint/format checks passed. Fresh
read-only roster queries resolved both reported spellings to 울진 row 4015,
`헌릉로 8길58`. Repeated full scans then encountered Google Sheets HTTP 429,
so further live sheet reads stopped. This independent quota failure remains
possible and must not be diagnosed as an address mismatch.

Using that live-read snapshot, three rounds per spelling consistently chose the
same stored address; typo decisions used the configured private LAN LLM and
exact spelling required no model inference. Evidence is in
`playground/tmp/address-typo-live-result.json` and
`playground/tmp/loss-address-stability-result.json`. These are lookup/model
checks, not six completed live loss workflows. The initial automatic approval
rejection was resolved after verifying the configured model is the existing
private LAN service; no subscriber data was sent to a new external destination.

## All subscriber-address workflows (2026-11-27)

This update supersedes the original device-adjustment-only scope below. The same
configured LLM now reviews road-name typos after ordinary same-name address
matching fails in collection, loss, replacement, installation confirmation,
information updates, guardian addition/modification and new installation.
Location adjustment and power connection retain their existing review path.
Standalone named sheet searches, subscriber signal checks and member-note
updates also use the grounded reviewer. Fault confirmation identifies a serial
and has no subscriber-address input to correct.

The shared operational roster lookup finishes all regional reads before review,
prefers any ordinary match, and submits only the already name-matched records.
It checks the chosen row again after model review and passes the stored address
to downstream AS/master checks. Duplicate matching rows, multiple approved
addresses, uncertainty, read errors and changed records block before writes.
Information-update lookup preserves its existing phone constraint and checks the
selected name/address/phone snapshot before writing. Its new correction fallback
also considers all regions and requires one row. Legacy signal/named searches
continue checking other regions after a corrected hit before using it.

New installation can correct a consent road spelling against a uniquely matched
existing roster row. It keeps the consent's region and unit details, preserves
the stored roster address, and uses the reviewed street for master registration.
An absent reference record does not authorize the model to invent an address.
Explicit address-change requests still retain their requested new destination;
this correction resolves subscriber identity, not intended edits. Name-only,
address-only and serial-only inputs do not authorize speculative address repair.

The existing numeric/unit/explicit-area eligibility filter, bounded model call,
identity gates and write readbacks remain. Raw input messages are unchanged.
Operational graph results expose `address_correction` with `original`,
`corrected` and `reason`; the backend validates and preserves these fields for
the existing desktop API response log. The earlier location/power workflow keeps
its existing `notices`. No desktop code, credentials or graph versions change.

Validation: **949 AX768 unit tests** and **282 backend contract/dispatch tests**
passed. New workflow regressions cover all three regional roster layouts, the
reported Kakao loss message, downstream canonical-address use, ordinary-match
priority, cross-region ambiguity, changed rows, number/name conflicts, guardian
updates, new-installation registration, standalone lookup/note/signal paths and
API evidence validation. Business records are mocked in those tests.

A live read-only run of the configured LLM resolved
`기기분실/이은경/현릉로8길58` to `헌릉로 8길58`, 울진 roster row 4015,
with the reason `현릉로 → 헌릉로 (유사 발음 및 표기 오류)`. The correctly spelled
request found the same row without correction. No live business writes ran.
Evidence: `playground/tmp/address-typo-live-result.json`.

Activation requires rebuilding Agent Server and loading the updated backend
source/image. The development backend uses a source mount; Agent Server copies
source into its image and runs without reload. No deployment was performed in
this change. The previously documented rebuild command below still applies.

## Behavior

The device adjustment / power-connection graph now opts into model-assisted road-name
correction after ordinary address comparison finds no match. This uses the existing
configured OpenAI-compatible model; it does not train weights or change the model.
The desktop keeps forwarding the user's original command.

The shared lookup scans real roster rows for the exact subscriber name. The correction
reviewer sees only those stored address candidates, the input name/address and region.
For example, `이은경/현릉로8길58/전원연결` can resolve to the existing
`헌릉로8길58` roster address. The model returns a structured typo/different/uncertain
verdict and a short evidence explanation for each candidate. It cannot invent a new
address. Being the only same-name record is explicitly insufficient to approve a typo.

Ordinary matching retains priority. Correction is opt-in and limited to the device
workflow's explicit name/address roster lookup; name-only requests, AS lookup, general
address equivalence and other workflows retain their existing behavior. This avoids
combining speculative name and address corrections in one identity decision.

## Verification and handoff

The deterministic candidate filter requires road-address structure, the same building
number and subnumber, identical numbered-road digits and unit detail, compatible
explicit administrative areas, and no conflicting building label. It leaves assessment
of spelling, pronunciation and OCR errors to the LLM. Parcel addresses, number changes
and missing/conflicting unit detail are not automatically corrected.

One call reviews at most 12 distinct candidates, each at most 1,000 characters, with a
15-second model timeout inside an 18-second deadline, one attempt, and no tools. Empty,
malformed, truncated, uncertain, or multiply approved results cannot authorize a write.
Provider failure does not trigger a speculative correction or a workflow replay.

An approved candidate must pass the existing exact name/address row readback. A corrected
hit is treated as a reviewed match, so the graph checks all remaining regional rosters
before proceeding. A second matching roster or a later lookup error stops the workflow
before signal checks and dependent writes. Repeated identical addresses within one roster
retain the existing latest-row policy.

After a unique correction, `parsed.address` becomes the verified stored address for AS
lookup. The member-note stage already uses the roster's stored address. The source
`message` is preserved. API `notices` records the original address, corrected address and
model explanation. Existing signal, write and readback checks remain in force. No API
schema, graph version, desktop release or credential changes are required.

## Validation

- Focused correction, comparison, graph, road-address and member-note regressions:
  **159 passed**. Tests cover exact-name candidate isolation, readback drift, incompatible
  numbers/units/regions, invalid model output, ambiguity across regions, later roster
  errors, corrected AS/member handoff and original-message preservation.
- Live configured model accepted `현릉로 8길 58` -> `헌릉로 8길58` and explained the
  similar pronunciation/spelling. It rejected an unrelated `가상로` candidate and a
  changed house number. These checks made no business-record writes.
- A two-lookalike live case (`헌릉로` and `한릉로`) selected only `헌릉로`; therefore
  multiple candidates do not automatically mean ambiguity. Ambiguity is when the model
  approves multiple candidates or returns uncertainty, or regional lookup finds another
  matching identity. Mocked regressions verify those stop paths. LLM judgments remain
  probabilistic and are not proof that every similar road name is a typo.
- Broader AX768 unit regressions: **846 passed** (33.94 seconds).
- Ruff checks and changed-file whitespace checks passed.
- Initial restricted-sandbox tests stalled during graph execution; interrupted that run
  and reran the focused suite successfully outside the sandbox.

## Activation and remaining live verification

The dev Agent Server image copies source and runs with `--no-reload`; editing the source
alone does not activate this behavior. Docker socket access is denied to this execution
account, so no container rebuild/restart or updated deployed end-to-end test was performed.
From a Docker-authorized terminal:

```bash
cd /home/nextor-ai-02/nextor_ai/ax-project/nexgent
docker compose up -d --build --no-deps agent-server
docker compose ps agent-server
```

After the service is healthy, test through the existing authenticated AX768 workbench or
desktop API client with the exact request:

```json
{"workflow_id":"device_adjustment_power","message":"이은경/현릉로8길58/전원연결","confirmed_name":null}
```

This executes the real workflow and can update the subscriber's records. Verify the
correction in `notices`, canonical `parsed.address`, regional lookup receipts and normal
signal/AS/member receipts. A correction does not guarantee a connected device or overall
success. An earlier generic roster `failed` outcome was not diagnosed by this change;
lookups and address mismatches remain separate failure categories.

Reproduce automated checks from `nexgent/agents`:

```bash
.venv/bin/python -m pytest -p no:cacheprovider --disable-warnings tests/unit/test_ax768*.py
```
