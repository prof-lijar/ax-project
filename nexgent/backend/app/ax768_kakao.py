"""Dispatch the single-message commands in the Kakao reply worksheet."""

import re
import unicodedata
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from app import ax768_information, ax768_workflow
from app.ax768_collection_command import collection_command


class KakaoInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    source: Literal["kakao"]
    workflow_id: Literal[
        "auto",
        "new_installation",
        "device_adjustment_power",
        "information_update",
        "installation_confirmation",
        "device_collection",
        "device_replacement",
        "device_loss",
        "fault_confirmation",
    ] = "auto"
    message: str = Field(min_length=1, max_length=8000)
    manager: str | None = Field(default=None, max_length=100)
    received_date: str | None = Field(default=None, max_length=10)


ACTIONS = {
    "정보수정": "information_update",
    "정보변경": "information_update",
    "정보확인&수정": "information_update",
    "보호자추가": "information_update",
    "보호자수정": "information_update",
    "보호자관계수정": "information_update",
    "기기교체": "device_replacement",
    "기기회수": "device_collection",
    "기기분실": "device_loss",
    "설치확인": "installation_confirmation",
    "고장확인": "fault_confirmation",
}
VERSION = {
    "information_update": ("information_version", "2"),
    "installation_confirmation": ("confirmation_version", "1"),
    "device_collection": ("collection_version", "1"),
    "device_replacement": ("replacement_version", "1"),
    "device_loss": ("loss_version", "1"),
    "fault_confirmation": ("fault_version", "1"),
}
SERVICE_STAGES = ("roster", "inventory", "as_update", "member")
STAGES = {
    "information_update": ("roster", "inventory", "as_update", "member_note"),
    "device_collection": ("roster", "inventory", "member", "as_update"),
    "device_replacement": SERVICE_STAGES,
    "device_loss": SERVICE_STAGES,
    "fault_confirmation": ("fault",),
}
LABELS = {
    "roster": "가입자 명부 시트 수정",
    "inventory": "디바이스 설치 시트 수정",
    "member": "마스터페이지 반영",
    "as_update": "AS 시트 기재",
    "member_note": "마스터페이지 정보 수정",
    "fault": "디바이스 설치 시트 수정",
}
NAME = re.compile(r"[가-힣]{2,10}(?:_[가-힣]{2,10})?")
SERIAL = re.compile(r"(?:[0-9]{4}|[0-9]{8})")
REPLACEMENT_SERIAL = re.compile(r"[0-9]{1,8}")
INFO_FIELDS = {"연락처", "생년월일", "이름", "성별"}
NO_SMS = {"should_send": False, "recipients": [], "title": "", "text": ""}


def command(message):
    text = unicodedata.normalize("NFKC", message).strip()
    fields = [field.strip() for field in text.split("/")]
    nested_guardian_add = (
        len(fields) == 7
        and fields[0].replace(" ", "") == "정보수정"
        and fields[1].replace(" ", "") == "보호자추가"
    )
    # Move its action to the front for dispatch; the graph receives the original text.
    actions = [i for i, field in enumerate(fields) if "".join(field.split()) in ACTIONS]
    if len(actions) == 1 and "".join(fields[actions[0]].split()) in {"기기교체", "기기회수"}:
        fields.insert(0, fields.pop(actions[0]))
    action = "".join(fields[0].split())
    workflow = ACTIONS.get(action)
    if (
        not workflow
        or (len(text.splitlines()) != 1 and workflow != "information_update")
        or not all(fields)
        or any(
            "".join(field.split()) in ACTIONS
            for index, field in enumerate(fields[1:], 1)
            if not (nested_guardian_add and index == 1)
        )
        or re.search(r"취소|보류|예시|예정|하지\s*(?:마|않)|[?]", text)
    ):
        return None
    if workflow == "device_collection":
        try:
            parsed = collection_command(text)
        except ValueError:
            return None
        return workflow, fields, parsed["name"]
    if workflow == "fault_confirmation":
        return (
            (workflow, fields, "")
            if len(fields) == 2 and SERIAL.fullmatch(fields[1])
            else None
        )
    if workflow == "information_update":
        if len(text.splitlines()) > 1:
            head = [part.strip() for part in text.splitlines()[0].split("/")]
            if len(head) != 3 or not all(head):
                return None
            name = head[1]
        elif nested_guardian_add:
            name = fields[2]
        elif action == "보호자관계수정" and len(fields) == 4:
            name = fields[1]
        elif (action.startswith("정보") and len(fields) == 5
              and NAME.fullmatch(fields[1])
              and re.search(r"(?:로|길)\s*\d+", fields[2])):
            name = fields[1]
        elif (
            action.startswith("보호자")
            and len(fields) == 6
            or (
                action.startswith("정보")
                and len(fields) == 5
                and (
                    fields[1] in INFO_FIELDS
                    or re.fullmatch(r"[가-힣A-Za-z0-9·._-]{2,50}", "".join(fields[1].split()))
                )
            )
        ):
            name = fields[1] if action == "보호자추가" and NAME.fullmatch(fields[1]) else fields[2]
        elif action.startswith("정보") and len(fields) == 4:
            name = fields[2] if fields[1] == "주소" else fields[1]
        elif (
            action.startswith("정보")
            and len(fields) >= 7
            and len(fields) % 2 == 1
            and re.search(r"(?:로|길)\s*\d+", fields[2])
        ):
            name = fields[1]
        else:
            return None
    elif workflow == "device_replacement":
        args = fields[1:]
        names = [part for part in args if NAME.fullmatch(part.removesuffix("님"))]
        if len(args) != 3 or len(names) != 1 or sum(bool(REPLACEMENT_SERIAL.fullmatch(part)) for part in args) != 1:
            return None
        name = names[0]
    else:
        if len(fields) != 3:
            return None
        name = fields[1]
    name = name.removesuffix("님")
    return (workflow, fields, name) if NAME.fullmatch(name) else None


def envelope(workflow, status, reply):
    return {
        "workflow_id": workflow,
        "api_version": "1",
        "status": status,
        "verified": status == "completed",
        "response": reply,
        "kakao-reply": reply,
        "sms": NO_SMS,
    }


def named(value, requested):
    if not isinstance(value, str):
        raise TypeError("Missing subscriber name")
    display = "".join(unicodedata.normalize("NFKC", value).split()).removesuffix("님")
    if display not in {requested, "넥스터_" + requested}:
        raise ValueError("Subscriber differs from the requested name")
    return display


def installation_reply(value, name):
    if not isinstance(value, dict) or value.get("status") not in {
        "completed",
        "not_found",
        "needs_confirmation",
        "blocked",
        "failed",
    }:
        raise ValueError("Invalid installation lookup status")
    status = value["status"]
    reason = value.get("response")
    if not isinstance(reason, str) or not 0 < len(reason.strip()) <= 2000:
        raise ValueError("Invalid lookup response")
    result = {"status": status, "roster": None}
    if status == "completed":
        roster = ax768_workflow.stage(value.get("roster"))
        display = named(value.get("subscriber_name"), name)
        serial, installed = value.get("serial"), value.get("installation_date")
        if (
            roster["status"] != "found"
            or not roster["address"]
            or roster["city"] not in {"울진", "영덕", "광명"}
            or named(roster["name"], name) != display
            or not isinstance(serial, str)
            or not re.fullmatch(r"[0-9]{8}", serial)
            or not isinstance(installed, str)
            or not re.fullmatch(r"[0-9]{2}\.[0-9]{2}\.[0-9]{2}", installed)
        ):
            raise ValueError("Missing installation details")
        date.fromisoformat("20" + installed.replace(".", "-"))
        result.update(
            roster=roster,
            subscriber_name=display,
            serial=serial,
            installation_date=installed,
        )
        reason = (
            f"{name}님 설치 여부 확인 완료입니다.\n\n▶ 안심지키미 가입 확인됨\n"
            f"가입자 : {display}\n설치일자 : {installed}\nSN : {serial}\n\n감사합니다."
        )
    elif value.get("roster") is not None:
        raise ValueError("Unexpected roster for unresolved lookup")
    elif status == "not_found":
        regions = value.get("checked_regions")
        if not isinstance(regions, list) or sorted(regions) != ["광명", "영덕", "울진"]:
            raise ValueError("Incomplete roster search")
        named(value.get("subscriber_name"), name)
        result["checked_regions"] = regions
        reason = (
            f"{name}님 설치 여부 확인 완료입니다.\n\n▶ 안심지키미 가입 확인되지 않음\n\n"
            "신규설치의 경우, 양식에 따라 공유주시면 반영해두겠습니다.\n감사합니다."
        )
    result["response"] = "[자동 확인]\n" + reason[:1990]
    return result


def reported_stage(receipt):
    if receipt["status"] == "updated":
        return "완료"
    if receipt["status"] == "skipped" and receipt["verified"]:
        return "패스"
    return "저장 여부 미확인" if receipt["status"] == "unknown" else "홀딩"


def sms_decision(value, result, fields):
    sms = ax768_information.InstallationSms.model_validate(value.get("sms") or NO_SMS)
    if sms.should_send:
        number = sms.recipients[0] if len(sms.recipients) == 1 else ""
        supplied_numbers = {
            re.sub(r"[^0-9]", "", part.strip())
            for part in re.split(r"[/：:\n]", "/".join(fields))
            if re.fullmatch(r"[0-9() +.\-]+", part.strip())
        }
        guardian_contact = (
            len(fields) == 5 and fields[0].replace(" ", "") == "정보수정"
            and fields[1] == "보호자연락처"
        ) or (fields[0].replace(" ", "") == "정보수정" and
              isinstance(value.get("guardian_name"), str) and value["guardian_name"].strip())
        nested_guardian_add = (
            len(fields) == 7
            and fields[0].replace(" ", "") == "정보수정"
            and fields[1].replace(" ", "") == "보호자추가"
        )
        if (
            result["status"] != "completed"
            or (
                "".join(fields[0].split()) != "보호자추가"
                and not nested_guardian_add
                and not guardian_contact
            )
            or not re.fullmatch(r"010[0-9]{8}", number)
            or number not in supplied_numbers
            or sms.recipients != [number]
            or not sms.title.strip()
            or not sms.text.strip()
        ):
            raise ValueError("Unverified guardian SMS")
    elif sms.recipients or sms.title or sms.text:
        raise ValueError("Unexpected SMS fields")
    return sms.model_dump()


def signal_evidence(value, result, workflow):
    signal = value.get("signal_status", "not_checked")
    count = value.get("signal_checks", 0)
    window = value.get("signal_window_seconds", 0)
    if (
        signal not in {"confirmed", "disconnected", "unverified", "not_checked"}
        or type(count) is not int
        or count < 0
        or type(window) is not int
        or window < 0
        or (signal == "confirmed" and not count)
    ):
        raise ValueError("Invalid signal result")
    if signal == "disconnected" and (
        count < 2 or (workflow == "fault_confirmation" and window < 180)
    ):
        raise ValueError("Incomplete signal observation")
    if (
        workflow == "device_replacement"
        and signal != "confirmed"
        and any(
            r["verified"] or r["status"] == "unknown"
            for r in result["receipts"].values()
        )
    ):
        raise ValueError("Replacement writes require a confirmed signal")
    if workflow == "fault_confirmation":
        receipt = result["receipts"]["fault"]
        if receipt["verified"] or receipt["status"] == "unknown":
            required = "confirmed" if receipt["status"] == "skipped" else "disconnected"
            if signal != required:
                raise ValueError("Fault register and signal disagree")
    result.update(
        signal_status=signal, signal_checks=count, signal_window_seconds=window
    )
    return signal


def fault_reply(value, result, requested_serial):
    signal = result["signal_status"]
    serial = value.get("serial")
    if (
        not isinstance(serial, str)
        or not re.fullmatch(r"[0-9]{8}", serial)
        or not serial.endswith(requested_serial)
    ):
        raise ValueError("Missing confirmed serial")
    result["serial"] = serial
    subscriber = value.get("subscriber_name")
    salutation = (
        f"{subscriber}님 "
        if isinstance(subscriber, str) and NAME.fullmatch(subscriber)
        else ""
    )
    intro = f"{salutation}고장 여부 확인 완료입니다.\n\n▶ SN {serial} 신호 "
    if signal == "confirmed":
        return intro + "확인됨\n기기신호 확인되어, 수정사항 없습니다.", ()
    return (
        intro
        + "확인되지 않음\n3분 연속 기기신호 확인되지 않아 아래 내용 반영해두었습니다.",
        ("fault",),
    )


def failure_detail(result):
    summary = result.get("issue_summary")
    for key, receipt in result["receipts"].items():
        if receipt["status"] in {"blocked", "unknown"}:
            reason = summary or receipt["reason"].strip() or result["response"].strip()
            stage = LABELS[key]
            if receipt["status"] == "unknown":
                stage += " (저장 여부 미확인)"
            return f"{stage} · {reason}"
    return summary or result["response"].strip() or "중단 사유를 확인할 수 없습니다."


def sheet_reply(value, workflow, fields, name):
    fault = workflow == "fault_confirmation"
    confirmed_fault = (
        fault and isinstance(value, dict) and value.get("signal_status") == "confirmed"
    )
    result = ax768_information.normalize(
        value,
        STAGES[workflow],
        workflow,
        verified_skips=("fault",) if confirmed_fault else (),
    )
    receipts = result["receipts"]
    completed = result["status"] == "completed"
    signal = (
        signal_evidence(value, result, workflow)
        if fault or workflow == "device_replacement"
        else None
    )
    signal_hold = workflow == "device_replacement" and signal == "disconnected"
    if not completed and not signal_hold:
        result["response"] = "[자동 확인]\n" + failure_detail(result)[:1990]
        result["sms"] = sms_decision(value, result, fields)
        return result
    if fault:
        reply, stages = fault_reply(value, result, fields[1])
    else:
        if completed:
            key = "addressee" if workflow == "device_loss" else "subscriber_name"
            if workflow == "device_collection" and not name:
                query = collection_command("/".join(fields))
                target = value.get("collection_target")
                full_sn = target.get("serial") if isinstance(target, dict) else None
                if (not isinstance(full_sn, str) or not full_sn
                        or target.get("query") != (query["address"] or query.get("serial"))
                        or receipts["roster"]["rows"] != [target.get("row")]
                        or (query.get("serial") and not full_sn.endswith(query["serial"]))):
                    raise ValueError("Collection receipt differs from the requested identifier")
                name = value.get(key)
                if not isinstance(name, str) or not NAME.fullmatch(name):
                    raise ValueError("Missing resolved collection subscriber")
            guardian_request = workflow == "information_update" and (
                (fields[0].replace(" ", "") == "정보수정"
                 and len(fields) == 5 and fields[1] == "보호자연락처")
                or fields[0].replace(" ", "") == "보호자관계수정"
            )
            if guardian_request:
                named(value.get("guardian_name"), name)
                display = value.get(key)
                if not isinstance(display, str) or not NAME.fullmatch(display):
                    raise ValueError("Missing resolved subscriber")
            elif workflow == "information_update" and value.get("roster_identity_review"):
                review = value["roster_identity_review"]
                display = value.get(key)
                roster = receipts["roster"]
                if (
                    not isinstance(review, dict)
                    or review.get("reference_name") != name
                    or review.get("stored_name") != display
                    or not isinstance(display, str) or not NAME.fullmatch(display)
                    or review.get("reference_address") not in fields
                    or not isinstance(review.get("stored_address"), str)
                    or not review["stored_address"].strip()
                    or review.get("region") != result["region"]
                    or type(review.get("row")) is not int or review["row"] < 1
                    or (roster["rows"] and roster["rows"] != [review["row"]])
                    or not isinstance(review.get("reason"), str)
                    or not review["reason"].strip()
                ):
                    raise ValueError("Roster identity review differs from the requested subscriber")
                result["roster_identity_review"] = review
            else:
                display = named(value.get(key), name)
            result["subscriber_name"] = display
            title = {
                "device_replacement": "교체한 기기 신호 확인 및 반영",
                "device_loss": "기기분실 반영",
                "device_collection": "기기회수 반영",
                "information_update": "정보수정",
            }
            reply = f"{display}님 {title[workflow]} 완료입니다."
        else:
            reply = f"{name}님 기기신호 확인되지 않습니다. 전원 어댑터 연결을 재확인해주세요."
        stages = (
            ("roster", "inventory", "as_update", "member_note")
            if workflow == "information_update"
            else ("roster", "inventory", "member", "as_update")
        )
    if stages:
        lines = [f"{LABELS[key]} : {reported_stage(receipts[key])}" for key in stages]
        reply += "\n\n■ 반영 영역\n" + "\n".join(lines)
    if workflow == "information_update" and result.get("new_address_review"):
        review = result["new_address_review"]
        reply += (
            "\n\n■ 새 주소 확인\n"
            f"입력: {review['original']}\n"
            f"카카오맵 확인: {review['corrected']}"
        )
    if not signal_hold:
        reply += "\n\n감사합니다."
    result["response"] = f"[자동 확인]\n{reply}"
    result["sms"] = sms_decision(value, result, fields)
    return result


async def run_kakao(body):
    selected = command(body.message)
    if selected is None or body.workflow_id not in {"auto", selected[0]}:
        return envelope(
            None,
            "needs_confirmation",
            "[자동 확인]\n요청 양식에 따라 한 건의 작업을 입력해 주세요.",
        )
    workflow, fields, name = selected
    inputs = {"message": body.message}
    if workflow == "fault_confirmation":
        if not body.manager or not body.manager.strip():
            return envelope(
                workflow,
                "needs_confirmation",
                "[자동 확인]\n카톡을 보낸 현지관리자의 성함을 확인해 주세요.",
            )
        inputs["manager"] = body.manager.strip()
    if workflow in {"fault_confirmation", "device_loss", "device_collection"}:
        today = datetime.now(ZoneInfo("Asia/Seoul")).date()
        received_date = body.received_date
        if workflow in {"device_loss", "device_collection"} and received_date in (None, ""):
            received_date = today.isoformat()
        try:
            received = date.fromisoformat(received_date or "")
            if received.isoformat() != received_date or received > today:
                raise ValueError
        except ValueError:
            return envelope(
                workflow,
                "needs_confirmation",
                "[자동 확인]\n카톡을 받은 날짜를 확인해 주세요.",
            )
        inputs["received_date"] = received_date
    version_key, version = VERSION[workflow]
    inputs["source"] = "kakao"
    inputs[version_key] = version

    def normalize(value):
        if workflow == "installation_confirmation":
            return installation_reply(value, name)
        return sheet_reply(value, workflow, fields, name)

    capability, revision = "kakao_version", "1"
    if workflow == "device_collection":
        capability, revision = "collection_command_version", "2"
        inputs["kakao_version"] = "1"
    result = await ax768_information.run_versioned_graph(
        "ax768_" + workflow,
        workflow,
        inputs,
        capability,
        revision,
        fields[0],
        normalize,
        "처리 결과를 확인하지 못했습니다. 재실행 전에 반영 여부를 확인해 주세요.",
    )
    return {**envelope(workflow, result["status"], result["response"]), **result}
