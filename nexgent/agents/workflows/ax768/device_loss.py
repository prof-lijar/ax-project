"""Register one reported loss across the regional roster, inventory and master."""

import asyncio
import os
import re
import unicodedata
from datetime import date
from functools import partial
from typing import Literal, NotRequired, TypedDict

import httpx
from ax_integrations.ansimk_members import AnsimkMembersClient, MembersError
from ax_integrations.google_sheets import SheetsError
from langgraph.graph import END, START, StateGraph

from workflows.ax768.as_update import korea_today
from workflows.ax768.collection_sheets import (
    case_plan,
    find_roster_matches,
    history,
    installed_device_row,
    inventory_table,
    plan_row,
)
from workflows.ax768.graph import auth_settings
from workflows.ax768.information_update import receipt, stage_failure_reason, stopped
from workflows.ax768.installation_confirmation import CHAT_TIME, confirmation_name
from workflows.ax768.issue_summary import after_run, summarize_issue
from workflows.ax768.member_address import (
    roster_address_matches,
)
from workflows.ax768.member_identity import matching_members
from workflows.ax768.member_note import identity, notes_of
from workflows.ax768.request_parser import REGISTERED_NAME, ROAD, kakao_request
from workflows.ax768.workflow_lock import workflow_lock

STAGES = {
    "roster": "가입자 명부",
    "inventory": "디바이스 설치확인",
    "member": "마스터페이지",
}
ROSTER_HEADERS = {
    "울진": {
        "AH4": "기기분실 상태",
        "AI4": "분실 확인일",
        "AJ4": "교체기기 S/N",
        "AK4": "교체기기 IMEI",
    },
    "영덕": {"AG4": "기기분실 상태"},
    "광명": {"AH3": "분실 기기 S/N", "AI3": "분실일"},
}
TYPO_REPLY = "성함 혹은 주소에서 오탈자가 없는지 확인해주세요. :)"
FORMAT = "기기분실/가입자명/도로명 주소 형식으로 한 명의 요청을 입력해 주세요."


class Input(TypedDict):
    kakao_version: NotRequired[Literal["1"]]
    source: NotRequired[Literal["kakao"]]
    loss_version: Literal["1"]
    message: str
    received_date: str


class State(Input, total=False):
    identity_review: dict
    address_correction: dict
    subscriber_name: str
    status: str
    region: str | None
    response: str
    receipts: dict
    issue_summary: str
    addressee: str


def parse_loss(message):
    if not isinstance(message, str) or not 0 < len(message) <= 8000:
        raise ValueError(FORMAT)
    lines = []
    for line in unicodedata.normalize("NFKC", message).splitlines():
        line = re.sub(rf"^\s*\[[^\[\]]+\]\s*\[{CHAT_TIME}\]\s*", "", line).strip()
        if line and not re.fullmatch(CHAT_TIME, line):
            lines.append(line)
    text = "\n".join(lines)
    if re.search(r"취소|보류|예정|아님|[?？]", text):
        raise ValueError(FORMAT)
    if "/" in text:
        if len(lines) == 2 and re.fullmatch(r"기기\s*분실", lines[0]):
            text = lines[1]
        parts = [p.strip() for p in text.split("/")]
        if len(parts) != 3 or not re.fullmatch(r"기기\s*분실", parts[0]):
            raise ValueError(FORMAT)
        _, name, address = parts
    else:
        fields = {}
        for line in lines:
            if re.fullmatch(r"기기\s*분실", line):
                key, value = "요청", "기기분실"
            else:
                label, _, value = line.partition(":")
                key = {"성명": "이름", "가입자명": "이름", "도로명주소": "주소"}.get(
                    "".join(label.split()), label.strip()
                )
            if (
                key not in {"요청", "이름", "주소"}
                or key in fields
                or not value.strip()
            ):
                raise ValueError(FORMAT)
            fields[key] = value.strip()
        if not re.fullmatch(r"기기\s*분실", fields.get("요청", "")):
            raise ValueError(FORMAT)
        name, address = fields.get("이름", ""), fields.get("주소", "")
    name = name.removesuffix("님")
    if (
        not re.fullmatch(REGISTERED_NAME, name)
        or len(address) > 500
        or "\n" in address
        or len(ROAD.findall(address)) != 1
    ):
        raise ValueError(FORMAT)
    return {"name": name, "address": address}


async def roster_plan(match, day):
    region, table, row = match.region, match.table, match.item["row"]
    table.layout.headers.update(ROSTER_HEADERS[region])
    await table.check_headers()
    if region == "울진":
        # A replacement leaves the original serial on the roster. Its active
        # serial and IMEI remain in AJ/AK even after the loss status is saved.
        prior = await table.cells([f"{col}{row}" for col in ("AH", "AJ", "AK")])
        match.identity.update(prior)
        replacement_sn, replacement_imei = prior[f"AJ{row}"], prior[f"AK{row}"]
        if prior[f"AH{row}"] == "교체완료" or replacement_sn or replacement_imei:
            if (
                prior[f"AH{row}"] not in {"교체완료", "분실접수"}
                or not re.fullmatch(r"(?:\d{4}|\d{8})", str(replacement_sn))
                or not re.fullmatch(r"\d{15}", str(replacement_imei))
            ):
                raise ValueError("교체 기기 S/N 및 IMEI를 확인해 주세요.")
            match.serial, match.item["imei"] = (
                str(replacement_sn),
                str(replacement_imei),
            )
        desired = {"AH": "분실접수", "AI": day}
    elif region == "영덕":
        desired = {"AG": "기기분실"}
    else:
        desired = {"AH": match.serial, "AI": day}
    if not re.fullmatch(r"(?:[0-9]{4}|[0-9]{8})", match.serial):
        raise ValueError("가입자 명부의 분실 기기 S/N을 확인해 주세요.")
    plan = await plan_row(table, row, match.identity, desired, list(desired))
    if region != "영덕" and plan.before[f"AH{row}"] == desired["AH"]:
        check_existing_date(plan.before[f"AI{row}"], day)
    return plan


def check_existing_date(existing, received):
    if existing not in ("", received):
        raise ValueError(
            "기존 분실 접수일과 카톡을 받은 날짜가 다릅니다. 기존 기록을 확인해 주세요."
        )


async def inventory_plan(http, token, match, day, stamp):
    table = await inventory_table(http, token, match.region)
    status, checked, reason = (
        ("N", "O", "P") if match.region == "광명" else ("O", "P", "Q")
    )
    table.layout.headers.update(
        {
            f"{status}1": "기기고장" if match.region == "울진" else "보유자",
            f"{reason}1": "분실사유",
        }
    )
    await table.check_headers()
    row, device, _ = await installed_device_row(table, match.item, match.serial)
    desired = {
        "L": lambda old: history(old, f"가입자 기기 분실/{stamp}"),
        status: "가입자 분실",
        checked: day,
        reason: "가입자분실",
    }
    plan = await plan_row(table, row, device, desired, list(desired))
    if plan.before[f"{status}{row}"] == "가입자 분실":
        check_existing_date(plan.before[f"{checked}{row}"], day)
    return plan


async def member_plan(client, match, line):
    name = match.item["name"]
    lost_name = name + "_기기분실"
    matches = await matching_members(
        await client.search(name), name, match.item["address"], match.region
    )
    if len(matches) != 1:
        raise ValueError(
            "마스터페이지에서 이름과 주소가 일치하는 가입자 한 명을 확인해 주세요."
        )
    selected = identity(matches[0])
    row = await client.detail(selected["member_id"])
    notes = notes_of(row)
    if identity(row) != selected or (
        selected["name"] == lost_name and line not in notes.splitlines()
    ):
        raise ValueError(
            "마스터페이지의 가입자 정보와 기존 분실 접수일을 확인해 주세요."
        )
    desired = history(notes, line)
    if len(desired) > 2000:
        raise ValueError("일반 사항이 2,000자를 초과합니다.")
    return (
        selected,
        notes,
        {**selected, "name": lost_name},
        desired,
        matches[0].get("identity_review"),
    )


async def run(state):
    result = {"region": None, "receipts": {key: receipt() for key in STAGES}}
    input_checked = False
    stage, dispatched = "roster", False
    try:
        kakao = kakao_request(state)
        if kakao:
            result["receipts"] = {
                key: receipt() for key in ("roster", "inventory", "as_update", "member")
            }
        if state.get("loss_version") != "1":
            raise ValueError("기기분실 실행 버전을 확인해 주세요.")
        request = parse_loss(state.get("message"))
        try:
            received = date.fromisoformat(state["received_date"])
            if received.isoformat() != state["received_date"]:
                raise ValueError
        except (KeyError, ValueError, TypeError):
            raise ValueError(
                "요청에 입력한 카톡 수신일이 유효한 날짜가 아닙니다. 원본 메시지의 날짜를 YYYY-MM-DD 형식으로 입력해 주세요."
            ) from None
        if received > korea_today():
            raise ValueError(
                "요청에 입력한 카톡 수신일이 오늘 이후입니다. 원본 메시지의 수신일을 확인해 주세요."
            )
        input_checked = True
        stamp = received.strftime("%Y.%m.%d")
        day = (received - date(1899, 12, 30)).days
        async with (
            asyncio.timeout(480),
            httpx.AsyncClient(timeout=20, follow_redirects=False) as http,
            workflow_lock(
                "device-loss.lock",
                "다른 분실 접수를 처리 중입니다. 잠시 후 다시 실행해 주세요.",
            ),
        ):
            provider, key = auth_settings()
            token = provider(os.environ[key])
            matches = await find_roster_matches(
                http,
                token,
                request,
                roster_address_matches,
                confirmation_name,
                include_device=True,
            )
            if not matches:
                reason = "세 지역 가입자 명부에서 이름과 주소가 모두 일치하는 행을 찾지 못했습니다."
                return {**stopped(result, stage, reason), "response": TYPO_REPLY}
            if len(matches) > 1:
                return stopped(
                    result,
                    stage,
                    "이름과 주소가 일치하는 명부 행이 여러 개입니다. 전체 이름과 상세 주소를 확인해 주세요.",
                )
            match = matches[0]
            result.update(region=match.region, subscriber_name=match.item["name"])
            if match.item.get("address_correction"):
                result["address_correction"] = match.item["address_correction"]
            roster = await roster_plan(match, day)
            stage = "inventory"
            inventory = await inventory_plan(http, token, match, day, stamp)
            plans = [("roster", roster), ("inventory", inventory)]
            if kakao:
                stage = "as_update"

                async def collection_cases():
                    return await case_plan(
                        http,
                        token,
                        match.region,
                        match.item,
                        day,
                        issue="기기회수",
                        outcome="회수불가-분실",
                        preserve_closed=True,
                        address_matches=roster_address_matches,
                    )

                plans.append(("as_update", await collection_cases()))
            stage = "member"
            client = AnsimkMembersClient.from_env(http)
            await client.login()
            selected, notes, renamed, desired, review = await member_plan(
                client, match, f"{stamp} 기기분실"
            )
            if review:
                result["identity_review"] = review
            for stage, plan in plans:
                dispatched = False
                if stage == "as_update":
                    fresh = await collection_cases()
                    if plan.rows != fresh.rows or plan.identity != fresh.identity:
                        raise ValueError(
                            "조회 중 분실로 처리할 AS 건이 변경되었습니다."
                        )
                    if not plan.rows:
                        result["receipts"][stage] = receipt(
                            "skipped",
                            "해당 분실 접수로 처리할 기기회수 AS 건이 없습니다.",
                            verified=True,
                        )
                        continue
                await plan.recheck()
                result["receipts"][stage] = receipt(rows=plan.rows, changes=plan.labels)
                if plan.changes:
                    dispatched = True
                    await plan.table.write(plan.before, plan.changes)
                    await plan.verify_identity()
                result["receipts"][stage] = receipt(
                    "updated", "시트 값 확인", plan.rows, plan.labels, True
                )
            stage, dispatched = "member", False
            member_id = selected["member_id"]
            labels = ["가입자명", "일반 사항"]
            result["receipts"][stage] = receipt(rows=[member_id], changes=labels)
            row = await client.detail(member_id)
            if identity(row) != selected or notes_of(row) != notes:
                raise ValueError("저장 직전에 가입자 정보가 변경되었습니다.")
            if selected != renamed or notes != desired:
                dispatched = True
                await client.close_member(member_id, renamed["name"], desired)
                row = await client.detail(member_id)
                if identity(row) != renamed or notes_of(row) != desired:
                    raise ValueError("가입자명과 일반 사항 저장을 확인하지 못했습니다.")
            result["receipts"][stage] = receipt(
                "updated", "마스터페이지 저장 확인", [member_id], labels, True
            )
            return {
                **result,
                "status": "completed",
                "response": "기기분실 기록을 확인했습니다.",
                "addressee": request["name"],
            }
    except (
        ValueError,
        KeyError,
        TypeError,
        MembersError,
        SheetsError,
        httpx.HTTPError,
        OSError,
    ) as exc:
        return {
            **result,
            **stopped(
                result,
                stage,
                stage_failure_reason(
                    exc, STAGES.get(stage, "AS") if input_checked else "요청 입력"
                ),
                dispatched,
            ),
        }


builder = StateGraph(State, input_schema=Input)
builder.add_node("loss", run)
builder.add_edge(START, "loss")
builder.add_node("summarize_issue", partial(summarize_issue, workflow="기기분실"))
builder.add_conditional_edges("loss", after_run, ["summarize_issue", END])
builder.add_edge("summarize_issue", END)
graph = builder.compile()
