"""Record a manager's device fault report in the scenario's 고장 기기 register."""

import asyncio
import fcntl
import os
import re
import tempfile
import unicodedata
from contextlib import contextmanager
from datetime import date
from functools import partial
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

import httpx
from ax_integrations.google_sheets import SheetsError
from langgraph.graph import END, START, StateGraph

from workflows.ax768.as_update import cell_update, korea_today
from workflows.ax768.collection_sheets import (
    INVENTORY,
    Headers,
    find_device,
    full_serial,
    table_for,
)
from workflows.ax768.graph import auth_settings
from workflows.ax768.information_update import receipt, stage_failure_reason, stopped
from workflows.ax768.issue_summary import after_kakao_run, summarize_issue
from workflows.ax768.kakao_signal import FAULT_WINDOW, observe_signal
from workflows.ax768.request_parser import kakao_request, manager_name

FAULT_GID = 933325865
COLUMNS = "ABCDEFGHIJKLMNOPQR"
COPY = "ABCDEFGHIJK"
HEADERS = Headers(
    dict(
        zip(
            [f"{c}1" for c in COLUMNS],
            (
                "유심시리얼",
                "전화번호",
                "단말정보(시리얼 넘버)",
                "단말 IMEI값(실데이타)",
                "설치자",
                "설치날짜",
                "설치확인",
                "가입자",
                "보호자",
                "관계",
                "보호자 연락처",
                "비고",
                "고장",
                "수령인",
                "보유자",
                "확인일자",
                "분실사유",
                "지역 구분",
            ),
        )
    )
)
FORMAT = "고장확인/SN/고장 영역 또는 고장확인/SN/고장 영역/사유 형식으로 한 건을 입력해 주세요."
CATEGORIES = {
    "통신": "통신불량",
    "움직임": "움직임센서불량",
    "조도": "조도센서불량",
    "온": "온습도센서불량",
    "습": "온습도센서불량",
}


class Input(TypedDict):
    kakao_version: NotRequired[Literal["1"]]
    source: NotRequired[Literal["kakao"]]
    fault_version: Literal["1"]
    message: str
    manager: str
    received_date: str


class State(Input, total=False):
    issue_summary: str
    subscriber_name: str
    signal_status: str
    signal_checks: int
    signal_window_seconds: int
    serial: str
    status: str
    region: str | None
    response: str
    receipts: dict


def parse_fault(message):
    if not isinstance(message, str) or not 0 < len(message) <= 8000:
        raise ValueError(FORMAT)
    lines = []
    timestamp = r"(?:오전|오후)\s*\d{1,2}:\d{2}"
    for line in unicodedata.normalize("NFKC", message).splitlines():
        line = re.sub(rf"^\s*\[[^\[\]]+\]\s*\[{timestamp}\]\s*", "", line).strip()
        if (
            line
            and not re.fullmatch(timestamp, line)
            and not re.fullmatch(r"고장\s*확인", line)
        ):
            lines.append(line)
    if len(lines) == 1 and "/" in lines[0] and not lines[0].startswith("S/N:"):
        parts = [value.strip() for value in lines[0].split("/")]
        if re.fullmatch(r"고장\s*확인", parts[0]):
            parts = parts[1:]
        if len(parts) not in (2, 3) or not all(parts):
            raise ValueError(FORMAT)
        serial, area = parts[:2]
        reason = parts[-1]
    else:
        fields = {}
        labels = {
            "SN": "serial",
            "시리얼넘버": "serial",
            "고장영역": "area",
            "고장내용": "area",
            "사유": "reason",
            "요청": "action",
        }
        for line in lines:
            label, sep, value = line.partition(":")
            key = labels.get(re.sub(r"[/\s]", "", label.upper()))
            if not key or not sep or key in fields or not value.strip():
                raise ValueError(FORMAT)
            fields[key] = value.strip()
        if fields.get("action", "고장확인").replace(" ", "") != "고장확인":
            raise ValueError(FORMAT)
        serial, area = fields.get("serial", ""), fields.get("area", "")
        reason = fields.get("reason", area)
    if (
        not re.fullmatch(r"(?:[0-9]{4}|[0-9]{8})", serial)
        or len(reason) > 500
        or len(area) > 500
        or re.search(r"취소|보류|예정|미확인|확인\s*전|[?？]", area + " " + reason)
    ):
        raise ValueError(FORMAT)
    matches = {
        category
        for word, category in CATEGORIES.items()
        if word in area or word in reason
    }
    if len(matches) != 1:
        raise ValueError(
            "고장 영역을 통신, 움직임, 조도, 온습도 중 하나로 확인해 주세요."
        )
    return serial, reason, matches.pop()


def row_values(rows, width):
    fields = rows[0] if rows else []
    return [*fields, *([""] * (width - len(fields)))]


async def read_row(table, row, columns, render):
    (data,) = await table.read([f"{columns[0]}{row}:{columns[-1]}{row}"], render)
    return row_values(data, len(columns))


async def available_row(table):
    # A can be empty on existing fault records. Never overwrite data or formulas.
    for start in range(table.start, table.end + 1, 40):
        end = min(start + 39, table.end)
        (rows,) = await table.read([f"A{start}:R{end}"], "FORMULA")
        for offset in range(end - start + 1):
            if offset >= len(rows) or all(v == "" for v in rows[offset]):
                return start + offset
    raise ValueError("고장 기기 탭에 빈 행이 없습니다.")


async def existing_report(table, serial, report):
    rows = await table.matching_rows("C", lambda value: full_serial(value) == serial)
    matches = []
    for row in rows:
        values = await read_row(table, row, COLUMNS, "UNFORMATTED_VALUE")
        if full_serial(values[2]) == serial and all(
            values[COLUMNS.index(c)] == v for c, v in report.items()
        ):
            matches.append(row)
    if len(matches) > 1:
        raise ValueError("고장 기기 탭에 같은 접수 기록이 여러 개 있습니다.")
    return matches[0] if matches else None


@contextmanager
def register_lock():
    # The Agent Server's local jobs/workers share this lock. OS releases it on exit.
    with (Path(tempfile.gettempdir()) / "ax768-fault-register.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(
                "다른 고장 접수 처리 중입니다. 잠시 후 다시 실행해 주세요."
            ) from None
        yield


def grid_row(gid, row):
    return {
        "sheetId": gid,
        "startRowIndex": row - 1,
        "endRowIndex": row,
        "startColumnIndex": 0,
        "endColumnIndex": len(COPY),
    }


async def dropdown_requests(table, row, report):
    # Some empty rows only have the fault dropdown. Reuse the register's own
    # rules for the holder and region if the destination is missing them.
    ranges = [f"{table.title}!M{r}:R{r}" for r in dict.fromkeys((2, row))]
    metadata = await table.client._request(
        "GET",
        params={
            "ranges": ranges,
            "fields": "sheets(properties(sheetId),data(startRow,rowData(values(dataValidation))))",
        },
    )
    (sheet,) = metadata["sheets"]
    if sheet["properties"]["sheetId"] != table.gid:
        raise ValueError("고장 기기 탭의 선택 항목을 확인해 주세요.")
    rules = {}
    for block in sheet["data"]:
        values = (block.get("rowData") or [{}])[0].get("values", [])
        rules[block["startRow"] + 1] = [
            cell.get("dataValidation") for cell in values
        ] + [None] * (6 - len(values))
    requests = []
    for col in "MOR":
        idx = ord(col) - ord("M")
        current = rules[row][idx]
        rule = current or rules[2][idx]
        condition = (rule or {}).get("condition", {})
        if condition.get("type") != "ONE_OF_LIST" or report[col] not in [
            v.get("userEnteredValue") for v in condition.get("values", [])
        ]:
            raise ValueError(
                f"고장 기기 {col}열 선택지에서 {report[col]} 항목을 확인해 주세요."
            )
        if not current:
            column = COLUMNS.index(col)
            requests.append(
                {
                    "setDataValidation": {
                        "range": {
                            **grid_row(table.gid, row),
                            "startColumnIndex": column,
                            "endColumnIndex": column + 1,
                        },
                        "rule": rule,
                    }
                }
            )
    return requests


async def prepare_write(source, src_row, original, target, row, report):
    requests = await dropdown_requests(target, row, report)
    requests.append(
        {
            "copyPaste": {
                "source": grid_row(source.gid, src_row),
                "destination": grid_row(target.gid, row),
                "pasteType": "PASTE_VALUES",
            }
        }
    )
    requests.extend(
        cell_update(target.gid, row, COLUMNS.index(c), v, date_cell=c == "P")
        for c, v in report.items()
    )
    if await read_row(source, src_row, COPY, "UNFORMATTED_VALUE") != original:
        raise ValueError("조회 중 원본 기기 행이 변경되었습니다.")
    if any(v != "" for v in await read_row(target, row, COLUMNS, "FORMULA")):
        raise ValueError("고장 기기 탭의 빈 행이 변경되었습니다. 다시 실행해 주세요.")
    return requests


def report_values(reason, category, manager, received, region):
    return {
        "L": reason,
        "M": category,
        "N": manager,
        "O": manager,
        "P": (received - date(1899, 12, 30)).days,
        "R": region,
    }


async def run(state):
    result = {"region": None, "receipts": {"fault": receipt()}}
    dispatched = False
    try:
        kakao = kakao_request(state)
        if state.get("fault_version") != "1":
            raise ValueError("고장확인 실행 버전을 확인해 주세요.")
        if kakao:
            command = re.fullmatch(
                r"고장\s*확인\s*/\s*([0-9]{4}|[0-9]{8})", state["message"].strip()
            )
            if not command:
                raise ValueError("고장확인/SN 형식으로 기재해 주세요.")
            serial = command[1]
        else:
            serial, reason, category = parse_fault(state["message"])
        manager = manager_name(state["manager"])
        try:
            received = date.fromisoformat(state["received_date"])
            if (
                received.isoformat() != state["received_date"]
                or received > korea_today()
            ):
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError("카톡을 받은 날짜를 확인해 주세요.") from None
        async with (
            asyncio.timeout(480 if kakao else 240),
            httpx.AsyncClient(timeout=20, follow_redirects=False) as http,
        ):
            provider, key = auth_settings()
            token = provider(os.environ[key])
            region, source, src_row, sn = await find_device(http, token, serial)
            result["region"] = region
            observed_row = None
            if kakao:
                observed_row = await read_row(
                    source, src_row, COPY, "UNFORMATTED_VALUE"
                )
                imei = str(observed_row[3]).strip()
                if full_serial(observed_row[2]) != sn or not re.fullmatch(
                    r"[0-9]{15}", imei
                ):
                    raise ValueError("기기 시트의 S/N과 전체 IMEI를 확인해 주세요.")
                result.update(serial=sn, subscriber_name=str(observed_row[7]).strip())
                result.update(await observe_signal(imei, sn, fault=True))
                if (
                    await read_row(source, src_row, COPY, "UNFORMATTED_VALUE")
                    != observed_row
                ):
                    raise ValueError("신호 확인 중 기기 행이 변경되었습니다.")
                if result["signal_status"] == "confirmed":
                    result["receipts"]["fault"] = receipt(
                        "skipped",
                        "기기신호가 확인되어 수정사항이 없습니다.",
                        verified=True,
                    )
                    return {
                        **result,
                        "status": "completed",
                        "response": f"S/N {sn} 신호 확인됨",
                    }
                if (
                    result["signal_status"] != "disconnected"
                    or result["signal_window_seconds"] < FAULT_WINDOW
                ):
                    raise ValueError("3분 연속 통신 신호 미확인을 검증하지 못했습니다.")
                reason, category = "3분 연속 통신 신호 미확인", CATEGORIES["통신"]
            report = report_values(reason, category, manager, received, region)
            target = table_for(http, token, INVENTORY, FAULT_GID, 2, HEADERS)
            with register_lock():
                await target.initialize()
                row = await existing_report(target, sn, report)
                original = await read_row(source, src_row, COPY, "UNFORMATTED_VALUE")
                if full_serial(original[2]) != sn or (
                    observed_row is not None and original != observed_row
                ):
                    raise ValueError("원본 행의 S/N이 변경되었습니다.")
                if row is None:
                    row = await available_row(target)
                    requests = await prepare_write(
                        source, src_row, original, target, row, report
                    )
                    result["receipts"]["fault"] = receipt(rows=[row])
                    dispatched = True
                    await target.client._request(
                        "POST", ":batchUpdate", json={"requests": requests}
                    )
                    detail = "저장 및 값 확인"
                else:
                    detail = "동일한 접수 기록 확인"
                saved = await read_row(target, row, COLUMNS, "UNFORMATTED_VALUE")
                if saved[: len(COPY)] != original or any(
                    saved[COLUMNS.index(c)] != v for c, v in report.items()
                ):
                    raise SheetsError(
                        "고장 기기 행이 원본 기기 정보 또는 고장 접수 내용과 다릅니다."
                    )
                result["receipts"]["fault"] = receipt(
                    "updated",
                    detail,
                    [row],
                    [f"S/N {sn}", category, manager, received.isoformat()],
                    True,
                )
                return {
                    **result,
                    "status": "completed",
                    "response": f"{region} {sn} · {category} · 고장 기기 {row}행 {detail}",
                }
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        SheetsError,
        httpx.RequestError,
        TimeoutError,
        OSError,
    ) as exc:
        return {
            **result,
            **stopped(
                result, "fault", stage_failure_reason(exc, "고장확인"), dispatched
            ),
        }


builder = StateGraph(State, input_schema=Input)
builder.add_node("register_fault", run)
builder.add_edge(START, "register_fault")
builder.add_node("summarize_issue", partial(summarize_issue, workflow="고장확인"))
builder.add_conditional_edges("register_fault", after_kakao_run, ["summarize_issue", END])
builder.add_edge("summarize_issue", END)
graph = builder.compile()
