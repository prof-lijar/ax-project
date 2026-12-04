"""One authenticated AX768 entrypoint; workflow handlers retain verification authority."""
import re
import unicodedata
from datetime import datetime
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import ax768, ax768_information, ax768_workflow
from app.ax768_kakao import KakaoInput, command, run_kakao, sheet_reply
from app.ax768_new_installation_reply import installation_addressee, new_installation_items
from app.identity.router import require_admin

router = APIRouter(prefix="/api/ax768", tags=["ax768"], dependencies=[Depends(require_admin)])

# Add future workflows here with an explicit handler and grounded action aliases.
ACTIONS = {
    "device_adjustment_power": {
        "기기위치조정": "기기위치조정", "위치조정": "기기위치조정",
        "위치변경": "기기위치조정", "위치점검": "기기위치조정", "기기이동": "기기위치조정",
        "전원연결": "전원연결", "기기전원연결": "전원연결", "전원접속": "전원연결",
    },
    "information_update": {"정보수정": "정보수정", "정보변경": "정보수정", "정보확인&수정": "정보수정"},
}
CLARIFY = "[자동 확인]\n작업, 대상자 이름, 주소를 확인해 주세요. 예: 위치조정/이영희/광명시 OO동 OO로 56"


def outcome_issues(result):
    """Describe the stopping receipt without treating partial writes as success."""
    status = result["status"]
    if status == "completed":
        return []
    next_action = "다시 요청하기 전에 명부·AS 시트·마스터페이지를 확인해 주세요."
    receipts = result.get("receipts") or {
        key: result.get(key) for key in ("roster", "signal", "as_lookup", "as_update", "member_note")
    }
    issues = []
    for stage, receipt in receipts.items():
        if not isinstance(receipt, dict):
            continue
        state = receipt.get("status")
        if state not in {"unknown", "failed", "blocked", "needs_confirmation", "not_found", "disconnected"}:
            continue
        # A verified absent AS row is an allowed skip, not the stopping issue.
        if stage == "as_lookup" and state == "not_found":
            continue
        uncertain = state == "unknown"
        issues.append({
            "code": "SAVE_UNVERIFIED" if uncertain else state.upper(),
            "stage": stage,
            "message": (receipt.get("reason") or "").strip() or (
                "저장 여부를 확인하지 못했습니다." if uncertain else result["response"].strip()
            ) or "처리 결과를 확인하지 못했습니다.",
            "next_action": ("다시 요청하기 전에 마스터페이지를 확인해 주세요."
                            if stage in {"member", "member_note"} else next_action),
        })
    if not issues:
        issues.append({
            "code": status.upper(), "stage": "request" if status == "needs_confirmation" else "workflow",
            "message": result["response"].strip() or "처리 결과를 확인하지 못했습니다.",
            "next_action": "요청 내용을 확인한 뒤 다시 입력해 주세요." if status == "needs_confirmation" else next_action,
        })
    return issues


def format_response(result, execution_id):
    """Format only handler-validated outcomes; preserve all normalized receipts.

    Every successful handler validates its workflow receipts before returning.
    Never call this with raw Agent Server output or trust upstream success flags.
    """
    result = dict(result)
    completed = result["status"] == "completed"
    issues = outcome_issues(result)
    if result.get("workflow_id") == "new_installation" and "receipts" in result:
        # Keep the workbench's structured presentation in a separate field.
        items = new_installation_items(result["receipts"], result["signal_status"])
        result["reply_items"] = items
        if completed:
            reply = (f"[자동 확인]\n{result.get('subscriber_name') or '가입자'}님 신규설치 반영 완료입니다."
                     "\n\n■ 반영 영역\n" + "\n".join(f"{item['label']} : {item['status']}" for item in items)
                     + "\n\n감사합니다.")
        elif result.get("signal_status") == "disconnected":
            reply = ("[자동 확인]\n기기신호 확인되지 않습니다. 전원 어댑터 연결을 재확인해주세요."
                     "\n\n■ 반영 영역\n" + "\n".join(f"{item['label']} : {item['status']}" for item in items))
        else:
            reply = "[자동 확인]\n" + result["issue_summary"]
    else:
        reply = result.get("kakao-reply") or result.get("response")
    reply = "".join(c for c in reply if ord(c) >= 32 or c in "\r\n\t")[:2000] if isinstance(reply, str) else ""
    if not reply.strip() or reply.strip() == "[자동 확인]":
        reply = "[자동 확인]\n처리 결과를 확인하지 못했습니다. 반영 여부를 확인해 주세요."
        completed = False
        result["status"] = "failed"
        issues = [{"code": "INVALID_REPLY", "stage": "response", "message": reply,
                   "next_action": "다시 요청하기 전에 반영 여부를 확인해 주세요."}]
    identifier = result.get("id")
    if not isinstance(identifier, str) or not identifier.strip() or len(identifier) > 200 or not identifier.isprintable():
        identifier = execution_id
    no_sms = {"should_send": False, "recipients": [], "title": "", "text": ""}
    sms = result.get("sms", no_sms) if completed else no_sms
    return {**result, "api_version": "1", "id": identifier,
            "workflow_id": result.get("workflow_id"), "ok": completed, "verified": completed,
            "response": reply, "kakao-reply": reply, "issues": issues, "sms": sms}


class DispatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    message: str = Field(min_length=1, max_length=8000)
    workflow_id: Literal["auto", "device_adjustment_power", "information_update"] = "auto"
    confirmed_name: str | None = Field(default=None, min_length=2, max_length=100)
    action: Literal["기기위치조정", "전원연결"] | None = None
    name: str | None = Field(default=None, min_length=2, max_length=100)
    address: str | None = Field(default=None, min_length=1, max_length=500)
    action_text: str | None = Field(default=None, min_length=1, max_length=500)


class DeviceLossInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    workflow_id: Literal["device_loss"]
    message: str = Field(min_length=1, max_length=8000)
    received_date: str | None = Field(default=None, pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class InstallationConfirmationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    workflow_id: Literal["installation_confirmation"]
    message: str = Field(min_length=1, max_length=8000)


def normalize_confirmation(payload):
    if not isinstance(payload, dict) or payload.get("status") not in {
        "completed", "not_found", "needs_confirmation", "blocked", "failed",
    }:
        raise ValueError("Invalid installation lookup status")
    response = payload.get("response")
    if not isinstance(response, str) or not 0 < len(response.strip()) <= 2000:
        raise ValueError("Invalid installation lookup response")
    roster = payload.get("roster")
    if payload["status"] == "completed":
        roster = ax768_workflow.stage(roster)
        if (roster["status"] != "found" or not roster["address"]
                or roster["city"] not in {"울진", "영덕", "광명"}):
            raise ValueError("Missing confirmed roster row")
    elif roster is not None:
        raise ValueError("Unexpected match for an unresolved lookup")
    return {"status": payload["status"], "response": response, "roster": roster}


class DeviceServiceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    message: str = Field(min_length=1, max_length=8000)
    manager: str = Field(min_length=1, max_length=30, pattern=r"^[가-힣]+$")


class NewInstallationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    workflow_id: Literal["new_installation"]
    message: str = Field(min_length=1, max_length=8000)
    # Older workbench requests supplied these fields separately.
    manager: str | None = Field(default=None, max_length=10, pattern=r"^[가-힣]+$")
    received_date: str | None = Field(default=None, pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class FaultConfirmationInput(DeviceServiceInput):
    workflow_id: Literal["fault_confirmation"]
    received_date: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class ReplacementInput(DeviceServiceInput):
    workflow_id: Literal["device_replacement"]
    # Accepted for older callers; replacement uses the existing inventory installer.
    manager: str | None = Field(default=None, max_length=100)


class CollectionInput(DeviceServiceInput):
    workflow_id: Literal["device_collection"]
    # Accepted for older callers; collection derives the manager from the sheets.
    manager: str | None = Field(default=None, max_length=100)
    faulty: bool | None = None
    received_date: str | None = Field(default=None, max_length=10)


def compact(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))


def route_message(message):
    """Only explicit action fields authorize automatic writes, never keyword mentions."""
    first_line = message.strip().splitlines()
    if first_line and compact(first_line[0]) in {"신규설치", "가입자신규설치"}:
        return "new_installation", message
    fields = [value.strip() for value in unicodedata.normalize("NFKC", message).split("/")]
    matches = [(workflow, aliases[compact(field)], index)
               for workflow, aliases in ACTIONS.items()
               for index, field in enumerate(fields) if compact(field) in aliases]
    if any(compact(field) == "기기회수" for field in fields):
        # The collection handler checks the full command and rejects mixed actions.
        return None
    if any(compact(field) == "기기분실" for field in fields) or (first_line and compact(first_line[0]) == "기기분실"):
        if matches:
            return None
        if (len(fields) == 3 and compact(fields[0]) == "기기분실") or compact(first_line[0]) == "기기분실":
            return "device_loss", message
        return None
    if len(matches) != 1:
        return None
    workflow, action, index = matches[0]
    if workflow == "information_update":
        # The existing grounded planner validates identity and requested new values.
        return workflow, message
    if len(fields) != 3:
        return None
    remaining = [field for i, field in enumerate(fields) if i != index]
    # Registered names may include an underscore-separated label. Preserve it
    # through lookup; stripping it would silently select a different identity.
    names = [field for field in remaining if re.fullmatch(r"[가-힣]{2,10}(?:_[가-힣]{2,10})?(?:님)?", compact(field))]
    if len(names) != 1:
        return None
    name = compact(names[0]).removesuffix("님")
    address = remaining[1] if remaining[0] == names[0] else remaining[0]
    if not re.search(r"[가-힣A-Za-z0-9·.]+(?:로|길)\s*\d+(?:\s*-\s*\d+)?", address):
        return None
    # Reject extra instructions disguised as identity/address fields.
    if not re.fullmatch(r"[가-힣A-Za-z0-9·.\s]+(?:로|길)\s*\d+(?:\s*-\s*\d+)?(?:\s*\([가-힣A-Za-z0-9·. ]+\))?(?:,?\s+\d+동)?(?:,?\s+\d+호)?(?:\s*\([가-힣A-Za-z0-9·. ]+\))?", address):
        return None
    return workflow, f"{address} {name}님 {action} 신호확인요."


def device_reply(result):
    """Build customer text only after the existing handler validates all receipts."""
    name = result["roster"]["name"]
    if result["status"] == "completed":
        outcome = "완료" if result["as_update"]["status"] == "updated" else "패스"
        return (f"[자동 확인]\n{name}님 기기신호 확인 완료입니다.\n\n■ 반영 영역\n"
                f"AS 시트 기재 : {outcome}\n마스터페이지 일반사항 기재 : 완료\n\n감사합니다.")
    if result["status"] == "disconnected":
        return (f"[자동 확인]\n{name}님 기기신호 확인되지 않습니다. 전원 어댑터 연결을 재확인해주세요."
                "\n\n■ 반영 영역\nAS 시트 기재 : 홀딩\n마스터페이지 일반사항 기재 : 홀딩")
    return "[자동 확인]\n" + result["response"].strip()[:1990]


async def device_handler(body):
    result = await ax768_workflow.run(ax768_workflow.WorkflowInput(
        workflow_id="device_adjustment_power", message=body.message, confirmed_name=body.confirmed_name))
    if (body.action is not None and result["status"] == "completed"
            and not result["member_note"]["note"].endswith(" " + body.action)):
        raise HTTPException(502, detail="Completed device action differs from the request.")
    reply = device_reply(result)
    return {**result, "response": reply, "kakao-reply": reply}


async def information_handler(body):
    if body.confirmed_name is not None:
        raise HTTPException(422, detail="Information updates do not accept confirmed_name.")
    parsed = command(body.message)
    if parsed and parsed[0] == "information_update":
        return await run_kakao(KakaoInput(source="kakao", workflow_id="information_update", message=body.message))
    result = await ax768_information.run(ax768_information.InformationInput(
        workflow_id="information_update", message=body.message))
    return {**result, "response": "[자동 확인]\n" + result["response"]}


async def loss_handler(message, received_date=None):
    def normalize_loss(payload):
        name = payload.get("addressee") if isinstance(payload, dict) else None
        if isinstance(payload, dict) and payload.get("status") == "completed" and (
            not isinstance(name, str) or not re.fullmatch(r"[가-힣]{2,10}(?:_[가-힣]{2,10})?", name)
            or name not in unicodedata.normalize("NFKC", message)
        ):
            raise ValueError("Missing loss report addressee")
        return sheet_reply(payload, "device_loss", [], name)

    result = await ax768_information.run_versioned_graph(
        "ax768_device_loss", "device_loss",
        {"message": message, "source": "kakao", "loss_version": "1",
         "received_date": received_date or datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()},
        "kakao_version", "1", "기기분실", normalize_loss,
        "기기분실 처리 결과를 확인하지 못했습니다. 명부·기기 시트·마스터페이지를 확인해 주세요.",
    )
    return result


async def installation_handler(message, legacy_manager=None):
    # Adapt the Kakao message at ingress so the existing graph receives its
    # versioned manager, receipt date and consent fields for the entire run.
    consent_lines = []
    manager = None
    for line in message.splitlines():
        match = re.fullmatch(r"관리자(?:\s*:\s*|\s+)(.*)", unicodedata.normalize("NFKC", line).strip())
        if match is None:
            consent_lines.append(line)
            continue
        candidate = match[1].strip()
        if manager is not None or not re.fullmatch(r"[가-힣]{1,10}", candidate):
            raise HTTPException(422, detail="관리자 성함을 한 번만 입력해 주세요.")
        manager = candidate
    if manager and legacy_manager and manager != legacy_manager:
        raise HTTPException(422, detail="관리자 성함이 일치하지 않습니다.")
    manager = manager or legacy_manager
    if not manager:
        raise HTTPException(422, detail="신규설치 메시지에 관리자: 성함을 입력해 주세요.")
    consent = "\n".join(consent_lines).strip()
    if not consent:
        raise HTTPException(422, detail="신규설치 동의서 정보를 입력해 주세요.")
    result = await ax768_information.run_versioned_graph(
        "ax768_new_installation", "new_installation",
        {"message": consent, "manager": manager, "received_date": datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()},
        "installation_version", "4", "가입자신규설치",
        lambda payload: ax768_information.normalize(payload, ("roster","inventory","member"), "new_installation"),
        "신규설치 결과를 확인하지 못했습니다. 명부와 마스터페이지를 확인해 주세요.",
    )
    return {**result, "subscriber_name": installation_addressee(consent)}


HANDLERS = {"device_adjustment_power": device_handler, "information_update": information_handler}


UnifiedInput = (KakaoInput | ax768.RunInput | InstallationConfirmationInput | CollectionInput | ReplacementInput | DeviceLossInput
                | FaultConfirmationInput | NewInstallationInput | DispatchInput)


def installation_issue_summary(result):
    """Show the receipt that stopped the run, including uncertain write outcomes."""
    status = "실패 사유" if result["status"] == "failed" else "보류 사유"
    reason = result["response"].strip()
    for stage, label in (("roster", "가입자 명부"), ("inventory", "디바이스 설치확인"), ("member", "마스터페이지")):
        receipt = result["receipts"][stage]
        if receipt["status"] in {"blocked", "unknown"}:
            if receipt["reason"].startswith("요청 입력:"):
                label = "요청 입력"
            status += f" · {label}"
            if receipt["status"] == "unknown":
                status += " (저장 여부 미확인)"
            reason = receipt["reason"].strip() or reason
            break

    if result.get("issue_summary"):
        return f"[{status}]\n{result['issue_summary']}"
    return f"[{status}]\n{reason or '상세 사유가 기록되지 않았습니다.'}"[:2000]


@router.post("/runs")
async def run(body: UnifiedInput):
    execution_id = str(uuid4())
    try:
        result = await run_workflow(body)
    except HTTPException as exc:
        # Auth/CSRF and malformed inputs remain transport errors. A workflow
        # outage or rejected receipt must reach the desktop as a failure reply.
        if exc.status_code not in {409, 502, 503, 504}:
            raise
        workflow = getattr(body, "workflow_id", "ax768_case")
        if workflow == "auto":
            selection = route_message(body.message) or command(body.message)
            workflow = selection[0] if selection else "auto"
        unavailable = exc.status_code == 409
        reply = ("[자동 확인]\n작업 서버의 버전을 확인하지 못해 처리를 시작하지 않았습니다. 관리자에게 서버 상태 확인을 요청해 주세요."
                 if unavailable else
                 "[자동 확인]\n처리 결과 또는 저장 여부를 확인하지 못했습니다. 다시 요청하기 전에 명부·AS 시트·마스터페이지를 확인해 주세요.")
        result = {"workflow_id": workflow, "status": "blocked" if unavailable else "failed", "response": reply}
    return format_response(result, execution_id)


async def run_workflow(body: UnifiedInput):
    if isinstance(body, KakaoInput):
        selected = route_message(body.message)
        if selected and selected[0] in {"new_installation", "device_adjustment_power"}:
            workflow = selected[0]
            if body.workflow_id not in {"auto", workflow}:
                return await run_kakao(body)
            if workflow == "new_installation":
                try:
                    body = NewInstallationInput(**body.model_dump(exclude={"source", "workflow_id"}), workflow_id=workflow)
                except ValidationError:
                    raise HTTPException(422, detail="신규설치 관리자 성함과 접수일 양식을 확인해 주세요.") from None
            else:
                body = DispatchInput(workflow_id=workflow, message=body.message)
        else:
            return await run_kakao(body)
    result = await dispatch(body)
    if result.get("workflow_id") == "new_installation":
        if result["status"] in {"blocked", "failed"}:
            result["issue_summary"] = installation_issue_summary(result)
    return result


async def dispatch(body: UnifiedInput):
    if isinstance(body, DeviceLossInput):
        return await loss_handler(body.message, body.received_date)
    if isinstance(body, InstallationConfirmationInput):
        if not body.message.strip():
            raise HTTPException(422, detail="설치확인 요청을 입력해 주세요.")
        result = await ax768_information.run_versioned_graph(
            "ax768_installation_confirmation", body.workflow_id, {"message": body.message},
            "confirmation_version", "1", "설치확인", normalize_confirmation,
            "가입자 명부 조회 결과를 확인하지 못했습니다.",
        )
        return result
    if isinstance(body, NewInstallationInput):
        result = await installation_handler(body.message, body.manager)
        return result
    if isinstance(body, FaultConfirmationInput):
        if not body.message.strip():
            raise HTTPException(422, detail="고장확인 요청을 입력해 주세요.")
        result = await ax768_information.run_versioned_graph(
            "ax768_fault_confirmation", body.workflow_id, body.model_dump(exclude={"workflow_id"}),
            "fault_version", "1", "고장확인",
            lambda payload: ax768_information.normalize(payload, ("fault",), body.workflow_id),
            "저장 결과를 확인하지 못했습니다. 고장 기기 탭을 확인해 주세요.",
        )
        return result
    if isinstance(body, DeviceServiceInput):
        if body.workflow_id == "device_replacement":
            graph, version_key, label = "ax768_device_replacement", "replacement_version", "기기교체"
        else:
            graph, version_key, label = "ax768_device_collection", "collection_version", "기기회수"
        if not body.message.strip():
            raise HTTPException(422, detail=f"{label} 요청을 입력해 주세요.")
        result = await ax768_information.run_sheet_workflow(
            graph, body.workflow_id,
            body.model_dump(exclude={"workflow_id", "manager", "faulty"}, exclude_none=True),
            version_key, "1", label,
            ("roster", "inventory", "member", "as_update")
            if body.workflow_id == "device_collection"
            else ("roster", "inventory", "as_update", "member"),
        )
        return result
    if isinstance(body, ax768.RunInput):
        result = await ax768.run(body)
        if result["status"] == "completed" and result.get("outcome") in {"not_found", "disconnected"}:
            result["status"] = result["outcome"]
        return {**result, "workflow_id": "ax768_case"}
    if not body.message.strip():
        raise HTTPException(422, detail="Enter a request.")
    if body.name is not None or body.address is not None:
        if (body.name is None or body.address is None or body.action is None
                or body.workflow_id not in {"auto", "device_adjustment_power"}):
            raise HTTPException(422, detail="Provide the device action, full name and address together.")
        # The capture agent supplies analyzed fields. Validate those fields as a
        # complete request, and ground them in the unchanged source message.
        selected = route_message(f"{body.action}/{body.name}/{body.address}")
        def is_grounded(value):
            token = compact(value)
            pattern = (r"(?<![가-힣A-Za-z0-9_])" + r"\s*".join(map(re.escape, token))
                       + r"(?:님)?(?:은|는|이|가|을|를|의|에서|에)?(?=$|[^가-힣A-Za-z0-9_])")
            return bool(token and re.search(pattern, unicodedata.normalize("NFKC", body.message)))

        # Intent was selected by the capture agent. Validate literal identity and
        # action evidence, without requiring exact keywords or slash field order.
        known_action = ACTIONS["device_adjustment_power"].get(compact(body.action_text or ""))
        grounded = (is_grounded(body.name) and is_grounded(body.address)
                    and body.action_text is not None
                    and body.action_text in body.message
                    and known_action in {None, body.action}
                    and not re.search(r"취소|하지\s*마|아닙니다|하지\s*않", body.message))
        if selected is None or not grounded:
            return {"workflow_id": None, "status": "needs_confirmation", "response": CLARIFY}
        if body.workflow_id == "auto" and body.confirmed_name is not None:
            raise HTTPException(422, detail="Select a workflow before confirming a name.")
        body = body.model_copy(update={"workflow_id": selected[0], "message": selected[1]})
    if body.workflow_id == "auto":
        if body.confirmed_name is not None:
            raise HTTPException(422, detail="Select a workflow before confirming a name.")
        selection = route_message(body.message)
        if selection is None:
            return {"workflow_id": None, "status": "needs_confirmation", "response": CLARIFY}
        workflow, message = selection
        if workflow == "device_loss":
            if body.action is not None or body.action_text is not None:
                raise HTTPException(422, detail="기기분실 요청과 작업 정보가 일치하지 않습니다.")
            return await loss_handler(message)
        if workflow == "new_installation":
            if body.action is not None or body.action_text is not None:
                raise HTTPException(422, detail="신규설치 요청과 작업 정보가 일치하지 않습니다.")
            result = await installation_handler(message)
            return result
        body = body.model_copy(update={"workflow_id": workflow, "message": message})
    elif body.workflow_id == "device_adjustment_power" and "/" in body.message:
        # A selected workflow still accepts the capture agent's verbatim slash
        # fields in any order, without letting text choose another handler.
        selection = route_message(body.message)
        if selection is None or selection[0] != body.workflow_id:
            return {"workflow_id": None, "status": "needs_confirmation", "response": CLARIFY}
        body = body.model_copy(update={"message": selection[1]})
    if body.action is not None:
        if body.workflow_id != "device_adjustment_power":
            raise HTTPException(422, detail="The action argument requires the device workflow.")
        actions = {action for alias, action in ACTIONS["device_adjustment_power"].items()
                   if alias in compact(body.message)}
        if actions != {body.action}:
            return {"workflow_id": None, "status": "needs_confirmation", "response": CLARIFY}
    result = await HANDLERS[body.workflow_id](body)
    return result
