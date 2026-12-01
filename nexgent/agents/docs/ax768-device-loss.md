# AX768 기기분실

Date: 2026-11-25

Send a loss report to the authenticated `POST /api/ax768/runs` endpoint. A message
such as `기기분실/김하늘/가상로 58` selects the workflow automatically. To enter a
historical Kakao receipt date, select **기기분실** in the workbench or send an
explicit request. The API defaults to today's date in Asia/Seoul.

```json
{"workflow_id":"device_loss","message":"기기분실/김하늘/가상로 58","received_date":"2026-11-23"}
```

The workbench accepts reviewed Korean OCR or typed text. The graph requires a
single loss request, a name and a road address. It searches the three scenario
rosters, including the scenario's bare-name alias for a registered `넥스터_`
test subscriber. A missing match produces the spelling prompt. Multiple matches
require the full identity. [Scenario](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit#gid=854231299)

| Region | Subscriber roster | Inventory |
| --- | --- | --- |
| 울진 | AH 분실접수, AI receipt date | L dated note, O 가입자 분실, P receipt date, Q 가입자분실 |
| 영덕 | AG 기기분실 | L dated note, O 가입자 분실, P receipt date, Q 가입자분실 |
| 광명 | AH lost S/N from the same row, AI receipt date | L dated note, N 가입자 분실, O receipt date, P 가입자분실 |

The inventory note is `가입자 기기 분실/YYYY.MM.DD`. The 울진 scenario specifies
column O and its dropdown accepts 가입자 분실 under the 기기고장 header. The graph
checks the headers and matches the active serial in the resolved regional
inventory. When it expands a four-digit roster serial to eight digits, the
full IMEI must also match. After a recorded 울진 replacement it uses AJ/AK.

The master update selects the member by registered name and address, sets the
name to `<registered name>_기기분실` and prepends `YYYY.MM.DD 기기분실` to
general notes. Before writing, the graph prepares all three records. It rechecks
each target, protects formulas and verifies the saved values. A repeat for the
same date reuses the recorded values. A local file lock serializes loss reports
across workers in the existing Agent Server container.

## Automatic Kakao requests

### Default receipt date (2026-11-27)

The Kakao API now supplies today's date in `Asia/Seoul` when a device-loss
request omits `received_date`, sends null, or sends an empty string. It resolves
the date once before dispatch and passes that explicit date to the graph.
An explicitly supplied historical date is preserved; invalid and future dates
still return the date-confirmation prompt. Fault confirmation retains its
required receipt date. The graph's required-date contract and existing-date
conflict checks are unchanged.

The reported `기기분실/이은경/헌릉로8길58` request is covered by mocked API
tests for automatic and explicit workflow selection, absent/null/empty dates,
historical dates, and the UTC-to-Korea midnight boundary. This backend-only
change needs no Agent Server rebuild. The development backend loads its mounted
source; deployments that package backend code need the updated backend image.
No live loss registration is performed by the tests.
Validation: 275 backend tests passed across `test_ax768_kakao_dispatch.py`,
`test_ax768_dispatch.py` and `test_ax768_desktop_contract.py`; targeted Ruff and
diff whitespace checks passed. The running service was not exercised against
live business records.

For `기기분실/가입자명/도로명 주소`, the unified API requires the graph's
`kakao_version=1` capability. It passes the receipt date to the graph. In
addition to the regional roster, inventory and master work, the graph checks
the AS 관리 tab for collection cases with the matched region, subscriber and
address. The workbook defines the AS category as `기기회수` and the loss
outcome as `회수불가-분실`. Eligible rows receive S `처리완료`, X receipt
date and Y `회수불가-분실`. A completed case with a different outcome or
date keeps its recorded history. An identical same-day result is verified on
retry. [AS register](https://docs.google.com/spreadsheets/d/1Y0Mbd109lbaQfefjZIn3EOJlg5PG4cFlGsN_T-DXw8Y/edit#gid=2142794645)

The graph checks AS eligibility before the first write and again before applying
the AS step. The reply reports AS 완료 after verifying the affected rows, or
패스 after a successful search finds no eligible case. A lookup failure holds
the workflow. The API renders the roster, inventory, master and AS results
from the receipts. [Kakao worksheet, row 19](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit#gid=1919001&range=B19:K19)

For blocked or failed runs, the agent explains what prevented the next step,
what the operator should check and which records were verified. For example,
a failed roster match can prompt a comparison of the submitted name and address
with the regional roster. An uncertain write is labeled `저장 여부 미확인`.
[Failure analysis and fallback](ax768-unified-kakaotalk-api.md#replies-and-verification)

For a partial run, inspect the roster row, inventory row and master member ID
in the receipts. An `unknown` receipt means the request may have been saved.
Check that record and use the original receipt date for recovery.

## Verification and activation

The graph tests use in-memory business records. The API tests exercise the
authenticated route with a mocked Agent Server. Live checks for this change
covered spreadsheet headers and dropdowns. To run the loss tests from `agents/`:

```sh
.venv/bin/python -m pytest -q tests/unit/test_ax768_device_loss.py tests/unit/test_ax768_graph_registration.py
```

The backend and workbench are source-mounted in the development stack. To
activate the graph, rebuild the Agent Server image from `agents/`:

```sh
sudo docker compose -f ../compose.yaml up -d --build --no-deps agent-server
```

The dispatcher requires the registered `ax768_device_loss` input schema to
advertise `loss_version=1` before it submits a run.
