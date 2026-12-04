# AX768 기기회수 and service termination

Date: 2026-11-23

## Collection continues when the AS sheet is unavailable (2026-12-01)

[Update log row 33](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit?gid=582873932#gid=582873932&range=A33:J33)
reported `기기회수/철회요청/김리자/오리로 1025번길5` stopping during an AS
request. Read-only checks found the 광명 roster row and inventory installation
still active, with no matching collection AS row. The prior graph read the AS
sheet before any roster or device write, so even a transient AS read failure
blocked service termination.

The graph now verifies and applies the roster, inventory and Master operations
first. It then finds and updates matching AS cases. An AS read failure leaves
the three completed stages verified and marks AS `blocked`; an uncertain AS
write marks AS `unknown`. Neither is reported as full success, and AS writes
are never retried automatically. The Kakao and direct API receipt order is
roster → inventory → Master → AS, and the frontend shows the same order. A
Master or earlier-stage failure still prevents later writes. No customer record
was changed during this correction; the live request must be run after the
Agent Server, backend and frontend versions are activated.

The AX768 workbench accepts an explicit **기기회수** selection. The operator enters
the Kakao sender and the collection message, reviews any text recognized locally
from screenshots, and marks a fault-related return. The selected workflow uses the
five workbooks linked by the [기기회수 scenario](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit#gid=105845079).
Those include the scenario’s test rosters. The master actions follow the operator’s
clarification to uninstall the installed device and unlink the matched guardian.
Delete that guardian only when no subscribers remain linked, as clarified below.

## Formula identity readback (2026-11-30)

The reported `기기회수/철회요청/남금자/울진군 북면 고목1길 163-33`
request reached roster saving and then failed the displayed-value identity
comparison. Read-only inspection found the collection status, receipt date and
note already present at row 1064. Its Z/AA formulas depend on collection status.
The original before/after values were unavailable, so the exact changed cell
is unconfirmed; a simulated post-save formula change reproduces the error.

Collection now snapshots formula text for roster S/N and IMEI cells, including
울진's active AJ/AK replacement cells. Pre-write checks remain exact and also
reject changed formulas. After saving, formula results can be reread three times
after waits of 0.5, 1 and 2 seconds. These are reads only: the mutation is never
retried. Each read checks the formula text and all other identity cells again.
Names, addresses, installation/loss statuses and static device cells stay strict.

Formula device results must retain their original verified value or match the
independently resolved device. Numeric serial padding is normalized; verified
abbreviated roster serials may also populate with the inventory's full serial.
A previously blank lookup can stay blank under the existing master-fallback
policy, or populate with the resolved serial/inventory IMEI. A previously
nonblank lookup cannot become permanently blank. Old device columns on a
replacement row remain tied to their original device. Formulas are never replaced
with literals. Persistent conflicts or recalculation errors stop downstream writes.

Failures now name the affected cell addresses without exposing their contents.
Post-save failures retain `unknown` receipts and the existing instruction to
inspect the saved records before rerunning. This does not add automatic recovery
for already partially completed collections.

Regression tests cover the reported command, blank master-fallback formulas,
temporary blanks/errors, serial padding and abbreviated serials, IMEI population,
active replacement formulas, persistent device conflicts, formula edits, and
concurrent changes to stable identity cells. They assert bounded reads, one roster
write and no downstream mutations after a verification failure. All business
records are mocked. Run from `nexgent/agents`:

```sh
.venv/bin/python -m pytest tests/unit/test_ax768_collection_formula_identity.py tests/unit/test_ax768_device_collection.py tests/unit/test_ax768_collection_roster.py tests/unit/test_ax768_collection_master_serial.py tests/unit/test_ax768_collection_guardians.py
```

Validation: 409 tests passed across collection, replacement, loss, new
installation and graph registration. Targeted Ruff lint/format checks passed.
The broad run stalled in the sandbox's previously documented async/thread path;
the same suite completed outside the sandbox in 5.31 seconds.

Rebuild/redeploy Agent Server using the activation command below to load this
change. Backend/desktop APIs and graph versions are unchanged. This correction
does not itself deploy the server or rerun the live collection.

## Manual No. 6 commands (2026-11-26)

The action, reason and subscriber identifiers can appear in any order, separated
by slashes. Reasons are 사망, 철회 요청, 장기입원, 장기 외출 and 타지역 이사.
A reason can accompany a name, road address, name and road address, or a
four- or eight-digit serial. The original name-and-address form also works.

For example, `기기회수/사망/김천희/경기 광명시 광명로927번길` identified one
광명 roster row and its installed device during a read-only test. A road without
a building number selects candidates on that whole road. Multiple matching rows
require more identifying information. S/N-only lookup additionally requires a
unique regional inventory record, its installed subscriber and a matching roster
IMEI. Collection still verifies the master subscriber, installed device and
guardian before writes. The master visit note includes the specified manual reason.

The unified Kakao route checks the graph's `collection_command_version=2`
capability and supplies the original Kakao sender as manager. Run
`pytest tests/unit/test_ax768_device_collection.py` for the workflow regressions.
Deploy the updated Agent Server, API and Kakao desktop client to enable all forms.
[Manual No. 6](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit#gid=1828879787)

## Automatic Kakao requests

`기기회수/가입자명/도로명 주소` starts an ordinary collection through the unified API.
The sender supplies the manager identity. A message without a reported fault
uses the ordinary inventory disposition. The API passes `kakao_version=1` and renders the roster, inventory, master and AS outcomes from their
receipts. It reports an AS pass after the search finds no matching collection
case. [Kakao worksheet, row 18](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit#gid=1919001&range=B18:K18)

## Inventory correction (2026-11-27)

The scenario's H18 collection instructions do not require a `기기고장` column.
The graph accepts the existing boolean `faulty` request field for compatibility,
but that field no longer adds a fault-column lookup or write to collection.
For all three regions, the inventory plan copies the existing E (설치자) value
to 보유자, clears E–K, prepends the collection note in L and records the processing
date. The request sender is not a substitute for the existing installer.
Blank installer names and formulas in cleared cells block before writes. E is
included in the identity recheck to reject a concurrent manager change.

Live header reads on 2026-11-27 confirmed these destinations:

| Inventory tab | 보유자 | 확인일 / 확인일자 |
| --- | --- | --- |
| 울진기기 1차 | N | P |
| 영덕기기 1차 | O | P |
| 광명기기 1차 | N | O |

These verified mappings remain authoritative for writes: the scenario's generic
N/O coordinates differ from the current 울진 and 영덕 headers. Existing fault
records are preserved. This correction is limited to inventory collection;
roster, AS and master policies and the version-1 input/receipt schema are unchanged.
The prior partial-run reconciliation limitation still applies; clearing E–K does
not make service termination automatically replayable.

Validation: 70 collection tests, 23 loss tests and 49 replacement tests passed.
The collection suite includes the reported 광명 Kakao payload with `faulty=true`
and no fault header, all-region clearing and installer transfer, preservation of
existing fault records, missing/formula installer rejection and concurrent E-cell
change detection. Ruff lint and formatting checks passed for the changed Python
files. The loss suite stalled at the async thread boundary in the sandbox and
passed outside it. All business records and writes in these tests are mocked.
Live inspection read only header cells; no operational records were changed.
Rebuild/redeploy Agent Server using the activation steps below to load the fix.

## Empty guardian handling (2026-11-27)

The worksheet does not require exactly one guardian as a prerequisite for
collection. When the master detail returns `guardians: []`, skip all guardian
search, unlink, delete and deletion-readback calls. Device uninstall and subscriber
name/note updates continue with their existing verification. The member receipt
lists only operations performed; it does not claim a guardian was deleted.
Missing/null/non-list guardian data still blocks. The multiple-guardian
restriction described in the original implementation is superseded by the
[November 30 correction](#multiple-guardian-collection-2026-11-30). A guardian
appearing after the empty-list preflight is detected by the master rechecks.

Regression coverage includes completion with no guardian calls, malformed and
multiple-guardian rejection, a newly linked guardian before writes, and the
existing single-guardian/shared-guardian/interrupted-deletion scenarios.
Run `pytest tests/unit/test_ax768_device_collection.py`. Rebuild Agent Server
before live testing; automated tests use in-memory records only.

## Shared guardian handling (2026-11-27)

A guardian linked to other subscribers no longer blocks collection. Verify that
the target subscriber is among the guardian's linked `wards`, uninstall the
target device and remove only that subscriber's guardian link. Read back both
sides of the removed link and confirm that other previously linked subscribers
remain. If any subscribers are still linked, retain the guardian account and
record `다른 가입자와 연결된 보호자 계정 유지 확인` in the member receipt.
Only an explicitly empty post-unlink `wards` list allows guardian deletion.
Subscriber rename and visit-note verification then continue normally.

New links observed after preflight or during unlink also preserve the account.
Missing target links, malformed/duplicate ward IDs, ambiguous guardian identity
and unverified unlink results still stop the operation. The existing API offers
no transaction spanning readback and deletion; concurrent master changes can
still require reconciliation. An uncertain write is not retried automatically.

Acceptance coverage uses in-memory records for shared guardians in all three
regions, links added during collection, failed unlink readback and invalid ward
data, alongside existing single-guardian deletion and no-guardian completion.
Rebuild/redeploy Agent Server to activate this policy; no input or receipt schema,
backend or desktop changes are required. No live collection was run for this fix.

Validation: 190 collection, replacement and subscriber-identity tests passed;
targeted Ruff lint/format and whitespace checks passed. The unrelated
`test_member_note_uncertain_identity_never_writes` stalled in the sandbox during
the initial combined run and was excluded from the completed run. The reported
loss-marked subscriber with a shared guardian is covered by the passing cases.
Subsequent full AX768 validation outside the sandbox passed all 986 tests,
including that previously stalled test and the loss address-routing regressions.

## Master contents (2026-11-27)

The final subscriber name is the resolved roster name plus `_회수완료`.
For example, `김천희_사망(회수예정)` can be selected for the same base name after
the LLM approves the identity and the address/device checks pass, and is saved
as `김천희_회수완료`. Name variants use the shared
[LLM identity reviewer](ax768-subscriber-identity-review.md), not a suffix whitelist.
General notes prepend `YY.MM.DD [현지관리자 방문] 기기회수/사유/S/N`, for example
`26.11.12 [현지관리자 방문] 기기회수/사망/1164`, retaining existing history.
The date and roster serial come from the run, and the reason comes from the
message; the example values are not hardcoded. A missing reason omits that
segment. Original master identity and final name/note readbacks remain mandatory.

## Master serial padding (2026-11-27)

Master device S/N comparison accepts equivalent numeric values of one to eight
digits after zero-padding to eight digits: `2208` equals `00002208`. This rule
applies both during preflight and immediately before uninstall. It does not
accept a different nonzero prefix (`10002208`) or broaden suffix matching.
The selected device ID must still match on recheck. Stored S/N values are not
rewritten. Rebuild Agent Server to activate this correction.

Regression coverage uses the reported collection message with in-memory records,
checks completion for padded/unpadded master serials, rejects different or missing
serials, and blocks a changed device ID or serial before uninstall.
Validation: all 111 collection tests and targeted Ruff checks passed. A live
read-only preflight accepted the reported `2208` / `00002208` pair, then stopped
at the independent guardian linked-subscriber check. No business records changed;
the local correction is not yet deployed.

## Inputs and writes

Both `기기회수/가입자명/도로명 주소/사유` and the scenario’s
`도로명 주소,가입자명님 기기회수 사유` are supported. The reason is optional.
Labeled OCR identity and reason lines can accompany the typed action.
The sender aliases 삼 and 영덕꽃집 resolve to 정춘삼 and 이지헌.

The admin/CSRF endpoint `POST /api/ax768/runs` takes `workflow_id=device_collection`,
`message`, `manager` and a boolean `faulty`. It checks version 1 of the
`ax768_device_collection` graph and validates its four ordered receipts. The
workbench displays partial progress and the last verified master operation.

| Stage | Behavior |
| --- | --- |
| 가입자 명부 | Resolve one name/address across the three linked rosters. For 울진 set AP and prepend AS notes. For 영덕 set AK and prepend AN notes. Both use 대시보드 삭제필요. For 광명 set AB to 회수완료, AE to the Korea processing date and AF to the manager. |
| 디바이스 설치확인 | Resolve the regional inventory by serial. A four-digit roster serial can match the ending of a unique eight-digit inventory serial when the full 15-digit IMEI agrees. Check the installed subscriber if recorded. Preserve E's installer in 보유자, clear E–K for all regions, and write L notes and 확인일/확인일자. No fault-column requirement or write. |
| AS 관리 | Close all matching 기기회수 cases by region, subscriber and address. Write S 처리완료, X Korea date and Y 정보확인완료. Verified absence skips this stage. |
| 마스터페이지 | Resolve one subscriber by name/address and one installed device by serial. For an empty guardian list, skip guardian operations. Otherwise verify every registered guardian by ID/phone and unlink only the target subscriber from each. Preserve each guardian if other subscribers remain; delete only an unlinked guardian with readback. Uninstall the device, add the dated visit/SN note while preserving history, and verify the completed subscriber name and notes. |

The graph resolves the targets before the first write. A missing target guardian
link, ambiguous identity, changed ownership, missing installer
or a formula in a destination cell stops execution. Sheets mutations use
header/identity rechecks, per-book batches and readback. A master write with
uncertain disposition stops downstream operations. The service APIs provide no
transaction spanning the four stages. Inspect the recorded rows and member ID
before retrying a partial run. After an uninstall or unlink, a fresh submission
can require manual reconciliation because the original relationship is gone.

## Verification and development activation

The service account read metadata for all five workbooks. The sample matched one
울진 roster row. Its short serial and IMEI pointed to an inventory row with a
different subscriber, and the sample name returned no master candidate. The
read-only preflight stopped before mutation. Of the three current inventory
headers, only 울진 exposes 기기고장. Collection no longer depends on that column
in any region, including when the request has `faulty=true`.

The collection tests simulate all three regions, both manager aliases, OCR,
AS absence, short S/N verification, conflicting records, fault handling, true
cell clearing, shared guardians and interrupted deletion. The local Agent Server
loaded the graph, served its schema and rejected an invalid request with four
receipts. Chromium verified the enabled picker, submitted payload and displayed
receipts on the LAN workbench using intercepted API calls. Backend contract tests,
frontend tests, the production frontend build and Cargo check passed. Automatic
approval review rejected the npm audit registry request because it would disclose
dependency metadata.

From the agents directory, deploy the graph into the development stack with

```sh
sudo docker compose -f ../compose.yaml up -d --build --no-deps agent-server
```

The frontend and backend use development source mounts. The Agent Server image
contains its own graph files. The host account requires interactive sudo to
rebuild it. Verify the installed graph on the host with

```sh
sudo docker compose -f ../compose.yaml exec -T agent-server .venv/bin/python -c "import json, urllib.request, uuid; u=uuid.uuid5(uuid.UUID('6ba7b821-9dad-11d1-80b4-00c04fd430c8'), 'ax768_device_collection'); print(json.load(urllib.request.urlopen(f'http://127.0.0.1:2024/assistants/{u}/schemas'))['input_schema']['properties']['collection_version'])"
```


## Multiple guardian collection (2026-11-30)

Date: 2026-11-30 (Asia/Seoul)

Collection accepts zero, one or multiple registered guardians. The reported
`기기회수/철회요청/남금자/울진군 북면 고목1길 163-33` was accepted by the
command parser but blocked by the master's single-guardian check. The master
plan now snapshots every guardian ID and phone, validates all guardians before
business writes and processes each link in order. Same-phone accounts are
distinguished by the registered ID rather than rejected because a phone search
returns several accounts. Duplicate IDs and malformed/missing data still stop
processing with a guardian-specific reason.

After uninstalling the matched device, each unlink verifies the exact remaining
guardian set on the subscriber and the target's absence from that guardian's
wards. Existing links to other subscribers must remain. A guardian with remaining
subscribers is retained; deletion requires an empty ward list and deletion
readback by ID. Subscriber rename and notes run only after every guardian is
handled. Order changes alone do not invalidate the snapshot. Added/removed
guardians or changed phone numbers do.

For multiple guardians, receipts record a count and last verified guardian ID
per operation, keeping progress within the API's 20-change limit even for large
lists. An uncertain operation stops further work without automatic replay and
preserves verified progress. Existing single-guardian receipt text is unchanged.
The installed-device identity/serial checks are unchanged; its count error now
refers only to devices instead of incorrectly mentioning guardians.

Validation uses mocked APIs and in-memory sheets: the reported name/address,
status-suffixed master name and padded serial; 2, 3 and 12 guardians; shared and
unshared accounts; same-phone accounts; invalid second guardians; changed/reordered
links; unlink timeouts and incorrect readbacks. All 161 selected collection,
graph-registration and related address regression tests passed; targeted Ruff
lint and formatting checks passed. Commands from `nexgent/agents`:

```sh
.venv/bin/python -m pytest -q tests/unit/test_ax768_collection_guardians.py tests/unit/test_ax768_device_collection.py tests/unit/test_ax768_graph_registration.py
.venv/bin/ruff check workflows/ax768/collection_member.py tests/unit/test_ax768_collection_guardians.py
```

No live collection, guardian unlink/delete or deployment was performed. Agent
Server packages this module in its image and must be rebuilt for activation;
no backend, desktop or graph version change is required. From `nexgent`:

```sh
sudo docker compose -f compose.yaml up -d --build --no-deps agent-server
```

The master APIs have no transaction spanning a guardian readback and deletion;
concurrent changes or partial failures still require checking the saved records
before another real request.


## Master serial fallback (2026-11-30)

Date: 2026-11-30 (Asia/Seoul)

When the uniquely resolved roster row has a blank S/N, collection now uses the
roster's canonical name and address to find one master subscriber and one installed
device. Numeric master serials are normalized to eight digits (`1526` becomes
`00001526`). This also covers an empty active replacement serial in 울진.
Nonblank malformed or conflicting roster S/N values are not silently replaced.
The existing serial-only command matching rules remain unchanged.

The graph supplies a lazy callback to the roster planner, reusing the normal
master preflight for subscriber identity, installed device and all guardians.
The resulting serial selects one regional inventory row. A master IMEI, when
present, must be valid and consistent with an existing roster IMEI; when the
roster IMEI is blank it is used in memory for inventory matching. Original sheet
identity snapshots remain unchanged. **Neither S/N nor IMEI is written back to
the roster.** Existing collection status/note and inventory updates continue.

The same master member and device IDs, serial, available IMEI and guardian list
are rechecked after sheet preflight and before any business write. Ordinary
pre-uninstall and post-write checks still apply. Missing/ambiguous master matches,
missing/multiple installed devices, invalid serials, identity or IMEI conflicts,
and concurrent changes stop processing. Master lookup failures are attributed
to the master stage rather than described as missing command input.

Validation: 168 collection, multi-guardian, graph-registration and new fallback
tests passed. Coverage includes all regions, blank/whitespace serials, the
reported 남영순 address with master S/N `1526`, multi-guardian completion,
missing active replacement data, ambiguous targets, invalid/conflicting device
records and snapshot changes before writes. Targeted Ruff lint passed. Run from
`nexgent/agents`:

```sh
.venv/bin/python -m pytest -q tests/unit/test_ax768_collection_master_serial.py tests/unit/test_ax768_device_collection.py tests/unit/test_ax768_collection_guardians.py tests/unit/test_ax768_graph_registration.py
.venv/bin/ruff check workflows/ax768/collection_sheets.py workflows/ax768/collection_member.py workflows/ax768/device_collection.py tests/unit/test_ax768_collection_master_serial.py
```

Read-only live verification matched 남영순 to master S/N `00001526` and IMEI
`869016079609745`, then passed inventory-row 1527 preflight. At that later check,
roster row 2719 already contained those values, so the live request used its
roster S/N; the blank-roster branch was verified with fixtures. This work did
not write those roster values or execute collection.

No live collection or deployment was performed. The implementation is packaged
in Agent Server; activation requires rebuilding it. No backend/desktop/schema
change is needed. From `nexgent`:

```sh
sudo docker compose -f compose.yaml up -d --build --no-deps agent-server
```


## Missing roster columns and receipt dates (2026-11-30)

Date: 2026-11-30 (Asia/Seoul)

The scenario `[시나리오: 기기회수]`, H17, in
[운영시트 자동화](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit?gid=105845079#gid=105845079)
requires additional collection roster fields. This correction affects roster
policy and receipt-date transport; inventory, AS and master actions retain their
existing rules.

| Region | Always write | Installation count > 3,000 | Installation count <= 3,000 |
| --- | --- | --- | --- |
| 울진 | AF `회수완료`; AR Kakao receipt date; AS prepend note | Clear AD only when it equals `완료` | AP `대시보드 삭제필요` |
| 영덕 | AE `회수완료`; AM Kakao receipt date; AN prepend note | Clear AC only when it equals `완료` | AK `대시보드 삭제필요` |
| 광명 | Existing AB status, AC command reason, AE processing date, AF installer from X, AG note | No count branch | No count branch |

The note uses the processing date and normalized command reason, preserving old
history. The `[현지관리자 방문]` prefix follows H17: included for 영덕 and 울진
at/below 3,000, omitted for 울진 above 3,000. S/N and IMEI remain untouched.

`collection_roster.py` pins the regional `실시간 설치 현황` tab IDs and count
cells: 울진 L34 (gid 1555522140), 영덕 L29 (gid 1741143360). The planner reads
one unformatted numeric cell, rejects missing/invalid counts, and checks the
new destination headers. Before the first write, it rechecks the capacity
branch and row snapshots. A count change within the same branch is allowed;
a change across 3,000 requires a new plan. The count is not rechecked after
clearing the installation flag, since that write can itself reduce the count.

The desktop includes optional `received_date` on collection requests, preserving
the captured date in queued/replayed requests. Both unified Kakao and explicit
collection API routes forward it to the graph. The graph accepts exact ISO
dates no later than Korea today; omitted, null or empty dates default to Korea
today. API Kakao validation applies the same default. Existing callers and graph
versions remain compatible. Historical receipt dates affect only AR/AM; 광명,
inventory, AS and note dates continue to use the processing date.

Validation: 209 agent workflow tests, 307 backend API tests and 200 desktop tests
passed using mocked services/in-memory records. Coverage includes all regional
columns, counts 2,999/3,000/3,001, both boundary transitions before any writes,
unchanged non-complete flags, header/formula guards, historical/invalid/default
dates, master serial fallback, guardian handling, API forwarding and desktop
replay. Targeted agent Ruff lint passed. Commands:

```sh
# nexgent/agents
.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_ax768_collection_roster.py tests/unit/test_ax768_device_collection.py tests/unit/test_ax768_collection_master_serial.py tests/unit/test_ax768_collection_guardians.py tests/unit/test_ax768_graph_registration.py
# nexgent/backend
.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_ax768_kakao_dispatch.py tests/test_ax768_dispatch.py tests/test_ax768_desktop_contract.py
# software/kakao-capture-agent
.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_kakao_commands.py tests/test_unified_response_contract.py
```

Read-only verification confirmed scenario H17, destination headers, and count
cells (울진 2,994; 영덕 3,002 at inspection time). No live collection, spreadsheet
write, master mutation or deployment was performed. The fixture suite does not
replace a post-deployment live acceptance check, which must be separately
authorized because collection changes business records. No real collection
command should be used merely to test deployment.

Activation requires rebuilding Agent Server and loading the updated backend;
update/restart the desktop client to transmit historical capture dates. From
`nexgent`, the container activation command is:

```sh
sudo docker compose -f compose.yaml up -d --build --no-deps agent-server backend
```
