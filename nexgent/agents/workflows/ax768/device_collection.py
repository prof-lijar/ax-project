"""Operator-selected service termination from the AX768 collection scenario."""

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
from workflows.ax768.collection_command import REASONS, collection_command
from workflows.ax768.collection_member import apply_member, check_member, prepare_member
from workflows.ax768.collection_sheets import case_plan, inventory_plan, roster_plan
from workflows.ax768.graph import auth_settings
from workflows.ax768.information_update import receipt, stage_failure_reason, stopped
from workflows.ax768.issue_summary import after_kakao_run, summarize_issue
from workflows.ax768.request_parser import (
    REGISTERED_NAME,
    ROAD,
    kakao_request,
)

STAGES = ("roster", "inventory", "member", "as_update")


class Input(TypedDict):
    kakao_version: NotRequired[Literal["1"]]
    source: NotRequired[Literal["kakao"]]
    collection_version: Literal["1"]
    message: str
    manager: NotRequired[str]
    collection_command_version: NotRequired[Literal["2"]]
    faulty: NotRequired[bool]
    received_date: NotRequired[str | None]


class State(Input, total=False):
    identity_review: dict
    address_correction: dict
    issue_summary: str
    subscriber_name: str
    collection_target: dict
    status: str
    region: str | None
    response: str
    receipts: dict


def parse_collection(message, *, kakao=False):
    text = unicodedata.normalize("NFKC", message).strip()
    if kakao:
        return collection_command(text)
    if "/" in text and "\n" not in text:
        try:
            return collection_command(text)
        except ValueError:
            # The workbench also accepts a free-text reason in its historical final slot.
            if any("".join(field.split()) in REASONS for field in text.split("/")):
                raise
    if (
        not 0 < len(text) <= 8000
        or len(ROAD.findall(text)) != 1
        or len(re.findall(r"기기\s*회수", text)) != 1
    ):
        raise ValueError(
            "한 가입자의 기기회수 요청, 이름, 도로명 주소를 확인해 주세요."
        )
    if re.search(
        r"취소|보류|예정|미회수|미완료|하지\s*마|아님|하지\s*않|안\s*(?:함|했|됨)|회수\s*(?:필요|요청|전\b)|[?？]",
        text,
    ):
        raise ValueError("기기회수가 완료된 요청인지 확인해 주세요.")
    # Local OCR can supply labeled identity lines alongside the typed action.
    if re.search(r"^(?:이름|성명|가입자명)\s*:", text, re.MULTILINE):
        fields = {}
        for line in filter(None, (line.strip() for line in text.splitlines())):
            if re.fullmatch(r"기기\s*회수", line):
                continue
            field = re.fullmatch(
                r"(이름|성명|가입자명|도로명 주소|주소|사유|요청)\s*:\s*(.+)", line
            )
            if not field:
                raise ValueError(
                    "인식된 문장에서 한 가입자의 이름·주소·회수 요청을 확인해 주세요."
                )
            key = {"성명": "이름", "가입자명": "이름", "도로명 주소": "주소"}.get(
                field[1], field[1]
            )
            if key in fields or (
                key == "요청" and not re.fullmatch(r"기기\s*회수", field[2])
            ):
                raise ValueError("인식된 요청에 중복되거나 다른 작업이 있습니다.")
            fields[key] = field[2].strip()
        if not re.search(r"^(?:요청\s*:\s*)?기기\s*회수$", text, re.MULTILINE):
            raise ValueError("기기회수 요청을 확인해 주세요.")
        text = "/".join(["기기회수", fields.get("이름", ""), fields.get("주소", "")])
        if fields.get("사유"):
            text += "/" + fields["사유"]
    # The scenario contains both action/name/address and address,name님 action reason.
    slash = re.fullmatch(
        rf"기기\s*회수\s*/\s*({REGISTERED_NAME})(?:님)?\s*/\s*([^/\n]+)(?:/([^/\n]*))?",
        text,
    )
    if slash:
        name, address, reason = slash.groups()
    else:
        match = re.fullmatch(
            rf"([^,\n]+?)\s*[,\n]\s*({REGISTERED_NAME})(?:님)?\s+기기\s*회수(.*)",
            text,
            re.DOTALL,
        )
        if not match:
            raise ValueError(
                "기기회수/가입자명/도로명 주소 또는 주소, 가입자명님 기기회수 사유 형식으로 입력해 주세요."
            )
        address, name, reason = match.groups()
    address = address.strip()
    if (
        not ROAD.search(address)
        or len(address) > 500
        or (reason and ("\n" in reason.strip() or re.search(r"[가-힣_]{2,}님", reason)))
    ):
        raise ValueError("한 가입자의 주소와 회수 사유를 확인해 주세요.")
    return {
        "name": name.removesuffix("님"),
        "address": address,
        "reason": (reason or "").strip(),
    }


async def run(state):
    result = {"region": None, "receipts": {k: receipt() for k in STAGES}}
    stage = "roster"
    dispatched = False

    def dispatch():
        nonlocal dispatched
        dispatched = True

    try:
        kakao = kakao_request(state)
        if state.get("collection_version") != "1":
            raise ValueError("기기회수 실행 정보를 확인해 주세요.")
        request = parse_collection(state["message"], kakao=kakao)
        today = korea_today()
        raw_date = state.get("received_date")
        received = today
        if raw_date not in (None, ""):
            try:
                received = date.fromisoformat(raw_date)
                if received.isoformat() != raw_date or received > today:
                    raise ValueError
            except (TypeError, ValueError):
                raise ValueError(
                    "카톡 수신일을 오늘 이하의 YYYY-MM-DD 날짜로 확인해 주세요."
                ) from None
        async with (
            asyncio.timeout(480),
            httpx.AsyncClient(timeout=20, follow_redirects=False) as http,
        ):
            provider, key = auth_settings()
            token = provider(os.environ[key])
            client = None
            member = None
            reason = request["reason"] if request["reason"] in REASONS.values() else ""

            async def resolve_missing_serial(region, item):
                nonlocal client, member, stage
                stage = "member"
                result.update(region=region, subscriber_name=item["name"])
                client = AnsimkMembersClient.from_env(http)
                await client.login()
                member = await prepare_member(
                    client, region, item, None, today, None, reason=reason
                )
                if not item["imei"] and member.device_imei:
                    item["imei"] = member.device_imei
                stage = "roster"
                return member.sn

            region, item, sn, note, day, roster = await roster_plan(
                http,
                token,
                request,
                today,
                resolve_missing_serial=resolve_missing_serial,
                received_date=received,
            )
            result.update(region=region, subscriber_name=item["name"])
            if item.get("address_correction"):
                result["address_correction"] = item["address_correction"]
            stage = "inventory"
            full_sn, inventory = await inventory_plan(
                http,
                token,
                region,
                item,
                sn,
                note,
                day,
            )
            roster.bind_device(full_sn, inventory.identity[f"D{inventory.rows[0]}"])
            if request.get("serial") and not full_sn.endswith(request["serial"]):
                raise ValueError("조회 중 설치 기기의 전체 S/N이 변경되었습니다.")
            if kakao and not request["name"]:
                result["collection_target"] = {
                    "query": request["address"] or request["serial"],
                    "row": item["row"],
                    "serial": full_sn,
                }
            stage = "member"
            if member is None:
                client = AnsimkMembersClient.from_env(http)
                await client.login()
                member = await prepare_member(
                    client, region, item, full_sn, today, sn, reason=reason
                )
            else:
                # The fallback was resolved before sheet preflight. Pin that
                # member/device/guardian snapshot and recheck it before any write.
                await check_member(
                    client, member, installed=True, guardians=member.guardians
                )
            if member.identity_review:
                result["identity_review"] = member.identity_review
            for stage, plan in (("roster", roster), ("inventory", inventory)):
                dispatched = False
                await plan.recheck()
                if plan.changes:
                    result["receipts"][stage] = receipt(
                        rows=plan.rows, changes=plan.labels
                    )
                    dispatch()
                    await plan.table.write(plan.before, plan.changes)
                    await plan.verify_identity()
                result["receipts"][stage] = receipt(
                    "updated", "시트 값 확인", plan.rows, plan.labels, True
                )
            stage = "member"
            dispatched = False
            changes = []
            result["receipts"][stage] = receipt(rows=[member.member_id])
            result["receipts"][stage]["changes"] = changes
            await apply_member(client, member, changes, dispatch)
            result["receipts"][stage] = receipt(
                "updated", "마스터페이지 처리 확인", [member.member_id], changes, True
            )
            # AS is a separate record. A read or write failure there must not
            # prevent the already verified service termination above.
            stage = "as_update"
            dispatched = False
            cases = await case_plan(http, token, region, item, day)
            if not cases.rows:
                result["receipts"][stage] = receipt(
                    "skipped", "해당 가입자의 기기회수 AS 건이 없습니다.", verified=True
                )
            else:
                await cases.recheck()
                if cases.changes:
                    result["receipts"][stage] = receipt(
                        rows=cases.rows, changes=cases.labels
                    )
                    dispatch()
                    await cases.table.write(cases.before, cases.changes)
                    await cases.verify_identity()
                result["receipts"][stage] = receipt(
                    "updated", "시트 값 확인", cases.rows, cases.labels, True
                )
            return {
                **result,
                "status": "completed",
                "response": f"{item['name']}님 기기회수 및 서비스 종료 처리를 확인했습니다.",
            }
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        MembersError,
        SheetsError,
        TimeoutError,
    ) as exc:
        return {
            **result,
            **stopped(
                result,
                stage,
                stage_failure_reason(
                    exc,
                    {
                        "roster": "가입자 명부",
                        "inventory": "디바이스 설치확인",
                        "as_update": "AS",
                        "member": "마스터페이지",
                    }[stage],
                ),
                dispatched,
            ),
        }


builder = StateGraph(State, input_schema=Input)
builder.add_node("collection", run)
builder.add_edge(START, "collection")
builder.add_node("summarize_issue", partial(summarize_issue, workflow="기기회수"))
builder.add_conditional_edges("collection", after_kakao_run, ["summarize_issue", END])
builder.add_edge("summarize_issue", END)
graph = builder.compile()
