"""설치확인 searches the scenario rosters by name and road address, read-only."""

import asyncio
import os
import re
import unicodedata
from datetime import date, timedelta
from typing import Literal, NotRequired, TypedDict

import httpx
from ax_integrations.address_review import AddressReviewError
from ax_integrations.google_sheets import SheetsError
from langgraph.graph import END, START, StateGraph

from workflows.ax768.collection_sheets import (
    REGIONS,
    find_roster_matches,
    installed_device_row,
    inventory_table,
)
from workflows.ax768.graph import auth_settings
from workflows.ax768.information_sheets import same_name
from workflows.ax768.member_address import roster_address_matches
from workflows.ax768.request_parser import REGISTERED_NAME, kakao_request

FORMAT = "설치확인/가입자명/도로명 주소 형식으로 한 명의 요청을 입력해 주세요."
CHAT_TIME = r"(?:오전|오후)\s*\d{1,2}:\d{2}"


class Input(TypedDict):
    kakao_version: NotRequired[Literal["1"]]
    source: NotRequired[Literal["kakao"]]
    confirmation_version: Literal["1"]
    message: str


class State(Input, total=False):
    address_correction: dict
    subscriber_name: str
    serial: str
    installation_date: str
    checked_regions: list[str]
    status: str
    response: str
    roster: dict | None


def parse_confirmation(message):
    if not isinstance(message, str) or not 0 < len(message.strip()) <= 8000:
        raise ValueError(FORMAT)
    lines = []
    for line in unicodedata.normalize("NFKC", message).splitlines():
        line = re.sub(rf"^\s*\[[^\[\]]+\]\s*\[{CHAT_TIME}\]\s*", "", line).strip()
        if line and not re.fullmatch(CHAT_TIME, line):
            lines.append(line)
    text = "\n".join(lines)
    if "/" in text:
        # The request field can contain the typed action followed by screenshot text.
        if lines and re.fullmatch(r"설치\s*확인", lines[0]):
            lines = lines[1:]
        text = "\n".join(dict.fromkeys(lines))
        parts = [part.strip() for part in text.split("/")]
        if re.fullmatch(r"설치\s*확인", parts[0]):
            parts = parts[1:]
        if len(parts) not in (2, 3) or any(not part or "\n" in part for part in parts):
            raise ValueError(FORMAT)
        name, address = parts[:2]
    else:
        # Labeled OCR can accompany a typed action or stand on its own in the selected workflow.
        fields = {}
        labels = {
            "성명": "name",
            "이름": "name",
            "가입자명": "name",
            "주소": "address",
            "도로명주소": "address",
            "사유": "reason",
            "요청": "action",
        }
        for line in filter(None, (v.strip() for v in text.splitlines())):
            if re.fullmatch(r"설치\s*확인", line):
                field, value = "action", "설치확인"
            else:
                label, sep, value = line.partition(":")
                field = labels.get("".join(label.split()))
                if not sep or not field:
                    raise ValueError(FORMAT)
            if field in fields or not value.strip():
                raise ValueError(FORMAT)
            fields[field] = value.strip()
        if "".join(fields.get("action", "설치확인").split()) != "설치확인":
            raise ValueError(FORMAT)
        name, address = fields.get("name", ""), fields.get("address", "")
    name = name.removesuffix("님").strip()
    if (
        not re.fullmatch(REGISTERED_NAME, name)
        or len(address) > 500
        or not re.search(r"(로|길)\s*\d", address)
    ):
        raise ValueError(FORMAT)
    return {"name": name, "address": address}


def confirmation_name(registered, requested):
    # The scenario uses the bare test name and labels its roster record 넥스터_.
    return same_name(registered, requested) or (
        "_" not in requested and same_name(registered, "넥스터_" + requested)
    )


def display_installation_date(value):
    if type(value) in (int, float) and 1 <= value <= 100000 and value == int(value):
        return (date(1899, 12, 30) + timedelta(days=int(value))).strftime("%y.%m.%d")
    match = re.fullmatch(
        r"(\d{2}|\d{4})\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{1,2})\.?", str(value).strip()
    )
    if not match:
        raise ValueError("명부의 설치일자를 확인해 주세요.")
    year, month, day = map(int, match.groups())
    return date(year if len(match[1]) == 4 else 2000 + year, month, day).strftime(
        "%y.%m.%d"
    )


async def installation_details(http, token, match):
    region, row = match.region, match.item["row"]
    day_col = {"울진": "AC", "영덕": "AB", "광명": "Y"}[region]
    heading = "3" if region == "광명" else "4"
    headers = {day_col + heading: "설치일자"}
    if region == "울진":
        headers.update(AH4="기기분실상태", AJ4="교체기기 S/N", AK4="교체기기 IMEI")
    match.table.layout.headers.update(headers)
    await match.table.check_headers()
    day_cell = f"{day_col}{row}"
    cells = [day_cell]
    if region == "울진":
        cells.extend(f"{col}{row}" for col in ("AH", "AJ", "AK"))
    extra = await match.table.cells(cells, "UNFORMATTED_VALUE")
    serial, item = match.serial, match.item
    if region == "울진" and extra[f"AH{row}"] == "교체완료":
        # Read S/N as displayed to preserve leading zeros.
        active = await match.table.cells([f"AJ{row}", f"AK{row}"])
        serial = str(active[f"AJ{row}"]).strip()
        item = {**item, "imei": str(active[f"AK{row}"]).strip()}
        match.identity.update(active)
    if re.fullmatch(r"[0-9]{4}", serial):
        inventory = await inventory_table(http, token, region)
        _, _, serial = await installed_device_row(inventory, item, serial)
    if not re.fullmatch(r"[0-9]{8}", serial):
        raise ValueError("설치된 기기의 전체 S/N을 확인해 주세요.")
    if (
        await match.table.cells(cells, "UNFORMATTED_VALUE") != extra
        or await match.table.cells(list(match.identity)) != match.identity
    ):
        raise ValueError("확인 중 가입자 명부 행이 변경되었습니다.")
    return {
        "subscriber_name": item["name"],
        "installation_date": display_installation_date(extra[day_cell]),
        "serial": serial,
    }


async def run(state):
    try:
        kakao = kakao_request(state)
        if state.get("confirmation_version") != "1":
            raise ValueError("설치확인 실행 버전을 확인해 주세요.")
        request = parse_confirmation(state.get("message"))
    except ValueError as exc:
        return {"status": "blocked", "response": str(exc), "roster": None}
    try:
        async with (
            asyncio.timeout(120),
            httpx.AsyncClient(timeout=20, follow_redirects=False) as http,
        ):
            provider, key = auth_settings()
            token = provider(os.environ[key])
            matches = await find_roster_matches(
                http,
                token,
                request,
                roster_address_matches,
                confirmation_name,
                include_device=kakao,
            )
            if not matches:
                return {
                    **(
                        {
                            "subscriber_name": request["name"],
                            "checked_regions": list(REGIONS),
                        }
                        if kakao
                        else {}
                    ),
                    "status": "not_found",
                    "response": "세 지역 가입자 명부에서 이름과 주소가 일치하는 행을 찾지 못했습니다.",
                    "roster": None,
                }
            if len(matches) > 1:
                return {
                    "status": "needs_confirmation",
                    "response": "이름과 주소가 일치하는 행이 여러 개입니다. 등록된 전체 이름과 상세 주소를 확인해 주세요.",
                    "roster": None,
                }
            match = matches[0]
            if await match.table.cells(list(match.identity)) != match.identity:
                raise ValueError("확인 중 가입자 명부 행이 변경되었습니다.")
            details = await installation_details(http, token, match) if kakao else {}
            return {
                **details,
                **(
                    {"address_correction": match.item["address_correction"]}
                    if match.item.get("address_correction")
                    else {}
                ),
                "status": "completed",
                "response": f"{match.region} 가입자 명부에서 일치하는 행을 확인했습니다.",
                "roster": {
                    **{key: match.item[key] for key in ("row", "name", "address")},
                    "status": "found",
                    "city": match.region,
                    "spreadsheet_id": match.config.book,
                    "sheet_id": match.config.roster_gid,
                },
            }
    except AddressReviewError as exc:
        return {"status": "blocked", "response": str(exc), "roster": None}
    except (
        SheetsError,
        httpx.RequestError,
        TimeoutError,
        KeyError,
        TypeError,
        ValueError,
    ):
        return {
            "status": "failed",
            "response": "가입자 명부 조회를 완료하지 못했습니다. 다시 확인해 주세요.",
            "roster": None,
        }


builder = StateGraph(State, input_schema=Input)
builder.add_node("lookup", run)
builder.add_edge(START, "lookup")
builder.add_edge("lookup", END)
graph = builder.compile()
