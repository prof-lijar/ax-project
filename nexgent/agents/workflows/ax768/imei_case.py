"""Person → latest roster row → city-specific IMEI → verified signal response."""

import asyncio
import re

import httpx
from ax_integrations.ansimk import AnsimkClient, AnsimkError
from ax_integrations.google_sheets import GoogleSheetsClient, SheetsError
from ax_integrations.sheets_address import normalize_address
from ax_integrations.sheets_highlight import first_value
from ax_integrations.sheets_lookup import lookup_person, normalize_person_name

from workflows.ax768.city_search import USER_SHEETS
from workflows.ax768.request_parser import parse_request

# IMEI header is on row 4 in 울진 and 영덕, and row 3 in 광명.
# The preceding Z/Y/V columns contain S/N, which is not an IMEI.
IMEI_COLUMNS = {"uljin-users": "AA", "yeongdeok-users": "Z", "gwangmyeon-users": "W"}


def imei_value(value):
    if type(value) is float and value.is_integer():
        value = int(value)
    value = str(value).strip()
    if not re.fullmatch(r"[0-9]{15}", value):
        raise SheetsError(
            "선택된 가입자 행의 IMEI가 비어 있거나 15자리 숫자가 아닙니다."
        )
    return value


async def read_roster_imei(sheets, target, match):
    """Recheck a selected roster identity and read only its configured IMEI cell."""
    row = match["row"]
    if type(row) is not int or row < target.start_row:
        raise SheetsError("선택된 가입자 행이 올바르지 않습니다.")
    column = IMEI_COLUMNS[target.alias]
    title = "'" + match["sheet_title"].replace("'", "''") + "'"
    data = await sheets._request(
        "GET",
        "/values:batchGet",
        params={
            "ranges": [
                f"{title}!{target.name_column}{row}",
                f"{title}!{target.address_column}{row}",
                f"{title}!{column}{row}",
            ],
            "valueRenderOption": "UNFORMATTED_VALUE",
        },
    )
    cells = data.get("valueRanges", [])
    if (
        len(cells) != 3
        or normalize_person_name(first_value(cells[0])) != match["name"]
        or normalize_address(first_value(cells[1]))
        != normalize_address(match["address"])
    ):
        raise SheetsError("IMEI 조회 중 가입자 행이 변경되어 신호 확인을 중단했습니다.")
    try:
        return imei_value(first_value(cells[2]))
    except SheetsError as exc:
        raise SheetsError(f"{target.city} {column}{row}: {exc}") from None


async def run_imei_case(message, token_provider):
    parsed = parse_request(message)
    receipt = {
        "name": parsed["name"],
        "query": parsed["address"],
        "status": "not_found",
        "attempts": [],
    }
    current = None
    selected = None
    try:
        async with asyncio.timeout(150), httpx.AsyncClient(timeout=30) as http:
            for target in USER_SHEETS:
                current = target
                sheets = GoogleSheetsClient(
                    target.spreadsheet_id, token_provider, client=http
                )
                match = await lookup_person(
                    sheets,
                    sheet_id=target.sheet_id,
                    name=parsed["name"],
                    address=parsed["address"],
                    name_column=target.name_column,
                    address_column=target.address_column,
                    start_row=target.start_row,
                    region=target.city.removesuffix("시").removesuffix("군"),
                    allow_address_correction=bool(parsed["address"]),
                )
                receipt["attempts"].append(
                    {
                        "sheet_alias": target.alias,
                        "city": target.city,
                        "status": match["status"],
                    }
                )
                if match["status"] != "found":
                    continue
                if selected is not None:
                    raise SheetsError(
                        "여러 지역 명부에 일치하는 주소가 있습니다. 상세 주소를 확인해 주세요."
                    )
                selected = sheets, target, match
                if not match.get("address_correction"):
                    break
            if selected is None:
                return finished(
                    receipt,
                    "completed",
                    "가입자 명부에서 일치하는 이름을 찾지 못했습니다.",
                )
            sheets, target, match = selected
            receipt.update(
                city=target.city,
                sheet_alias=target.alias,
                spreadsheet_id=target.spreadsheet_id,
                sheet_id=target.sheet_id,
                sheet_title=match["sheet_title"],
                selected_row=match["row"],
                query=match["address"],
                imei_column=IMEI_COLUMNS[target.alias],
                match_count=1,
            )
            if match.get("address_correction"):
                receipt["address_correction"] = match["address_correction"]
            receipt["imei"] = await read_roster_imei(sheets, target, match)
    except (SheetsError, ValueError, KeyError, TimeoutError) as exc:
        if current and (
            not receipt["attempts"]
            or receipt["attempts"][-1]["sheet_alias"] != current.alias
        ):
            receipt["attempts"].append(
                {"sheet_alias": current.alias, "city": current.city, "status": "failed"}
            )
        receipt["status"] = "failed"
        return finished(
            receipt,
            "failed",
            str(exc)
            if isinstance(exc, SheetsError)
            else "가입자 IMEI 조회에 실패했습니다. 신호 확인을 실행하지 않았습니다.",
        )
    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=False) as http:
            ping = await AnsimkClient.from_env(http).ping(receipt["imei"])
        receipt.update(
            ping=ping, status="connected" if ping["connected"] else "disconnected"
        )
        response = (
            f"S/N {ping['sn']} 신호 확인되었습니다."
            if ping["connected"]
            else f"S/N {ping['sn']} 전원 연결 및 기기위치 확인해주세요."
        )
        return finished(receipt, "completed", response)
    except AnsimkError as exc:
        receipt["status"] = "failed"
        return finished(receipt, "failed", str(exc))


def finished(receipt, status, response):
    return {
        "status": status,
        "response": response,
        "observations": [{"tool": "imei_signal_check", "result": receipt}],
        "decision": None,
    }
