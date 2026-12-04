# AX768 기기교체 with continuing service

## Verified absence of an AS case (2026-12-01)

When the AS search completes and finds no matching 기기교체 case, the graph
records a verified `skipped` AS receipt. This is a completed replacement when
the roster, inventory and Master receipts are also verified. The existing Kakao
reply shows `AS 시트 기재 : 패스`. A failed or uncertain AS read/write still blocks
or fails the workflow and never receives this completion wording.

The backend's 광명 roster validator previously rejected an `updated` receipt
although the current graph writes and verifies AJ/AK. It now accepts that
receipt, so a completed 광명 replacement with no AS case is not converted into
the generic `[자동 확인] 처리 결과 또는 저장 여부를 확인하지 못했습니다` response.

## Requested S/N zero-padding (2026-12-01)

Replacement commands accept one to eight ASCII digits for the new S/N. The
workflow left-pads the supplied number to eight digits before exact inventory
and Master lookup and uses that full value in roster entries, notes and replies.
For example, `93` means `00000093`; `2197` means `00002197`, not an arbitrary
device whose serial ends in `2197`. The backend Kakao dispatcher accepts the
same input lengths. The old device's stored short S/N retains its existing
IMEI-qualified lookup rule. Inputs longer than eight digits or containing
non-digits are rejected before writes.

## 광명 replacement receipt and row 34 (2026-12-01)

Update log row 34 exposed a misleading roster `패스` receipt. The 광명 roster's
V/W device values changed through formulas after the inventory transfer, while
AJ 교체 상태 and AK 교체일 remained blank. The replacement graph now checks the
live AJ/AK headers, writes `교체완료` and the Korea replacement date, and verifies
the cells before reporting the roster stage as updated. It rechecks the planned
inventory transfer before the first roster write so an already changed installer
or inventory subscriber cannot leave an avoidable roster-only partial result.

For the reported replacement, the new inventory row confirmed the replacement
on 2026-11-30. The matching 광명 roster row's AJ/AK cells were reconciled to
`교체완료` and 2026-11-30. The issue log remains In progress until the corrected
graph is deployed and a subsequent replacement verifies the new receipt.

Date: 2026-11-23

The AX768 workbench runs the [기기교체 scenario](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit#gid=1088145112)
through the admin/CSRF-protected `POST /api/ax768/runs` endpoint. Select
**기기교체** and use a message such as
`기기교체/가상로 8길 58/테스트_김하늘/00302197`. The name-first template also accepts
a reason before the new serial. For a screenshot, review the locally recognized
text in the request field. Labeled name, address and replacement S/N lines are
supported. Sender metadata is optional and ignored; the existing inventory
installer supplies the manager recorded during replacement.

## Automatic Kakao requests

The four slash-separated fields may appear in any order. The graph identifies
the standalone 기기교체 action, subscriber name, numbered road or lot address,
and one- to eight-digit replacement serial. The desktop preserves the original
message; no bubble sender is required. The unified API requires the graph's
`kakao_version=1` capability.
The graph resolves the replacement unit's full serial and IMEI in the regional
inventory before checking its signal. The signal request sends the replacement
IMEI in the admin API's `sn` field. A response for that IMEI confirms activity
when both connected and fresh are true. Two disconnected observations for
that IMEI hold the swap even when the response serial differs from the inventory serial. After an unsuccessful first observation,
the graph waits 15 seconds and checks again. Two unsuccessful checks hold the
roster, inventory, AS and master changes. The reply distinguishes a verified
regional or AS pass from a completed update. [Kakao worksheet, row 17](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit#gid=1919001&range=B17:K17)

## Regional records

The graph uses the scenario’s five linked workbooks. One subscriber must match
across the three regional rosters. A bare road and building number can match
that whole street address with an administrative prefix and a parenthetical
building label. The requested new serial is left-padded to eight digits and
matched exactly. The old short serial still requires matching roster and inventory IMEIs.
A different or blank old inventory subscriber name is accepted when the selected
S/N and full IMEI match the roster. Without matching IMEI evidence, the name
check still applies. The new full serial and IMEI must identify an available
master device.

| Region | Subscriber roster | Inventory holder and confirmation date |
| --- | --- | --- |
| 울진 | Write AH 교체완료, AJ replacement S/N, AK replacement IMEI and a dated AS note. An existing completed AJ/AK identifies the active device for a later swap. | N and P |
| 영덕 | Replace Y and Z with the replacement S/N and IMEI. | O and P |
| 광명 | Write AJ 교체완료 and AK replacement date; V/W device identity is formula-backed by inventory. | N and O |

The old and new rows on the regional device tab are updated in one Sheets
batch. Before clearing E–K, the graph reads the old row's E installer. That
exact value becomes the old row's holder and the new row's E installer. The new
row records the Korea date, installation confirmation 완료, subscriber
and guardian details in E–K. Its holder becomes 가입자 설치중. Both L notes
retain earlier history and record the old and new serials. If an old inventory
guardian phone is present, it must select one roster guardian. Otherwise the
first populated roster guardian slot supplies the installation details.

Matching 기기교체 AS rows receive S 처리완료, X processing date and Y 기기교체완료.
Verified absence skips AS. The master step checks the subscriber's installed
serial and replacement availability, uninstalls the old device, installs the
replacement at the previous installation location and prepends the dated
교체 note. It checks the member identity, guardian links and device readback.

## Operations and recovery

The dispatcher accepts `workflow_id=device_replacement` and `message`. Legacy
`manager` is accepted but not forwarded. It checks `replacement_version=1` on the registered
`ax768_device_replacement` assistant. Each stage returns a receipt. A verified
inventory transfer has two distinct rows. A verified 광명 roster write is
required for completion in that region.

All targets are checked before dispatch. Sheets and the master service commit
independently. On a partial or uncertain result, inspect the reported rows,
the member ID and the last verified master action before resubmitting.
In particular, an uninstall followed by an install timeout requires checking
which device the master currently shows. The workflow does not replay those
calls automatically.

The sample resolves to one 울진 roster row. Read-only preflight stopped on the
old inventory identity check. No live business records were changed. Mocked
regional scenarios cover full transfers, multiple AS rows, previously replaced
devices, conflicting evidence, preserved guardian links and interrupted
installation. The backend and frontend contract tests, frontend build and Cargo
check passed. Chromium verified the selector, request and receipts at the LAN
URL with intercepted APIs. A temporary Agent Server served the graph schema
and rejected an invalid request before any external operation.

The development frontend and backend have source mounts. The graph is packaged
in the Agent Server image. From the agents directory a host administrator can
activate it with

```sh
sudo docker compose -f ../compose.yaml up -d --build --no-deps agent-server
```

This workspace account lacks Docker socket access and requires interactive sudo.
For local regression verification run

```sh
.venv/bin/python -m pytest -q tests/unit/test_ax768_device_replacement.py tests/unit/test_ax768_device_collection.py tests/unit/test_ax768_graph_registration.py
```

## Existing installer instead of Kakao sender (2026-11-30)

Date: 2026-11-30 (Asia/Seoul)

The Kakao API previously returned a sender-name clarification before dispatch,
and the graph independently required the sender. Both requirements are removed
for replacement. The explicit workbench API also accepts requests without
`manager`; old clients may still send it, but it cannot override sheet ownership.
Fault confirmation retains its existing sender requirement.

The regional inventory planner uses the **old device's E installer**, not the
new device's holder. It copies that value into the old device's regional holder
column (울진/광명 N, 영덕 O) and the new device's E, then clears the old E–K.
Missing/blank/non-text installers stop before business writes with a sheet-E
clarification. Formula protection remains active. E is included in identity
readback and pre-write checks to prevent using a concurrently changed installer.
Signal, subscriber, IMEI, guardian and completion-receipt gates remain active.

Validation uses mocked APIs and in-memory sheets; no live subscriber swap was
submitted. The reported four-field command is covered at the API boundary,
along with absent/null/blank/conflicting legacy sender metadata, three regional
transfers, missing/formula installers and a concurrent E change. Validation passed:
255 backend tests, 188 replacement/collection/graph-registration tests, and three
replacement address-typo tests. Ruff passed for the changed graph, inventory
planner and graph tests. Run:

```sh
# From nexgent/backend
.venv/bin/python -m pytest -q tests/test_ax768_kakao_dispatch.py tests/test_ax768_dispatch.py
# From nexgent/agents
.venv/bin/python -m pytest -q tests/unit/test_ax768_device_replacement.py tests/unit/test_ax768_device_collection.py tests/unit/test_ax768_graph_registration.py
.venv/bin/python -m pytest -q tests/unit/test_ax768_workflow_address_typos.py -k replacement
```

Activation was not performed in this change. The development backend reloads
its mounted source; the Agent Server packages the graph and must also be rebuilt
before retrying a real replacement. From nexgent, after deployment approval:

```sh
sudo docker compose -f compose.yaml up -d --build --no-deps agent-server
```

The workbench browser's existing sender input is unchanged; this correction
covers the server API and graph used by automatic Kakao dispatch.


## Inventory subscriber-name differences (2026-11-30)

Date: 2026-11-30 (Asia/Seoul)

The reported 권태순 replacement selected old S/N `00102650` and IMEI
`868953073888001` in both the roster and inventory, but inventory H contained
장순금. Following approval to change the workflow only, replacement accepts
that name difference when the serial selects one inventory row and its full
IMEI matches the roster. This applies to full serials and the existing
IMEI-qualified four-digit serial lookup. A different/blank name with missing
or conflicting roster IMEI remains blocked.

The original inventory H value remains in the pre-write identity snapshot,
so a concurrent change still stops the transfer. Existing master subscriber
name/address and installed-device checks, new-device availability and signal,
guardian-phone checks, installer validation and readbacks remain active. The
normal transfer clears the old installation and writes the roster subscriber
name on the new device; no standalone ownership correction is performed.

Validation: all 97 replacement-identity, replacement-workflow and graph-registration
tests passed, including a mocked `00100625` request, all three regions, full and
short serials, missing/conflicting IMEI and an inventory name changed after
preflight. Targeted Ruff checks passed. From `nexgent/agents`:

```sh
.venv/bin/python -m pytest -q tests/unit/test_ax768_replacement_identity.py tests/unit/test_ax768_device_replacement.py tests/unit/test_ax768_graph_registration.py
.venv/bin/ruff check workflows/ax768/replacement_sheets.py tests/unit/test_ax768_device_replacement.py tests/unit/test_ax768_replacement_identity.py
```

No live records were changed and no replacement or deployment was executed.
The changed code is packaged in Agent Server; activating it requires rebuilding
that service. From `nexgent`, after deployment approval:

```sh
sudo docker compose -f compose.yaml up -d --build --no-deps agent-server
```


## Roster guardian precedence (2026-11-30)

Date: 2026-11-30 (Asia/Seoul)

The replacement guardian selector previously required exactly one roster
contact matching the old inventory K phone. This independently blocked the
reported 권태순 replacement after S/N and IMEI had passed the inventory-name
exception. The user authorized a workflow-only correction: use roster guardian
details when inventory and roster disagree.

The replacement writes the selected roster guardian's name, relationship and
phone to the new inventory row's I/J/K. Selection keeps a phone-matched roster
entry when available (digits-only comparison). Otherwise it uses the first
nonempty guardian entry in roster column order. Repeated matching phone numbers
use the first matching roster entry. An empty roster guardian list produces
blank I/J/K, never stale inventory contact details. This preserves the existing
single-contact inventory representation; it does not merge guardian entries or
change roster/master guardian records.

Only the stale-contact rejection is removed. Existing subscriber/device identity,
new-device availability, installer and signal checks remain. Roster guardian
cells and the old inventory contact remain in pre-write snapshots, so concurrent
changes still stop the transfer. The standard transfer clears the old E–K and
writes the roster-derived contact on the new device.

Validation: 110 mocked replacement-guardian, replacement-identity, replacement
workflow and graph-registration tests passed. Coverage includes all three
regions, unmatched phones, a matching second guardian, duplicate phone entries,
empty roster guardians, concurrent contact changes and the reported replacement
with both stale subscriber and guardian data. Targeted Ruff lint passed. From
`nexgent/agents`:

```sh
.venv/bin/python -m pytest -o addopts= -q -p no:cacheprovider tests/unit/test_ax768_replacement_guardians.py tests/unit/test_ax768_replacement_identity.py tests/unit/test_ax768_device_replacement.py tests/unit/test_ax768_graph_registration.py
.venv/bin/ruff check workflows/ax768/replacement_sheets.py tests/unit/test_ax768_replacement_guardians.py tests/unit/test_ax768_replacement_identity.py tests/unit/test_ax768_device_replacement.py
```

No live replacement, business record write or deployment was performed. This
policy change does not need a backend, desktop or graph-version change. Agent
Server must be rebuilt to activate it; the remaining activation command from
`nexgent` is:

```sh
sudo docker compose -f compose.yaml up -d --build --no-deps agent-server
```

A live end-to-end replacement was not run because the user authorized workflow
changes only. Signal/master data in the production request still need to pass
normal runtime checks when the updated workflow is deployed and used.
