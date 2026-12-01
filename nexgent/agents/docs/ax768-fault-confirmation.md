# AX768 고장확인

## Automatic Kakao requests

`고장확인/SN` selects the signal-checking workflow through the unified API.
The API checks the graph's `kakao_version=1` capability and forwards the
original sender and receipt date. The graph finds one full inventory serial
and IMEI across the three regions before observing that unit. A confirmed
fresh signal returns a verified pass with no sheet edits. A sequence of
disconnected observations spanning three minutes allows a fault-register
entry. Checks run at 15-second intervals between observations, with a final
check at the end of the window. An unverified observation stops registration.

The register uses the observed reason `3분 연속 통신 신호 미확인` and the
workbook's communication category `통신불량`. The graph rechecks the source
row and verifies the copied fields, manager, date and region before the
reply reports a completed update. An identical verified entry on a retry
satisfies the receipt. [Kakao worksheet, row 21](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit#gid=1919001&range=B21:K21)

## Workbench reports

Select **고장확인** in the AX768 workbench. Enter the Kakao sender and the date
the message arrived. The date initially shows today in Korea and can be changed
for an earlier message. Paste the message or review the locally recognized
screenshot text. Use `고장확인/SN/고장 영역` or add a final `/사유`. Labeled
S/N, 고장 영역 and 사유 lines are also accepted. [Scenario](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit#gid=191278927)

The graph matches column C on 울진기기 1차, 영덕기기 1차 and 광명기기 1차. An
eight-digit serial matches exactly. Four digits match a suffix only when it
identifies a single row across the three regions. For the scenario sample
`고장확인/2208/통신`, both 울진 `00002208` and 영덕 `00102208` matched on
2026-11-23. The workbench lists the matches so the operator can enter the
full serial from the device.

| 고장 기기 columns | Values |
| --- | --- |
| A–K | Values copied directly from the regional device row, including numeric IDs and dates. |
| L | The submitted reason, or the reported fault area when the message omits a separate reason. |
| M | 통신 → 통신불량, 움직임 → 움직임센서불량, 조도 → 조도센서불량, 온 or 습 → 온습도센서불량. The workbook dropdown spells the communication category 통신불량. |
| N and O | The sender's real name. 삼 maps to 정춘삼 and 영덕꽃집 to 이지헌. O uses the workbook's holder choices. |
| P | The date the operator received the Kakao message. |
| R | 울진, 영덕 or 광명, taken from the matched regional tab. |

The graph finds the first free A–R row. Some existing records have a blank A
cell, so it also checks the remaining cells and formulas. It preserves column
Q and the source device row. Missing dropdown rules on a new row are copied
from the fault register's first data row. One Sheets batch writes the values
and rules, then the graph reads back the copied values and report fields.

The current Agent Server runs in one container. Its workers share an OS
lock around duplicate detection, row selection, write and verification.
The serial, region, sender, date, category and reason identify a repeat
submission. The graph verifies the existing row against the source before
returning a receipt. A failed write acknowledgment or readback produces an
unverified receipt with the attempted row for inspection.

The API dispatches explicit `fault_confirmation` requests through the
admin/CSRF-protected `POST /api/ax768/runs` endpoint and requires
`fault_version=1`. The graph ships in the Agent Server image. Activate the
updated image from the `agents` directory with

```sh
sudo docker compose -f ../compose.yaml up -d --build --no-deps agent-server
```
