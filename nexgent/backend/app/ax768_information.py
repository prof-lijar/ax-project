"""Admin boundary for the independently versioned information-update workflow."""
import re
from datetime import datetime, timezone
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4, uuid5

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.chat.config import get_chat_settings
from app.identity.router import require_admin

router = APIRouter(prefix="/api/ax768/workflow", tags=["ax768"], dependencies=[Depends(require_admin)])
GRAPH = "ax768_information_update"
def assistant_id_for(graph):
    return str(uuid5(UUID("6ba7b821-9dad-11d1-80b4-00c04fd430c8"), graph))


ASSISTANT_ID = assistant_id_for(GRAPH)


class InformationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    workflow_id: Literal["information_update"]
    message: str = Field(min_length=1, max_length=8000)


class Receipt(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["updated", "skipped", "blocked", "unknown"]
    reason: str = Field(max_length=1000)
    rows: list[int] = Field(max_length=100)
    changes: list[str] = Field(max_length=20)
    verified: bool


class AddressCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    original: str = Field(min_length=1, max_length=1000)
    corrected: str = Field(min_length=1, max_length=1000)
    reason: str = Field(min_length=1, max_length=300)


class SubscriberIdentityReview(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    member_id: int = Field(gt=0)
    reference_name: str = Field(min_length=1, max_length=100)
    stored_name: str = Field(min_length=1, max_length=100)
    reference_address: str = Field(min_length=1, max_length=1000)
    stored_address: str = Field(min_length=1, max_length=1000)
    reason: str = Field(min_length=1, max_length=300)


class InstallationSms(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    should_send: bool
    recipients: list[str] = Field(max_length=2)
    title: str = Field(max_length=100)
    text: str = Field(max_length=3000)


def normalize(value, keys=("roster", "inventory", "as_update", "member_note"), workflow_id="information_update", *, verified_skips=()):
    if not isinstance(value, dict) or value.get("status") not in {"completed", "blocked", "failed"}:
        raise ValueError("Invalid status")
    response = value.get("response")
    if not isinstance(response, str) or len(response)>2000:
        raise ValueError("Invalid response")
    receipts = value.get("receipts")
    if not isinstance(receipts, dict) or set(receipts)!=set(keys):
        raise ValueError("Missing receipts")
    checked = {key: Receipt.model_validate(receipts[key]) for key in keys}
    replacement = workflow_id == "device_replacement"
    for key,r in checked.items():
        if any(n<=0 for n in r.rows) or len(set(r.rows))!=len(r.rows) or any(len(s)>600 for s in r.changes):
            raise ValueError("Invalid receipt evidence")
        if r.status=="updated" and (not r.verified or not r.rows):
            raise ValueError("Missing write verification")
        if key != "as_update" and r.status=="updated" and len(r.rows) != (2 if replacement and key=="inventory" else 1) and not (workflow_id == "information_update" and key == "inventory" and 1 <= len(r.rows) <= 20):
            raise ValueError("Unexpected number of verified target rows")
        if r.status in {"unknown","blocked"} and r.verified:
            raise ValueError("Uncertain write cannot be verified")
        skip_allowed = key=="as_update" or key in verified_skips or (workflow_id == "information_update" and key in {"roster", "inventory"}) or (replacement and key=="roster" and value.get("region")=="광명")
        if r.status=="skipped" and (r.rows or r.changes or (r.verified and not skip_allowed)):
            raise ValueError("Invalid skipped stage")
    prior_verified = True
    for key in keys:
        stage = checked[key]
        if (stage.verified or stage.status == "unknown") and not prior_verified:
            raise ValueError("Stage cannot precede verification of prior stages")
        prior_verified = prior_verified and stage.verified
    first_stage = checked[keys[0]]
    region = value.get("region")
    if region not in {None, "울진", "영덕", "광명"} or ((first_stage.verified or first_stage.status=="unknown") and region is None):
        raise ValueError("Missing resolved roster region")
    complete = all(r.verified for r in checked.values())
    if (value["status"]=="completed") != complete:
        raise ValueError("Invalid completion")
    if any(r.status=="unknown" for r in checked.values()) and value["status"]!="failed":
        raise ValueError("Invalid uncertain result")
    extra = {}
    if not complete:
        summary = value.get("issue_summary")
        if (isinstance(summary, str) and 0 < len(summary.strip()) <= 1500
                and all(c == "\n" or c.isprintable() for c in summary)):
            extra["issue_summary"] = summary.strip()
    if workflow_id == "new_installation":
        signal = value.get("signal_status")
        if signal not in {"confirmed", "disconnected", "unverified", "not_checked"}:
            raise ValueError("Invalid installation signal result")
        if signal != "confirmed" and (complete or any(r.verified or r.status == "unknown" for r in checked.values())):
            raise ValueError("Installation writes require a confirmed signal")
        if signal in {"disconnected", "unverified"} and value["status"] != "blocked":
            raise ValueError("An unresolved signal must hold registration")
        extra["signal_status"] = signal
        count = value.get("guardian_count")
        if type(count) is not int or count not in (0, 1, 2) or (region is not None and not count):
            raise ValueError("Invalid installation guardian count")
        sms = InstallationSms.model_validate(value.get("sms"))
        if sms.should_send != complete:
            raise ValueError("Invalid installation SMS decision")
        if complete:
            if (not count or len(sms.recipients) != count or len(set(sms.recipients)) != count
                    or not all(re.fullmatch(r"01[016789][0-9]{7,8}", number) for number in sms.recipients)
                    or not sms.title.strip() or not sms.text.strip()):
                raise ValueError("Invalid guardian message or recipients")
        elif sms.recipients or sms.title or sms.text:
            raise ValueError("Incomplete installation cannot request guardian messages")
        extra["sms"] = sms.model_dump()
        extra["guardian_count"] = count
    if value.get("new_address_review") is not None:
        review = AddressCorrection.model_validate(value["new_address_review"]).model_dump()
        if any(not item.strip() or not item.isprintable() for item in review.values()):
            raise ValueError("Invalid new-address review evidence")
        extra["new_address_review"] = review
    return {**extra, "status":value["status"], "response":response, "region":region, "receipts":{k:r.model_dump() for k,r in checked.items()}}


@router.post("/information-runs")
async def run(body: InformationInput):
    if not body.message.strip():
        raise HTTPException(422, detail="한 가입자의 수정 요청을 입력해 주세요.")
    return await run_sheet_workflow(
        GRAPH, body.workflow_id, {"message": body.message},
        "information_version", "2", "정보확인&수정", ("roster", "inventory", "as_update", "member_note"),
    )


async def run_sheet_workflow(graph, workflow_id, inputs, version_key, version, label, stages):
    return await run_versioned_graph(
        graph, workflow_id, inputs, version_key, version, label,
        lambda payload: normalize(payload, stages, workflow_id),
        "결과를 확인하지 못했습니다. 재실행 전에 명부·AS·마스터페이지를 확인해 주세요.",
    )


async def run_versioned_graph(graph, workflow_id, inputs, version_key, version, label, normalize_result, error_detail):
    started, clock = datetime.now(timezone.utc).isoformat(), monotonic()
    assistant_id = assistant_id_for(graph)
    url = get_chat_settings().agent_server_url
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(540,connect=5,pool=5),follow_redirects=False) as client:
            response = await client.get(f"{url}/assistants/{assistant_id}/schemas")
            if response.status_code==404:
                raise HTTPException(409, detail=f"{label} 활성화를 위해 Agent Server를 재시작해 주세요.")
            response.raise_for_status()
            if response.json().get("input_schema",{}).get("properties",{}).get(version_key,{}).get("const")!=version:
                raise HTTPException(409, detail=f"{label} 활성화를 위해 Agent Server를 재시작해 주세요.")
            response = await client.post(f"{url}/runs/wait",json={
                "assistant_id":graph,"input":{**inputs,version_key:version},
                "on_completion":"delete","on_disconnect":"continue","config":{"recursion_limit":8}})
            response.raise_for_status()
            if len(response.content)>1_000_000:
                raise ValueError("Oversized result")
            payload = response.json()
            result = normalize_result(payload)
            if payload.get("address_correction") is not None:
                correction = AddressCorrection.model_validate(payload["address_correction"]).model_dump()
                if any(not v.strip() or not v.isprintable() for v in correction.values()):
                    raise ValueError("Invalid address correction evidence")
                result["address_correction"] = correction
            if payload.get("identity_review") is not None:
                review = SubscriberIdentityReview.model_validate(payload["identity_review"]).model_dump()
                if any(not v.strip() or not v.isprintable() for v in review.values() if isinstance(v, str)):
                    raise ValueError("Invalid subscriber identity evidence")
                result["identity_review"] = review
    except (httpx.HTTPError,ValueError,TypeError,AttributeError):
        raise HTTPException(502,detail=error_detail) from None
    return {"workflow_id":workflow_id,"id":str(uuid4()),"started_at":started,"duration_ms":round((monotonic()-clock)*1000),**result}
