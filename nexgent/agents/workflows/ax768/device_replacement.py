"""AX768 operator-selected device replacement with continuing service."""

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
from workflows.ax768.collection_sheets import case_plan
from workflows.ax768.graph import auth_settings
from workflows.ax768.information_update import receipt, stage_failure_reason, stopped
from workflows.ax768.issue_summary import after_kakao_run, summarize_issue
from workflows.ax768.kakao_signal import observe_signal
from workflows.ax768.replacement_member import apply_swap, prepare_swap
from workflows.ax768.replacement_sheets import (
    replacement_address,
    replacement_roster_plan,
    resolve_roster,
    transfer_plan,
)
from workflows.ax768.request_parser import REGISTERED_NAME, kakao_request

STAGES = {
    "roster": "가입자 명부",
    "inventory": "디바이스 설치확인",
    "as_update": "AS",
    "member": "마스터페이지",
}
FORMAT = "가입자명, 주소, 교체 S/N(숫자 1~8자리)을 각각 한 번씩 입력해 주세요."
SERIAL = re.compile(r"[0-9]{1,8}")
ADDRESS_NUMBER = re.compile(r"(?:로|길|[가-힣A-Za-z0-9]+(?:리|동|읍|면))\s*\d")


class Input(TypedDict):
    kakao_version: NotRequired[Literal["1"]]
    source: NotRequired[Literal["kakao"]]
    replacement_version: Literal["1"]
    message: str
    # Legacy sender metadata is accepted but never used for inventory ownership.
    manager: NotRequired[str | None]


class State(Input, total=False):
    identity_review: dict
    address_correction: dict
    issue_summary: str
    subscriber_name: str
    signal_status: str
    signal_checks: int
    signal_window_seconds: int
    status: str
    region: str | None
    response: str
    receipts: dict


def parse_replacement(message):
    text = unicodedata.normalize("NFKC", message).strip()
    if not 0 < len(text) <= 8000 or re.search(
        r"취소|보류|예정|미완료|하지\s*마|하지\s*않|[?？]", text
    ):
        raise ValueError(FORMAT)
    if "/" in text and ":" not in text and "\n" not in text:
        parts = [p.strip() for p in text.split("/")]
        actions = [p for p in parts if re.fullmatch(r"기기\s*교체", p)]
        if len(actions) > 1 or any(p in {"기기회수", "기기분실"} for p in parts):
            raise ValueError(FORMAT)
        if actions:
            parts.remove(actions[0])
        if len(parts) == 4:
            # The workbench also accepts name/address/reason/serial.
            parts = [parts[0], parts[1], parts[3]]
        if len(parts) != 3:
            raise ValueError(FORMAT)
        names = [
            p for p in parts if re.fullmatch(REGISTERED_NAME, p.removesuffix("님"))
        ]
        addresses = [p for p in parts if ADDRESS_NUMBER.search(p)]
        serials = [p for p in parts if SERIAL.fullmatch(p)]
        if len(names) != 1 or len(addresses) != 1 or len(serials) != 1:
            raise ValueError(FORMAT)
        name, address, sn = names[0], addresses[0], serials[0]
    else:
        fields = {}
        labels = {
            "이름": "name",
            "성명": "name",
            "가입자명": "name",
            "주소": "address",
            "도로명주소": "address",
            "교체SN": "sn",
            "교체된SN": "sn",
            "새SN": "sn",
            "SN": "sn",
            "사유": "reason",
            "요청": "action",
        }
        for line in filter(None, (line.strip() for line in text.splitlines())):
            if re.fullmatch(r"기기\s*교체", line):
                key, value = "action", "기기교체"
            else:
                label, sep, value = line.partition(":")
                key = labels.get(re.sub(r"[/\s]", "", label.upper()))
                if not sep or not key:
                    raise ValueError(FORMAT)
            if key in fields or not value.strip():
                raise ValueError(FORMAT)
            fields[key] = value.strip()
        if re.sub(r"\s", "", fields.get("action", "기기교체")) != "기기교체":
            raise ValueError(FORMAT)
        address, name, sn = (fields.get(k, "") for k in ("address", "name", "sn"))
    name = name.removesuffix("님")
    if (
        not re.fullmatch(REGISTERED_NAME, name)
        or not SERIAL.fullmatch(sn)
        or not ADDRESS_NUMBER.search(address)
        or len(address) > 500
    ):
        raise ValueError(FORMAT)
    return {"name": name, "address": address, "new_sn": sn.zfill(8)}


async def run(state):
    result = {"region": None, "receipts": {key: receipt() for key in STAGES}}
    stage = "roster"
    dispatched = False

    def dispatch():
        nonlocal dispatched
        dispatched = True

    try:
        kakao = kakao_request(state)
        request = parse_replacement(state["message"])
        if state.get("replacement_version") != "1":
            raise ValueError("기기교체 실행 버전을 확인해 주세요.")
        today = korea_today()
        day = (today - date(1899, 12, 30)).days
        stamp = today.strftime("%y.%m.%d")
        async with (
            asyncio.timeout(480),
            httpx.AsyncClient(timeout=20, follow_redirects=False) as http,
        ):
            provider, key = auth_settings()
            token = provider(os.environ[key])
            resolved = await resolve_roster(http, token, request)
            region, item, old_sn = resolved.region, resolved.item, resolved.serial
            result["region"] = region
            result["subscriber_name"] = item["name"]
            if item.get("address_correction"):
                result["address_correction"] = item["address_correction"]
            new_sn = request["new_sn"]
            stage = "inventory"
            old_full, new_full, new_imei, inventory = await transfer_plan(
                http, token, region, item, old_sn, new_sn, stamp, day
            )
            if kakao:
                result.update(await observe_signal(new_imei))
                if result["signal_status"] != "confirmed":
                    return {
                        **result,
                        "status": "blocked",
                        "response": "교체 기기신호가 확인되지 않아 반영을 보류했습니다.",
                    }
            stage = "roster"
            roster = await replacement_roster_plan(resolved, new_sn, new_imei, today)
            stage = "as_update"

            async def cases():
                return await case_plan(
                    http,
                    token,
                    region,
                    item,
                    day,
                    issue="기기교체",
                    outcome="기기교체완료",
                    address_matches=replacement_address,
                )

            as_plan = await cases()
            stage = "member"
            client = AnsimkMembersClient.from_env(http)
            await client.login()
            line = f"{stamp} [현지관리자 방문] 기기교체/{old_sn} -> {new_sn}"
            swap = await prepare_swap(
                client, region, item, old_full, new_full, new_imei, line
            )
            if swap.identity_review:
                result["identity_review"] = swap.identity_review
            stage = "inventory"
            # Check the pending inventory transfer before any regional write.
            # 광명 also writes the roster, so a stale installer must not leave
            # a roster-only replacement receipt.
            await inventory.recheck()
            stage = "roster"
            for stage, plan in (
                ("roster", roster),
                ("inventory", inventory),
                ("as_update", as_plan),
            ):
                dispatched = False
                if stage == "as_update":
                    current = await cases()
                    if current.rows != plan.rows or current.identity != plan.identity:
                        raise ValueError("조회 중 교체 AS 대상이 변경되었습니다.")
                if plan.rows:
                    await plan.recheck()
                if not plan.rows:
                    reason = (
                        "해당 기기교체 AS 건이 없습니다."
                        if stage == "as_update"
                        else "반영할 대상 행이 없습니다."
                    )
                    result["receipts"][stage] = receipt(
                        "skipped", reason, verified=True
                    )
                    continue
                result["receipts"][stage] = receipt(rows=plan.rows, changes=plan.labels)
                if plan.changes:
                    dispatch()
                    await plan.table.write(plan.before, plan.changes)
                    await plan.verify_identity()
                result["receipts"][stage] = receipt(
                    "updated", "시트 값 확인", plan.rows, plan.labels, True
                )
            stage = "member"
            dispatched = False
            r = receipt(rows=[swap.identity["member_id"]])
            result["receipts"][stage] = r
            await apply_swap(client, swap, r["changes"], dispatch)
            r.update(
                status="updated", verified=True, reason="교체 기기 및 일반 사항 확인"
            )
            return {
                **result,
                "status": "completed",
                "response": f"{item['name']}님 기기교체 {old_sn} → {new_sn} 및 새 기기 설치를 확인했습니다.",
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
                result, stage, stage_failure_reason(exc, STAGES[stage]), dispatched
            ),
        }


builder = StateGraph(State, input_schema=Input)
builder.add_node("replacement", run)
builder.add_edge(START, "replacement")
builder.add_node("summarize_issue", partial(summarize_issue, workflow="기기교체"))
builder.add_conditional_edges("replacement", after_kakao_run, ["summarize_issue", END])
builder.add_edge("summarize_issue", END)
graph = builder.compile()
