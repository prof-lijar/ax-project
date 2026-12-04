# AX768 가입자신규설치

## Roster response size (2026-11-30)

The reported 광명 installation for 김리자 stopped while reading the subscriber
roster: a full-row template block exceeded the Sheets adapter's 128 KB response
limit. Empty-row discovery must inspect all columns so it does not overwrite
prefilled data or formulas. It now divides only an oversized read into smaller
contiguous ranges and checks all rows in their original order. If even one row
exceeds the limit, or a different Sheets error occurs, registration remains
blocked before writes.

The new regression tests simulate oversized blocks, preserve empty-row selection,
and verify single-row and unrelated errors remain blocking. The existing mocked
installation and formula-roster tests also pass. This change has not been
activated in the running Agent Server; no live registration or SMS was applied.

Date: 2026-11-24 (Asia/Seoul)

Select **가입자신규설치** in the AX768 workbench. Paste a consent photo or
enter its labeled fields, then review the subscriber, 1–8-digit numeric device serial (left-padded to eight digits),
address, birth date, sex, subscriber phone and each guardian's name, mobile
and relationship. Include the sender on a line such as `관리자: 박오수`. The API
stamps the receipt date when it accepts the request, using Asia/Seoul. After registration, the API returns the app-installation guide and the mobile numbers of up to two guardians.
The master and roster use both guardian records. The inventory uses 보호자1.
Subscriber and guardian phone inputs accept both `01011111111` and
`010-1111-1111`. New phone entries in those records use hyphens, for example `010-1111-1111`.
Retries also recognize existing digits-only entries.
If a roster guardian name repeats the relationship (for example, `사위`),
the workflow fills in the consent name when that slot's phone and relationship
both match the consent. Other conflicting guardian names require review.
[Scenario and message template](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit#gid=809226858)

Send the same multiline text to the authenticated `POST /api/ax768/runs`
endpoint as a JSON `message`. The first line `신규설치` selects this workflow
automatically. The workbench selects it explicitly with `workflow_id` set to
`new_installation`. A six-digit birthday such as `430303` with `성별: 여성`
resolves to March 3, 1943 for a 2026 receipt date.
All three regional rosters store gender in column F as `남` or `여`:
`성별: 남성` becomes `남`, and `성별: 여성` becomes `여`.
The workflow checks the `F3` gender header and includes the value in conflict
checks, write verification and retries.

The verified map address selects the regional device tab (for example, `영덕기기 1차`).
Road-address input may omit the municipality; the returned address must identify
one supported region before regional records or guardian guides are prepared.
For a lot address, enter the municipality, legal locality and complete lot
number in the address field. Include the 읍/면 if known. The agent signs in to the master page with the configured admin credentials,
opens **가입자 추가 → 검색 → 주소 검색 열기**, searches the base parcel, and checks the municipality, locality, mountain-lot
marker and main and sub-parcel numbers. Registration requires one exact parcel
with a consistent five-digit postal code in the master-page address picker. When the lookup
also identifies one road address, the agent uses it. If the road address is
missing or there are multiple roads for that parcel, the roster and master
use the submitted lot address. The supplied unit or floor is preserved in
both cases. Multiple matching parcels, conflicting or missing postal codes
and unsuccessful lookups block the run before any record changes.
Numeric S/N input of one to eight digits is left-padded with zeros to eight
digits before inventory lookup: `2208` becomes `00002208`, and `300311` becomes
`00300311`. Eight-digit input is unchanged. Longer or nonnumeric values are rejected.
The normalized S/N must match exactly one row in column C of the address-selected
regional inventory, with a complete eight-digit S/N and valid IMEI. Four-digit
input no longer searches suffixes: `2208` cannot select `00102208`.
Missing or duplicate matches stop registration before writes or SMS. The same
complete serial is used for roster, master, signal and repeat requests. An empty
`가입자` cell in column H makes the device available for installation unless
it is marked lost or damaged. A former subscriber's roster row can retain the
same serial after collection. Keep that row as history and select the new
subscriber's roster row by name and full address, using an empty row if needed.
When several subscribers share a name, compare the incoming address with every
same-name candidate in both the roster and master page. Reuse the unique
matching record; if all addresses differ, add a new roster row and master
subscriber without changing the existing records. Building suffixes matter:
`137`, `137-1` and `137-2` are different addresses. A repeat request reuses the
newly created name-and-address match. Multiple matching records or missing
candidate addresses require review before writes.
An occupied inventory row can resume a matching installation. A different
subscriber or conflicting installation details block the request before writes.

| Stage | Operation |
| --- | --- |
| 가입자명부 | Select the roster from the consent address. Match the name and full address, or use an empty template row. Preserve formulas and unrelated fields. Fill the six-digit birthday, gender (`남` or `여`), phone, guardian slots, device S/N and IMEI, installer, date, completion and consent fields. 광명 welfare-center lookup is deferred in the scenario. |
| 디바이스 설치확인 | Resolve the full serial and IMEI on the regional tab. Fill the installer, date, subscriber and primary guardian. Use the actual 보유자 and 확인일 headers: N/P in 울진, O/P in 영덕, N/O in 광명. Verify the values after writing. |
| 마스터페이지 | Find the subscriber by name and full address, verify the phone, and create the subscriber if needed. In 설치정보, install the consent S/N with 설치장소 set to `집`. Verify the saved device and location. Then find each guardian by mobile, verify the name, create any missing guardian and save and verify the subscriber relationship. |

## Kakao reply and SMS instructions (2026-11-25)

For `new_installation`, `POST /api/ax768/runs` returns three ordered items on
every completed, blocked or failed workflow run. Example response fields:

```json
{
  "subscriber_name": "김하늘",
  "signal_status": "confirmed",
  "kakao-reply": [
    {"stage":"roster","label":"가입자 명부 시트 기재","status":"완료"},
    {"stage":"inventory","label":"디바이스 설치 시트 기재","status":"완료"},
    {"stage":"member","label":"마스터페이지 가입자 및 보호자 추가","status":"완료"}
  ]
}
```

A verified stage displays 완료. Other receipt statuses display 미진행, 보류 or
저장 여부 미확인. Failed or blocked runs also return the agent's explanation in
`issue_summary`. VoyagerI renders the three items and adds item 4 from its own
SMS send result. It displays 완료 once Bizgo accepts every part for every
production guardian recipient. Test, sandbox, partial and uncertain sends have
their own wording. A confirmed disconnection displays 홀딩 for all four items. Other failures display the issue summary.

During preflight, version 4 pings the device by its inventory IMEI before the
first registration write. The initial lookup has a 35-second
budget. A fresh, connected reply matching both the IMEI and the full consent
S/N yields `confirmed`. Following an unsuccessful initial check, the first retry
starts immediately. The second and third start about 3.33 and 6.67 seconds later.
Each attempt has its own slot within one 10-second retry window. Confirmation
ends the checks immediately. Exhausted checks report `disconnected` or
`unverified` according to the final observation. Failures before the signal check report `not_checked`. Failures after confirmation retain `confirmed`. A failed check holds every write and guardian SMS.

VoyagerI uses the heading `김하늘님 신규설치된 기기신호 확인 완료입니다.` for
`confirmed`. It reports the corresponding signal or registration outcome
otherwise. The general `response` remains available to the workbench.
[Failure analysis](ax768-unified-kakaotalk-api.md#replies-and-verification)

After all three registration receipts are verified, the unified response includes
an `sms` object. `recipients` contains each guardian’s mobile number in consent
order, with punctuation removed. `title` and `text` contain the prepared Korean
LMS title and full body. The frontend owns Bizgo submission and delivery tracking.
A repeated completed request returns the message instructions again.

A blocked or failed installation returns the following object.

```json
{"should_send": false, "recipients": [], "title": "", "text": ""}
```

## Activation

Upgrade VoyagerI before enabling the new API contract. The updated desktop
accepts existing journal entries and earlier string-format API replies. An
older desktop expects text and cannot process the three-item list. The backend
requires `installation_version=4` before registration can start.

The development workbench and API use source mounts. The Agent Server runs from its built image. Registration uses the
existing AX768 Sheets and master credentials. The consent form supplies the
road and building number; Kakao Maps verifies and completes the address before
registration. This browser lookup requires no additional API key and takes
precedence over the legacy optional `AX768_JUSO_API_KEY` check. Parcel
lookup uses the signed-in master page and the Chromium browser installed in the
Agent Server image. From the agents directory run

```sh
sudo docker compose -f ../compose.yaml up -d --build --no-deps agent-server
```

## Retry and verification

The graph checks the inventory identity and master records before its first
business write. A shared file lock serializes installation registrations.
Each completed sheet stage has a verified row receipt. The master stage
reconciles records created on an earlier attempt. On the master page,
`디바이스 정보` identifies the device by its full S/N, including leading zeros.
Exactly one master device must have the consent S/N. The regional inventory
supplies the IMEI for the roster. The workflow pins the master device ID
and verifies the saved subscriber and installation location. A retry reuses a
verified installation on the same subscriber at `집` and completes any pending
guardian links. A conflicting assignment or location requires operator review.

## Address search before insertion: item 16 (2026-11-30)

[Update log No. 16, row 21](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit?gid=582873932#range=B21:H21)
requires searching and formatting the address before inserting it. The graph
uses a fresh Kakao Maps browser session after consent parsing and any required
master-page parcel lookup, before planning business writes. Only the base road
address goes into the map query; names, phones and unit details are excluded.

| Region | Roster address example |
| --- | --- |
| 영덕 | `경북 영덕군 강구면 영덕대게로 167-1` → `강구면 영덕대게로 167-1` |
| 울진 | `경북 울진군 근남면 막금1길 31` → `근남면 막금1길 31` |
| 광명 | Keep province/city and include the verified legal 동 before the road, for example `경기 광명시 철산동 시청로 20`. Kakao may show the 동 only in the paired parcel result; use that evidence rather than guessing it. |

Append supplied details such as `101동 202호` to the roster address with one
space. A newly created master subscriber receives the full base address in
`address` and the original unit details in `detailed_address`.

The lookup reads the address section, not nearby place listings, and requires
a complete result set with one compatible address. Explicit 읍/면/동 conflicts,
missing locality evidence, ambiguous results and browser failures stop all
registration writes and SMS instructions. The original exact-road-name gate is
superseded by the map-result policy below: Kakao's returned spelling is used,
while building numbers and numbered-road components remain checked. The searched
road is not subsequently replaced by roster typo review or Juso.

Equivalent existing roster rows can omit administrative prefixes or locality;
the workflow enriches those addresses in place under existing snapshot and
readback checks. Explicit locality, building and unit conflicts remain strict.
Matching master subscribers are reused without rewriting existing addresses.
Parcel-only results retain the earlier verified postcode policy. A parcel
resolved to one road also passes through the Kakao lookup.

The browser has a 45-second overall deadline and 15-second page/locator limits.
It permits read requests and Kakao's two anonymous search-session initialization
POSTs; other writes are blocked. Browser cleanup runs on success, error and
cancellation. No API key, model change or graph-version migration is needed.
Rebuild the Agent Server using the command in Activation to enable this change.

Verification covers all three regions, 읍 and 면, paired 동 evidence, units,
wrong road names and building suffixes, ambiguous and incomplete searches,
browser failure/cancellation, no-write/SMS holds, existing-row enrichment and
repeat requests. Registration and shared address-typo regression suites are
included. A read-only live smoke test uses a public city-hall address, never
subscriber contact data.

## Kakao Maps transient no-results retry (2026-12-02)

The shared address search for new installation and information updates now
confirms a visible Kakao Maps "no results" state with up to two identical
queries in fresh pages before returning a missing-address error. No results on
all three attempts still blocks; incomplete, ambiguous and failed searches keep
their existing errors. The retry is read-only, bounded by the existing 45-second
browser deadline, and does not relax building-number or locality checks.

Regression tests cover one or two transient no-results states followed by a
valid address, and persistent no-results after three pages. The focused address
suite passed locally. A production server restart or deployment is needed to
activate this server-side change; no live subscriber update was run during
validation.

## Map-derived region and address (2026-11-30)

The operator clarified that Update log No. 16 requires entering the supplied
address into the Kakao Map website and using its returned address. A road input
such as `영덕대로로 170` therefore reaches map search even without a separate
`영덕군` token. Parsing keeps its region unresolved until the lookup completes;
it never derives the region from characters inside the road name. Parcel-only
input retains the existing explicit-municipality and postcode verification path.

The browser opens `https://map.kakao.com/`, fills `search.keyword.query` with the
supplied base address and presses Enter. Unit/floor details remain separate;
subscriber names and phone numbers are never included in the query. It waits for
the address section or the site's no-results message, and always closes its
browser. No results produce a specific map-search error, not a missing-region
error. It waits for page load before submitting and selects only visible result
content; Kakao's hidden and whitespace-padded no-results headings must not mask
real results. The existing request restrictions and browser deadlines remain.

One returned address must identify 울진군, 영덕군 or 광명시 with the correct
province and locality. Its road spelling is authoritative, including a spelling
returned by Kakao's own search suggestions; the workflow does not manufacture
or silently submit alternative queries. Building number/subnumber, numbers
within the road name and explicitly supplied administrative areas remain checked.
Multiple compatible addresses, including cross-region ambiguity, block before
business writes or SMS. A displayed suggestion banner alone is not a failure,
but incomplete or expanded result lists remain blocked.

The resulting region drives inventory selection, response metadata and the
guardian guide. 울진/영덕 roster cells use the portion after the county; 광명
uses the full returned address with its verified legal 동. Supplied unit details
are appended to roster addresses and kept in the master detail field. The full
returned address is passed to master registration. Changes are exposed through
the existing `address_correction` field, with the original query and returned
address. Existing roster and master conflict/write/readback checks still apply.

Validation covers missing municipalities in all three regions, inferred-region
guide generation, canonical returned spelling, conflicting explicit areas and
numbers, cross-region ambiguity, no results, browser typing and registration
with the reported consent fields using synthetic map evidence. Live inspection
of the exact query `영덕대로로 170` returned no results; no corrected address
is asserted for that query. No live installation or SMS was performed.
The updated browser returned the specific no-results error for that query and
successfully read the public city-hall address `광명시 시청로 20` with its paired
`철산동 222-1` parcel. All 203 focused installation/address/graph-registration
tests passed, as did targeted Ruff lint and formatting checks.

Run the focused regressions from `nexgent/agents`:

```sh
.venv/bin/python -m pytest tests/unit/test_ax768_installation_address.py tests/unit/test_ax768_new_installation.py tests/unit/test_ax768_workflow_address_typos.py
```

Rebuild/redeploy Agent Server using the existing Activation command to enable
this correction. No backend or desktop release is required.

## Formula-backed roster devices (2026-11-30)

The reported 울진 registration stopped at Z4015. Read-only inspection confirmed
that row 4015 was an empty template: C/H were empty and Z/AA contained lookup
formulas with blank calculated results. The former planner read a `FORMULA`
snapshot and compared its formula source with the consent S/N as if it were
stored subscriber data. The resulting conflict message was incorrect.

The planner now distinguishes formulas in the regional S/N and IMEI columns
from literals. It checks their unformatted calculated values against the resolved
inventory device; a blank result is permitted before the installation data is
written. Nonblank conflicts and formula errors block before writes. Numeric
serials use eight-digit normalization. Other columns retain their existing
conflict and formula protection rules. Calculated values are rechecked just
before the roster write as well, so a new device conflict cannot slip through
an unchanged formula source.

Device formulas are removed from the mutation list and retained in the pinned
raw snapshot. Roster saving verifies the submitted fields and preserves the
formula text. Because the formulas look up inventory installation fields through
`기기설치연동`, their final device values are verified **after the inventory
write**. The inventory stage is complete only when those dependent calculations
match the intended S/N and IMEI. This preserves the backend's ordered-receipt
contract: roster completion means its data was saved and formulas preserved;
inventory completion includes the resulting device lookups.

Verification reads immediately and then after delays of 1, 2, 4, 8 and 15 seconds,
within the existing workflow deadline. Each attempt checks the stored fields and
formula text as well as the calculated device identities. It never repeats a
write. Persistent blanks, errors, wrong devices or concurrent edits stop master
creation/installation and SMS instructions, with the affected cells in the
failure reason. Already saved sheet contents remain visible in partial receipts;
an operator retry can reuse them after the formulas settle.

Validation: 224 installation, formula, address, address-typo and graph-registration
tests passed. Coverage includes the reported row 4015, all regions, numeric
serial results, mixed formula/literal devices, delayed calculations, conflicting
values, formula/dependency edits, inventory failures and resumption without
duplicate sheet writes. All registration records and mutations are mocked;
live inspection was read-only. Targeted lint/format checks passed.
The existing backend receipt validator also accepted both a simulated formula
verification failure and its successful retry, without backend changes.

```sh
.venv/bin/python -m pytest tests/unit/test_ax768_installation_formula_roster.py tests/unit/test_ax768_new_installation.py tests/unit/test_ax768_installation_address.py tests/unit/test_ax768_workflow_address_typos.py tests/unit/test_ax768_graph_registration.py
```

Rebuild/redeploy Agent Server using the existing Activation command. No backend,
desktop, graph-version or credential change is needed. The fix does not itself
deploy the server or perform the live installation.

## Master and signal serial padding (2026-11-30)

The reported installation resolved inventory S/N `00002208`, but the master
stored `2208`. Searching only the padded string returned no devices. The signal
service also returned `2208`, which previously failed the exact string comparison.

Master lookup now searches both the eight-digit and zero-stripped forms, compares
returned numeric serials padded to eight digits, and deduplicates by device ID.
Thus `2208` equals `00002208`; `00102208` remains a different device. Multiple
matching IDs, changing records and missing assignment information still block.
Linked-device readbacks and signal checks also accept padding differences.
Signal IMEI, connection and freshness checks remain required. This does not
rewrite serial numbers in the source systems.

Validation: 224 installation, serial-padding, formula, signal and replacement
tests passed, including a complete mocked registration and repeat request with
an unpadded master/signal serial. Targeted lint and formatting checks passed.

The reported request also passed live read-only preflight: address resolution,
inventory row 2208, roster row 4015, master device lookup, signal confirmation and
sheet snapshot rechecks. The guarded diagnostic recorded zero business-write
attempts. Post-write formula verification and registration readbacks were not run,
because no registration, sheet edits or SMS were authorized for this test.

```sh
.venv/bin/python -m pytest tests/unit/test_ax768_installation_serial_padding.py tests/unit/test_ax768_new_installation.py tests/unit/test_ax768_installation_formula_roster.py tests/unit/test_ax768_kakao_signal.py tests/unit/test_ax768_device_replacement.py
```

Rebuild/redeploy Agent Server using the existing Activation command to enable
this correction. No backend or desktop release is needed. No live installation
or SMS is applied by this code change.


## Input serial zero-padding (2026-11-30)

Date: 2026-11-30 (Asia/Seoul)

The consent parser now left-pads every numeric SN of one to eight digits with
zeros before regional inventory lookup. This replaces four-digit suffix lookup
for new installation. It preserves all supplied digits, rejects longer/nonnumeric
values, and leaves phone, birth-date and guardian validation unchanged.
No stored records are rewritten by this change. Other workflows retain their
existing parsing rules.

Validation: all 222 tests in the following suite passed; targeted Ruff checks and
`git diff --check` passed. Records and integrations were mocked; no live
registration or SMS was performed.

Validation command:

```sh
.venv/bin/python -m pytest tests/unit/test_ax768_new_installation.py tests/unit/test_ax768_installation_serial_padding.py tests/unit/test_ax768_installation_formula_roster.py tests/unit/test_ax768_installation_address.py
```

Regression coverage includes every input length, six-digit input `300311`,
unchanged eight-digit input, invalid input, exact device selection despite a
different nonzero prefix, duplicate/missing inventory identities, and repeat
registration without duplicate writes.

Activation remains required: from `nexgent/agents`, run
`sudo docker compose -f ../compose.yaml up -d --build --no-deps agent-server`.
No Windows executable rebuild is needed. Live installation is not part of validation.
The running Agent Server was not rebuilt: this session lacks Docker socket access
and sudo requires interactive authentication. Activation must be performed by an
operator with Docker access.
