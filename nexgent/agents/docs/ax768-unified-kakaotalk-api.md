# AX768 unified KakaoTalk workflow API

Date: 2026-11-20 (Asia/Seoul)

## Desktop response contract (2026-11-26)

All accepted run outcomes now use the [shared desktop envelope](ax768-desktop-response-contract.md).
This supersedes earlier response examples: `ok`, `verified`, `issues`, execution
identity and SMS instructions are always present; `response` and `kakao-reply`
are identical strings of at most 2,000 characters. Installation presentation
items are in `reply_items`. Workflow execution/verification errors return
failed or blocked envelopes, allowing the desktop to explain the failure.

## Kakao worksheet commands (2026-11-25)

The desktop sends a single incoming command to the authenticated unified route.
For example, `{"source":"kakao","workflow_id":"installation_confirmation","message":"설치확인/가상인/가상로 12"}`
requests a read-only lookup. API callers may set `workflow_id` to `auto`. The
backend checks the action, required fields and graph capability before execution.
A response with `status: needs_confirmation` explains what is missing.

| Workflow | Incoming command | Context supplied by the desktop |
| --- | --- | --- |
| new_installation | 신규설치 plus consent form | Manager in form or request |
| device_adjustment_power | 위치조정/이름/주소 or 전원연결/이름/주소 | Original message or grounded desktop fields |
| information_update | 정보수정, 정보변경, 보호자 추가, 보호자 수정 | Original slash fields |
| device_replacement | 기기교체, 이름, 주소, 새 S/N in any slash-field order | No sender required; existing device E installer supplies ownership (2026-11-30) |
| device_collection | 기기회수 + 이름/주소 or No. 6 reason and name, address or S/N in any order | Sender of this bubble |
| device_loss | 기기분실/이름/주소 | Receipt date |
| installation_confirmation | 설치확인/이름/주소 | Original slash fields |
| fault_confirmation | 고장확인/S/N | Sender of this bubble and receipt date |

### Address decisions

The shared address reviewer serves location and power checks, installation
confirmation, collection, loss, replacement, new installations, information
updates, member notes and the address-based spreadsheet and IMEI lookups.
Fault confirmation identifies the device by serial.

The reviewer recognizes directly equivalent addresses locally. The configured
chat model compares the remaining plausible addresses and returns one decision
per candidate. For example, a request ending at `예시로 238` can match a record
ending at `예시로 238, 101동 301호 (가상아파트)`. A supplied conflicting unit
or building subnumber excludes the record. Official postcode results establish
the mapping between parcel and road addresses for enrollment.

Only address text and an optional region reach the tool-free reviewer. It uses
the Agent Server's configured model, one attempt per batch and a bounded
timeout. An uncertain or incomplete comparison stops the affected lookup.
Names, device serials, phone checks and regional source restrictions still
come from each workflow. Same-name lookups that require one address stop for
competing apartments. A selected row is checked against the actual stored
identity before a write. The member-note receipt binds the reviewed roster
and master addresses to the selected member ID for the API and workbench.

Deploy the Agent Server, backend and frontend together to activate these
changes. The desktop capture parser also accepts commas and trailing building
labels in explicit power and location requests.

The desktop records each request with its originating capture. Incoming changes
use the Korean capture date. Startup and saved images use a visible message date.
The API validates graph receipts before returning the Korean reply. Replacement
checks the new device before applying changes. Fault confirmation requires three
minutes of observed disconnection to register a fault. Ambiguous signal results
hold the write. An installation lookup reports the matched roster name,
installation date and serial, or a confirmed miss across the three regions.

A completed guardian addition can include one app-guide SMS instruction. The API
and the desktop check its number against the incoming request. Only the desktop
sends via Bizgo and appends the observed outcome. Saved-image tests display the
API reply and skip notification delivery. Consult the individual graph documents
for regional fields, verified AS skips, partial updates and recovery.
[Worksheet reply specification](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit?gid=1919001#gid=1919001)

## Device loss (2026-11-25)

The unified endpoint accepts automatic `기기분실/이름/주소` requests and explicit
`device_loss` requests with an optional `received_date`. The verified roster, inventory, master and AS outcomes
release Kakao template No. 7. [Request and result contract](ax768-device-loss.md)

## Implemented contract

`/agents/ax768` remains the workbench page. Both workflow panels and the capture
agent's **Run Agent (auto)** use `POST /api/ax768/runs` on the same origin:
`http://192.168.0.18:5173` for this installation.

```json
{"workflow_id":"auto","message":"위치조정/이영희/광명시 OO동 OO로 56","confirmed_name":null}
```

Only `message` is required; `workflow_id` defaults to `auto`. Administrator login,
session cookies, Origin and X-CSRF-Token remain required. The desktop uses
`POST /auth/login`, then `GET /api/me`, then the unified POST, without retrying
an execution attempt. Credentials never enter the workflow or model prompt.

Explicit `device_adjustment_power` and `information_update` selections are also
accepted for the web panels. Existing `{case_id,message}` requests use the same
route and retain their original response contract. The old workflow-specific
endpoints remain compatible. There is exactly one registered unified POST route.

`backend/app/ax768_dispatch.py` owns action aliases and the handler registry.
Automatic location/power requests must have exactly three slash-separated fields:
one explicit action, one Korean target name, and one road-number address, in any
order. Whitespace in an action is normalized. Location aliases include 위치조정,
기기위치조정, 위치변경, 위치점검 and 기기이동. Power aliases include 전원연결,
기기전원연결 and 전원접속. Unknown, missing or multiple actions return
`needs_confirmation` with `workflow_id: null` and perform no upstream work.
Unstructured prose, questions and ambiguous address fields need clarification.
Information updates use an explicit 정보수정/정보변경/정보확인&수정 field and the
existing source-grounded information planner for identity and proposed changes.

Future workflows require a registered handler, aliases, validated receipts and
reply policy on the server. The desktop sends the original text and its supported workflow ID. The backend selects the graph. The common response envelope uses `api_version: "1"`, a workflow ID, status,
`verified` (true only for validated completion), and `response`. Future handlers
using this envelope need no new desktop endpoint or workflow selection logic.
The desktop additionally checks the current device/information receipt shapes.

Every successful HTTP response from the unified route includes an `sms` object.
Use `sms.should_send` to decide whether to submit a guardian message. For a
verified new installation, `sms.recipients` contains one or two phone numbers
and `sms.title` and `sms.text` hold the installation guide. An eligible Kakao guardian addition returns the same fields for the newly linked guardian. Other results return
`false`, an empty list and empty strings. [New installation contract](ax768-new-installation.md)

## Replies and verification

For receipt-based Kakao workflows, a blocked or failed write can enter a
tool-free analysis node after business operations end. The configured model
receives the workflow, stopping stage, recorded reason, status, resolved region
when available and verified stage names. It writes a short Korean explanation
and a specific record or field for the operator to check. Its structured
answer must cite a literal snippet of the recorded reason. The graph adds
verified progress and the manual check for an uncertain write.

For device loss the dispatcher puts the explanation in the `kakao-reply` text.
For new installation it supplies a separate `issue_summary` beside the three
ordered `kakao-reply` items for the desktop to render. An uncertain write
is labeled `저장 여부 미확인`. [Installation reply contract](ax768-new-installation.md#kakao-reply-and-sms-instructions-2026-11-25)

A model
timeout (15 seconds), configuration error or rejected output uses the recorded
reason and verified progress. During a rolling upgrade, graph responses
without a usable summary use the existing receipt-based reply. Business
receipts, verified status and SMS instructions remain authoritative.
Input-validation failures use the `요청 입력` heading so the operator can check
the original message before looking at business records. Successful runs skip the issue analysis.

The graph and endpoint regression tests exercise model output, provider errors,
missing evidence, uncertain writes and compatibility with earlier graph results.
Synthetic live-model checks covered a roster miss and an unverified guardian link.

The worksheet defines nine cases. New installation returns the first three
items in order. The desktop supplies the SMS outcome as item four. Location
adjustment and power connection use the same template with their verified AS
and master-note results. Information update, replacement, collection and loss
render their own checklists. A verified AS skip displays 패스. Installation
confirmation inserts the matched subscriber, installation date and serial.
Fault confirmation uses the observed serial and signal window.

A confirmed disconnection in new installation, location adjustment, power
connection or replacement uses the adapter-check message and marks the listed
actions 홀딩. A confirmed roster miss in installation confirmation uses the
negative enrollment template. A fault registration after three minutes of
observed disconnection uses the negative signal template after write readback.
For other failures, the reply contains the stopping reason, including uncertain
write outcomes. The API retains the receipts for debugging.

## Capture agent and recovery

`UnifiedWorkflow` is the default worker for **Run Agent (auto)**. It reuses the
screenshot FIFO and source extraction, splits complete incoming messages without
changing their contents, and journals each plan/API attempt/reply before delivery.
It sends server text unchanged, without a generic suffix or local success template.
Multiple responses are joined with blank lines; oversize combined replies are set
aside instead of silently truncating. No Bizgo configuration is required for this
mode. The separate legacy device/Bizgo button remains available.

Queues are scoped to the unified protocol, chat, API destination and account, so
old general-answer captures cannot execute business workflows after an upgrade.
An uncertain/cancelled POST is never retried automatically; a server write can
continue after local Stop, so inspect receipts before manually resubmitting.
No new database, service, model or dependency is introduced.

Settings accept the origin, `/agents/ax768`, or `/api/ax768/runs` URL; authentication
and saved credentials resolve to the origin. Set the administrator username and
password, enable trusted LAN HTTP for the provided origin, and configure the
existing vision LLM. New configs default to 555 seconds for operations; existing
435-second saved configs should be increased to 555 for information updates.
Vite proxy timeout is now 570 seconds, above the longest 540-second server workflow.

## Validation and activation

Verified with mocked external workflow services: 120 backend unified/case/device/info
contract tests, 78 Agent Server device workflow tests, 422 capture-agent tests
(24 skipped, including Windows-only tests), and 45 frontend AX768 client tests.
The capture suite includes screenshot → source extraction → API → exact reply
and continued watching. Capture Python lint and `npm run build` pass. No live Google Sheets,
member-page writes, SMS or KakaoTalk messages were submitted by these checks.
The LAN page returns 200 and an unauthenticated API request returns 401; this does
not prove authenticated runtime deployment or business completion.

Required frontend checks also found unrelated existing issues: `cargo check`
references missing permissions in an old workflow-helper build directory, and
`npm audit --audit-level=moderate` reports 8 vulnerabilities (4 low, 2 moderate,
2 high). Dependencies and unrelated Rust build state were not changed.

From `nexgent/`, activate the packaged Agent Server parser change when Docker
access is available:

```bash
sudo docker compose up -d --build --no-deps agent-server
```

The development backend/frontend bind mounts normally reload source automatically;
if necessary restart just those services with
`sudo docker compose restart backend frontend`. This session could not access the
Docker socket and `sudo -n` required interactive authentication; no container was
rebuilt. The Windows executable also needs a normal Windows build (`.\build.ps1`)
or launch the updated source using `uv run python -m app.main`.

Reproduction commands:

```bash
cd backend
uv run python -m pytest tests/test_ax768_dispatch.py tests/test_ax768.py tests/test_ax768_workflow.py tests/test_ax768_information.py -q
cd ../agents
uv run python -m pytest tests/unit/test_ax768_unified.py -q
cd ../frontend
npm run test -- src/shared/api/ax768WorkflowClient.test.ts src/shared/api/ax768InformationClient.test.ts
npm run build
cd ../../software/kakao-capture-agent
uv run python -m pytest -q
```

Remaining Windows acceptance: configure the server/LLM credentials, select the
intended chat, click **Run Agent (auto)**, and send an authorized real member's
`위치조정/이름/주소` request. Confirm the signal and saved note, the exact server
reply, continued watching, disconnected reply, and no duplicate work after Stop.
The OO address is a format example, not a real member lookup fixture.
