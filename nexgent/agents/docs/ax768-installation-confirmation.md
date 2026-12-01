# AX768 설치확인

Select **설치확인** in the AX768 workbench and enter a request such as
`설치확인/이은경/헌릉로8길58`. A screenshot can supply the same request through
local Korean OCR. Review the recognized text in the request field before
running. Separate `이름:` and `주소:` lines also work. The operator only needs
the subscriber's name and road address. [Scenario sheet](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit#gid=679676383)

## Automatic Kakao requests

The unified API routes `설치확인/가입자명/도로명 주소` to the graph with
`source=kakao` and `kakao_version=1`. A unique match returns the registered
subscriber, installation date formatted `YY.MM.DD` and eight-digit serial.
The date comes from the regional roster's 설치일자 column (울진 AC, 영덕 AB,
광명 Y). A completed 울진 replacement uses its recorded replacement serial and
IMEI. A four-digit serial requires a unique regional inventory match and
matching full IMEI. Missing or conflicting details require review. When the
search completes across all three regions with zero matches, the API returns
the worksheet's unregistered reply. [Kakao worksheet, row 20](https://docs.google.com/spreadsheets/d/1zZ_WY1MzgEaY8f4HzaUbKy-ySVxug6lkGQrsBqGSS10/edit#gid=1919001&range=B20:K20)

## Workbench lookup

The admin workbench submits `installation_confirmation` to
`POST /api/ax768/runs`. The dispatcher checks the registered
`ax768_installation_confirmation` graph's `confirmation_version` before
executing it. The graph reads the scenario's 울진, 영덕 and 광명 subscriber
rosters. It checks the column headers, searches by name, and compares the
road address on each candidate row. A short road address must match the whole
street and building number. For the scenario's test record, a bare name can
also match the registered name prefixed with `넥스터_`. Every candidate still
participates in the uniqueness check.

| Result | Workbench behavior |
| --- | --- |
| One matching row | Recheck the row, then show its region, registered name, address and direct sheet link. |
| No matching row | Report that the name and address could not be found. |
| Several matching rows | Ask for the full registered name and detailed address. |
| Incomplete request | Show the expected input format. |
| Lookup error or row changed | Report an incomplete lookup. The operator can retry. |

On 2026-11-23 the scenario example resolved uniquely to 울진 row 1025 through
the graph with read-only Sheets calls. Automated coverage includes all three
regional layouts, text and OCR formats, collisions, a changed row, missing
rows, upstream errors, version checks and the workbench's result contract.

The development frontend and API load source changes. The shared Agent Server
loads the graph from its image. A host administrator can activate an updated
image from the `agents` directory with

```sh
sudo docker compose -f ../compose.yaml up -d --build --no-deps agent-server
```
