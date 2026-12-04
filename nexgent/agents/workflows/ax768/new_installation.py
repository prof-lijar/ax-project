"""Register a reviewed consent form and prepare a guardian guide for the frontend."""

import asyncio
import os
from dataclasses import replace
from functools import partial
from typing import Literal, TypedDict

import httpx
from ax_integrations.ansimk import AnsimkClient, AnsimkError
from ax_integrations.ansimk_members import AnsimkMembersClient, MembersError
from ax_integrations.google_sheets import SheetsError
from langgraph.graph import END, START, StateGraph

from workflows.ax768.as_update import korea_today
from workflows.ax768.collection_member import same_serial
from workflows.ax768.graph import auth_settings
from workflows.ax768.information_update import receipt, stage_failure_reason, stopped
from workflows.ax768.installation_address import resolve_installation_address
from workflows.ax768.installation_consent import corrected_consent, parse_consent
from workflows.ax768.issue_summary import after_run, summarize_issue
from workflows.ax768.master_postcode import resolve_parcel
from workflows.ax768.new_installation_master import (
    preflight,
    register_master,
)
from workflows.ax768.new_installation_sheets import (
    apply_sheet,
    plan_inventory,
    plan_roster,
)
from workflows.ax768.new_installation_sms import message_text
from workflows.ax768.workflow_lock import workflow_lock

STAGES = {
    "roster": "가입자명부",
    "inventory": "디바이스 설치확인",
    "member": "마스터페이지",
}


class Input(TypedDict):
    installation_version: Literal["4"]
    message: str
    manager: str
    received_date: str


class State(Input, total=False):
    identity_review: dict
    address_correction: dict
    status: str
    response: str
    region: str | None
    receipts: dict
    issue_summary: str
    guardian_count: int
    sms: dict
    signal_status: Literal["confirmed", "disconnected", "unverified", "not_checked"]


def registration_lock():
    return workflow_lock(
        "new-installation.lock",
        "다른 신규설치 접수 처리 중입니다. 잠시 후 다시 실행해 주세요.",
    )


SIGNAL_RETRY_WINDOW = 10.0


async def check_signal(client, imei, serial, deadline):
    try:
        async with asyncio.timeout_at(deadline):
            if serial is None:
                ping = await client.ping(imei, require_serial=False)
            else:
                ping = await client.ping(imei)
        if ping["imei"] != imei or (
            serial is not None and not same_serial(serial, ping["sn"])
        ):
            return "unverified"
        if ping["connected"] is False:
            return "disconnected"
        if ping["connected"] is True and ping["fresh"] is True:
            return "confirmed"
    except (AnsimkError, httpx.HTTPError, OSError, KeyError, ValueError, TypeError):
        pass
    return "unverified"


async def installation_signal(imei, serial):
    """Retry only the signal observation before allowing the first registration write."""
    loop = asyncio.get_running_loop()
    async with httpx.AsyncClient(timeout=35, follow_redirects=False) as http:
        client = AnsimkClient.from_env(http)
        status = await check_signal(client, imei, serial, loop.time() + 35)
        if status == "confirmed":
            return status

        start = loop.time()
        slot = SIGNAL_RETRY_WINDOW / 3
        for index in range(3):
            due = start + index * slot
            if index:
                await asyncio.sleep(max(0, due - loop.time()))
            if loop.time() >= start + SIGNAL_RETRY_WINDOW:
                break
            status = await check_signal(client, imei, serial, due + slot)
            if status == "confirmed":
                break
    return status


async def run(state):
    result = {"region": None, "receipts": {k: receipt() for k in STAGES}}
    input_checked = False
    signal = "not_checked"
    guardian_count = 0
    stage = "roster"
    dispatched = False

    def dispatch():
        nonlocal dispatched
        dispatched = True

    try:
        if state.get("installation_version") != "4":
            raise ValueError("가입자신규설치 실행 버전을 확인해 주세요.")
        form = parse_consent(
            state["message"], state["manager"], state["received_date"], korea_today()
        )
        input_checked = True
        result["region"] = form.region or None
        guardian_count = len(form.guardians)
        async with (
            asyncio.timeout(480),
            httpx.AsyncClient(timeout=20, follow_redirects=False) as http,
            registration_lock(),
        ):
            client = AnsimkMembersClient.from_env(http)
            if form.parcels:
                stage = "member"
                form = await resolve_parcel(client, form)
            stage = "roster"
            submitted_address = form.base_address
            form = await resolve_installation_address(form)
            result["region"] = form.region or None
            guide = await asyncio.to_thread(message_text, form)
            if form.verified_address and form.base_address != submitted_address:
                result["address_correction"] = {
                    "original": submitted_address,
                    "corrected": form.base_address,
                    "reason": "카카오맵의 유일한 주소 검색 결과로 지역과 도로명 주소를 확인했습니다.",
                }
            provider, key = auth_settings()
            token = provider(os.environ[key])
            stage = "inventory"
            inventory, imei, assigned, serial = await plan_inventory(http, token, form)
            # Use the inventory's full identity for every downstream check and write.
            form = replace(form, serial=serial)
            stage = "roster"
            roster = await plan_roster(
                http, token, form, imei, inventory_assigned=assigned
            )
            if roster.address_correction:
                form = corrected_consent(form, roster.address_correction)
                result["address_correction"] = roster.address_correction
            stage = "member"
            await client.login()
            road, device_id, review = await preflight(client, http, form)
            if review:
                result["identity_review"] = review
            stage = "inventory"
            signal = await installation_signal(str(imei), form.serial)
            if signal != "confirmed":
                reason = (
                    "기기신호 확인되지 않습니다. 전원 어댑터 연결을 재확인해주세요."
                    if signal == "disconnected"
                    else "기기 신호 조회 결과를 검증할 수 없습니다. 기기 일련번호와 신호 조회 상태를 확인해 주세요."
                )
                raise ValueError(reason)
            await inventory.recheck()
            sheets_dispatched = False
            for stage, plan in (("roster", roster), ("inventory", inventory)):
                dispatched = False
                result["receipts"][stage] = receipt(rows=plan.rows)
                await apply_sheet(plan, dispatch)
                sheets_dispatched |= dispatched
                reason = "시트 값 확인"
                if roster.device_formulas:
                    if stage == "roster":
                        reason = "가입자 정보 저장 및 기기 수식 보존 확인"
                    else:
                        # Derived roster values depend on this inventory write.
                        # Keep the API's ordered stage receipts: inventory is only
                        # complete once its dependent lookups are verified too.
                        dispatched = sheets_dispatched
                        await roster.verify_devices()
                        reason = "시트 값 및 명부 기기 수식 결과 확인"
                result["receipts"][stage] = receipt(
                    "updated", reason, plan.rows, plan.labels, True
                )
            stage = "member"
            dispatched = False
            member = await register_master(client, form, road, device_id, dispatch)
            result["receipts"][stage] = receipt(
                "updated",
                "가입자, 기기 설치 및 보호자 연결 확인",
                [member],
                [
                    f"디바이스 정보 S/N {form.serial} 기기 배정 및 설치장소 집 확인",
                    "가입자·보호자 관계 확인",
                ],
                True,
            )
    except (
        MembersError,
        SheetsError,
        httpx.HTTPError,
        OSError,
        TimeoutError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as exc:
        return {
            **stopped(
                result,
                stage,
                stage_failure_reason(
                    exc, STAGES[stage] if input_checked else "요청 입력"
                ),
                dispatched,
            ),
            "signal_status": signal,
            "guardian_count": guardian_count,
            "sms": {"should_send": False, "recipients": [], "title": "", "text": ""},
        }

    return {
        **result,
        "signal_status": signal,
        "guardian_count": guardian_count,
        "sms": {
            "should_send": True,
            "recipients": [g.mobile for g in form.guardians],
            "title": "안심지키미 기기 설치 안내",
            "text": guide,
        },
        "status": "completed",
        "response": f"{form.region} 가입자 신규설치 등록을 완료했습니다.",
    }


builder = StateGraph(State, input_schema=Input)
builder.add_node("new_installation", run)
builder.add_edge(START, "new_installation")
builder.add_node("summarize_issue", partial(summarize_issue, workflow="신규설치"))
builder.add_conditional_edges("new_installation", after_run, ["summarize_issue", END])
builder.add_edge("summarize_issue", END)
graph = builder.compile()
