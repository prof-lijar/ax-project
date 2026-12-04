import json
from dataclasses import replace
from itertools import permutations

import httpx
import pytest
from app.ax768_kakao import NO_SMS, STAGES, command, sheet_reply, sms_decision
from conftest import authenticated_headers, feature_app
from fastapi.testclient import TestClient

PATH = "/api/ax768/runs"
NAME = "가상인"
ADDRESS = "가상로 12"
SAMPLES = {
    "information_update": f"정보수정/성별/{NAME}/{ADDRESS}/남성",
    "device_replacement": f"기기교체/{NAME}/{ADDRESS}/00102345",
    "device_collection": f"기기회수/{NAME}/{ADDRESS}",
    "device_loss": f"기기분실/{NAME}/{ADDRESS}",
    "fault_confirmation": "고장확인/2345",
    "installation_confirmation": f"설치확인/{NAME}/{ADDRESS}",
}


@pytest.mark.parametrize("serial", ("0", "93", "0217", "00300093"))
def test_replacement_command_accepts_one_to_eight_digits(serial):
    parsed = command(f"기기교체/{NAME}/{ADDRESS}/{serial}")
    assert parsed is not None and parsed[0] == "device_replacement"


@pytest.mark.parametrize("serial", ("", "123456789", "12A", "-1"))
def test_replacement_command_rejects_invalid_serial(serial):
    assert command(f"기기교체/{NAME}/{ADDRESS}/{serial}") is None
GUARDIAN = f"보호자 추가/{ADDRESS}/{NAME}/가상인/010-0000-0000/아들"


@pytest.mark.parametrize("message, expected", [
    ("정보수정/보호자연락처/가상인/가상로 12/01012345678", "가상인"),
    ("보호자관계수정/가상인/가상로 12/딸", "가상인"),
    ("보호자 추가/가상인/가상로 12/가상보호/01012345678/딸", "가상인"),
    ("정보수정/보호자추가/가상인/가상로 12/가상보호/01012345678/딸", "가상인"),
])
def test_scenario_guardian_commands_dispatch(message, expected):
    assert command(message)[::2] == ("information_update", expected)


def test_guardian_contact_sms_is_bound_to_requested_new_number():
    message = "정보수정/보호자연락처/가상보호/가상로 12/01012345678"
    fields = command(message)[1]
    payload = {"sms": {"should_send": True, "recipients": ["01012345678"],
                       "title": "안내", "text": "안내문"}}
    assert sms_decision(payload, {"status": "completed"}, fields)["should_send"]
    payload["sms"]["recipients"] = ["01099999999"]
    with pytest.raises(ValueError, match="Unverified"):
        sms_decision(payload, {"status": "completed"}, fields)
    mapped = "정보수정/가상인/가상로 12/보호자2 연락처/01012345678"
    payload["sms"]["recipients"] = ["01012345678"]
    payload["guardian_name"] = "가상보호"
    assert sms_decision(payload, {"status": "completed"}, command(mapped)[1])["should_send"]


def test_prefixed_guardian_add_sms_uses_subscriber_identity_and_requested_phone():
    message = "정보수정/보호자추가/가상인/가상로 12/가상보호/01012345678/딸"
    workflow, fields, subscriber = command(message)
    assert (workflow, subscriber) == ("information_update", "가상인")
    payload = {"sms": {
        "should_send": True, "recipients": ["01012345678"],
        "title": "안내", "text": "안내문",
    }}
    assert sms_decision(payload, {"status": "completed"}, fields)["should_send"]
    result = output("information_update")
    result["sms"] = payload["sms"]
    reply = sheet_reply(result, workflow, fields, subscriber)
    assert reply["status"] == "completed"
    assert reply["subscriber_name"] == subscriber
    assert reply["sms"]["recipients"] == ["01012345678"]
    payload["sms"]["recipients"] = ["01099999999"]
    with pytest.raises(ValueError, match="Unverified"):
        sms_decision(payload, {"status": "completed"}, fields)


def test_prefixed_guardian_add_reaches_workflow_from_unified_api(monkeypatch):
    import asyncio

    from app.ax768_dispatch import format_response, run_workflow
    from app.ax768_kakao import KakaoInput

    message = "정보수정/보호자추가/박정희/시청로 139/강윤정/010-2785-9325/작은딸"
    calls = []

    async def graph_run(graph, workflow, inputs, capability, revision, label, normalize, error):
        calls.append((graph, workflow, inputs, capability, revision))
        return {
            "workflow_id": workflow,
            "status": "blocked",
            "response": "[자동 확인]\n실제 명부 조회는 수행하지 않았습니다.",
        }

    monkeypatch.setattr("app.ax768_information.run_versioned_graph", graph_run)
    result = asyncio.run(run_workflow(KakaoInput(
        source="kakao", workflow_id="information_update", message=message
    )))
    response = format_response(result, "test-execution")

    assert response["workflow_id"] == "information_update"
    assert response["status"] == "blocked"
    assert calls == [(
        "ax768_information_update", "information_update",
        {"message": message, "source": "kakao", "information_version": "2"},
        "kakao_version", "1",
    )]


def test_collection_reports_as_problem_after_verified_core():
    payload = output("device_collection")
    payload["status"] = "blocked"
    payload["receipts"]["as_update"] = receipt("blocked", verified=False)
    payload["receipts"]["as_update"]["reason"] = "AS 조회 결과 미확인"
    fields = command(SAMPLES["device_collection"])[1]
    result = sheet_reply(payload, "device_collection", fields, NAME)
    assert result["status"] == "blocked"
    assert all(result["receipts"][key]["verified"] for key in ("roster", "inventory", "member"))
    assert "AS 조회 결과 미확인" in result["response"]


def api(monkeypatch, payload, version="1"):
    requests = []

    async def upstream(request):
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "input_schema": {
                        "properties": {
                            key: {"const": "2" if key == "collection_command_version" and version == "1" else version}
                            for key in ("kakao_version", "loss_version", "collection_command_version")
                        }
                    }
                },
            )
        return httpx.Response(200, json=payload)

    original = httpx.AsyncClient
    monkeypatch.setattr(
        "app.ax768_information.httpx.AsyncClient",
        lambda **kw: original(transport=httpx.MockTransport(upstream), **kw),
    )
    monkeypatch.setenv("AX_AGENT_SERVER_URL", "http://agent:2024")
    app = feature_app()
    authenticate = app.state.identity_store.authenticate
    app.state.identity_store.authenticate = lambda token: replace(
        authenticate(token), permissions=("access.manage",)
    )
    client = TestClient(app)

    def send(workflow, message=None, **kwargs):
        return client.post(
            PATH,
            headers=authenticated_headers(),
            json={
                "source": "kakao",
                "workflow_id": workflow,
                "message": message or SAMPLES[workflow],
                **kwargs,
            },
        )

    return send, requests


def receipt(status="updated", verified=True):
    return {
        "status": status,
        "verified": verified,
        "rows": [6] if status == "updated" else [],
        "changes": ["확인"] if status == "updated" else [],
        "reason": "확인",
    }


def output(workflow):
    if workflow == "installation_confirmation":
        return {
            "status": "completed",
            "response": "조회",
            "serial": "00102345",
            "installation_date": "26.11.01",
            "subscriber_name": NAME,
            "roster": {
                "status": "found",
                "name": NAME,
                "address": ADDRESS,
                "city": "영덕",
                "spreadsheet_id": "book",
                "sheet_id": 12,
                "row": 3,
            },
        }
    receipts = {key: receipt() for key in STAGES[workflow]}
    result = {
        "status": "completed",
        "response": "처리",
        "region": "영덕",
        "receipts": receipts,
        "subscriber_name": NAME,
        "addressee": NAME,
    }
    if workflow == "device_loss":
        receipts["as_update"] = receipt("skipped")
    if workflow == "fault_confirmation":
        result.update(signal_status="confirmed", signal_checks=1, serial="00102345")
        receipts["fault"] = receipt("skipped")
    if workflow == "device_replacement":
        result.update(signal_status="confirmed", signal_checks=1)
        receipts["inventory"]["rows"].append(7)
    return result


def test_information_reply_reports_verified_new_address_correction():
    payload = output("information_update")
    payload["new_address_review"] = {
        "original": "현릉로8길58",
        "corrected": "서울 서초구 헌릉로8길 58",
        "reason": "카카오맵 검색 결과의 도로명 오타 검토",
    }
    fields = command("정보수정/주소/가상인/가상로 12/현릉로8길58")[1]
    result = sheet_reply(payload, "information_update", fields, NAME)
    assert result["status"] == "completed"
    assert result["new_address_review"] == payload["new_address_review"]
    assert "입력: 현릉로8길58" in result["response"]
    assert "카카오맵 확인: 서울 서초구 헌릉로8길 58" in result["response"]


def test_information_reply_rejects_unverified_new_address_evidence():
    payload = output("information_update")
    payload["new_address_review"] = {
        "original": "현릉로8길58", "corrected": "", "reason": "확인",
    }
    fields = command("정보수정/주소/가상인/가상로 12/현릉로8길58")[1]
    with pytest.raises(ValueError):
        sheet_reply(payload, "information_update", fields, NAME)


@pytest.mark.parametrize("workflow", SAMPLES)
@pytest.mark.parametrize("auto", (False, True))
def test_each_kakao_command_reaches_versioned_graph(monkeypatch, workflow, auto):
    send, requests = api(monkeypatch, output(workflow))
    message = SAMPLES[workflow] + " "
    metadata = {}
    if workflow == "fault_confirmation":
        metadata["manager"] = "가상관리자"
    if workflow in {"fault_confirmation", "device_loss", "device_collection"}:
        metadata["received_date"] = "2025-01-01"
    response = send("auto" if auto else workflow, message, **metadata)
    assert response.status_code == 200
    body = response.json()
    assert (
        body["workflow_id"] == workflow
        and body["verified"]
        and body["response"] == body["kakao-reply"]
    )
    assert body["response"].startswith("[자동 확인]\n") and body["sms"] == NO_SMS
    sent = json.loads(requests[1].content)
    assert sent["assistant_id"] == "ax768_" + workflow
    assert sent["input"]["message"] == message
    assert sent["input"]["source"] == "kakao" and sent["input"]["kakao_version"] == "1"
    for key, value in metadata.items():
        assert sent["input"][key] == value
    assert "faulty" not in sent["input"]
    if workflow == "device_collection":
        assert "manager" not in sent["input"]
    if workflow == "fault_confirmation":
        assert (
            "00102345 신호 확인됨" in body["response"]
            and "수정사항 없습니다" in body["response"]
        )
    if workflow == "installation_confirmation":
        assert (
            "SN : 00102345" in body["response"]
            and "설치일자 : 26.11.01" in body["response"]
        )
    if workflow == "device_loss":
        assert "AS 시트 기재 : 패스" in body["response"]


@pytest.mark.parametrize(
    "workflow,metadata",
    [
        ("device_loss", {"received_date": "2025-02-30"}),
        ("device_loss", {"received_date": "2999-01-01"}),
        ("device_collection", {"received_date": "2025-02-30"}),
        ("device_collection", {"received_date": "2999-01-01"}),
        ("fault_confirmation", {"received_date": "2025-01-01"}),
        ("fault_confirmation", {"manager": "가상"}),
        ("fault_confirmation", {"manager": "가상", "received_date": "2025-02-30"}),
    ],
)
def test_missing_provenance_does_not_dispatch(monkeypatch, workflow, metadata):
    send, requests = api(monkeypatch, {})
    body = send(workflow, **metadata).json()
    assert body["status"] == "needs_confirmation" and body["workflow_id"] == workflow
    assert not requests


@pytest.mark.parametrize(
    "message",
    [
        f"기기교체/{NAME}/{ADDRESS}",
        "고장확인/테스트",
        "고장확인/1234?",
        f"예시 기기회수/{NAME}/{ADDRESS}",
        f"기기회수/{NAME}/{ADDRESS}\n기기분실/{NAME}/{ADDRESS}",
        f"기기회수/정보수정/{ADDRESS}",
    ],
)
def test_incomplete_multiple_and_nonrequests_need_confirmation(monkeypatch, message):
    send, requests = api(monkeypatch, {})
    assert send("auto", message).json()["status"] == "needs_confirmation"
    assert not requests


def test_id_mismatch_and_graph_version_gate(monkeypatch):
    send, requests = api(monkeypatch, {}, version="0")
    assert (
        send("device_loss", SAMPLES["device_collection"]).json()["status"]
        == "needs_confirmation"
    )
    assert not requests
    assert send("device_collection", manager="가상").json()["status"] == "blocked"
    assert len(requests) == 1


@pytest.mark.parametrize(
    "message",
    [
        GUARDIAN,
        GUARDIAN.replace("추가", "수정"),
        f"정보수정/연락처/{NAME}/{ADDRESS}/010-2222-3333",
        f"정보수정/가입자연락처/{NAME}/{ADDRESS}/010-2222-3333",
        f"정보수정/가입자 연락처/{NAME}/{ADDRESS}/010-2222-3333",
        f"정보수정/{NAME}/{ADDRESS}/가입자연락처/010-2222-3333/생년월일/750808",
        f"정보수정/{NAME}/{ADDRESS}\n가입자 연락처: 010-2222-3333\n생년월일: 750808",
        f"정보수정/생년월일/{NAME}/{ADDRESS}/750808",
        f"정보수정/이름/{NAME}/{ADDRESS}/가상인",
        f"정보수정/주소/{NAME}/{ADDRESS}",
        f"정보수정/주소/{NAME}/{ADDRESS}/가상길 35",
        f"정보수정/보호자추가/{NAME}/{ADDRESS}/가상보호/01012345678/딸",
        SAMPLES["information_update"],
        f"정보수정/{NAME}/{ADDRESS}/010-2222-3333",
    ],
)
def test_information_forms_have_subscriber_identity(message):
    assert command(message)[2] == NAME


def test_verified_addition_returns_only_requested_sms(monkeypatch):
    payload = output("information_update")
    payload["sms"] = {
        "should_send": True,
        "recipients": ["01000000000"],
        "title": "안내",
        "text": "앱 설치 안내",
    }
    send, _ = api(monkeypatch, payload)
    assert send("information_update", GUARDIAN).json()["sms"] == payload["sms"]
    assert (
        send("information_update", GUARDIAN.replace("추가", "수정")).json()["status"] == "failed"
    )
    payload["sms"]["recipients"] = ["01011111111"]
    assert send("information_update", GUARDIAN).json()["status"] == "failed"


def test_partial_updates_show_actual_stages_and_uncertain_write(monkeypatch):
    payload = output("information_update")
    payload["status"] = "failed"
    payload["receipts"]["as_update"] = receipt("unknown", False)
    payload["receipts"]["member_note"] = receipt("skipped", False)
    send, _ = api(monkeypatch, payload)
    body = send("information_update").json()
    assert body["verified"] is False and body["sms"] == NO_SMS
    assert body["response"] == "[자동 확인]\nAS 시트 기재 (저장 여부 미확인) · 확인"
    payload["issue_summary"] = "AS 시트의 저장 응답이 도착하지 않았습니다."
    assert payload["issue_summary"] in send("information_update").json()["response"]



def test_replacement_offline_holds_all_stages(monkeypatch):
    payload = output("device_replacement")
    payload.update(
        status="blocked",
        signal_status="disconnected",
        signal_checks=2,
        signal_window_seconds=15,
    )
    payload["receipts"] = {
        key: receipt("skipped", False) for key in payload["receipts"]
    }
    send, _ = api(monkeypatch, payload)
    body = send("device_replacement", manager="관리자").json()
    assert body["response"].count("홀딩") == 4 and "전원 어댑터" in body["response"]
    payload["receipts"]["roster"] = receipt()
    assert send("device_replacement", manager="관리자").json()["status"] == "failed"


def test_fault_register_requires_measured_observation_and_readback(monkeypatch):
    payload = output("fault_confirmation")
    payload.update(
        signal_status="disconnected", signal_checks=13, signal_window_seconds=180
    )
    payload["receipts"]["fault"] = receipt()
    send, _ = api(monkeypatch, payload)
    args = {"manager": "가상", "received_date": "2025-01-01"}
    body = send("fault_confirmation", **args).json()
    assert body["verified"] is True and "3분 연속" in body["response"]
    payload["signal_window_seconds"] = 179
    assert send("fault_confirmation", **args).json()["status"] == "failed"
    payload.update(signal_window_seconds=180, serial="00109999")
    assert send("fault_confirmation", **args).json()["status"] == "failed"


def test_installation_negative_requires_all_regions(monkeypatch):
    payload = {
        "status": "not_found",
        "response": "조회",
        "roster": None,
        "checked_regions": ["광명", "영덕", "울진"],
        "subscriber_name": NAME,
    }
    send, _ = api(monkeypatch, payload)
    body = send("installation_confirmation").json()
    assert body["status"] == "not_found" and "가입 확인되지 않음" in body["response"]
    payload["checked_regions"].pop()
    assert send("installation_confirmation").json()["status"] == "failed"
    payload.update(status="failed", response="조회 오류")
    body = send("installation_confirmation").json()
    assert body["status"] == "failed" and "가입 확인되지 않음" not in body["response"]


def test_loss_does_not_infer_a_skipped_as_stage(monkeypatch):
    payload = output("device_loss")
    del payload["receipts"]["as_update"]
    send, _ = api(monkeypatch, payload)
    assert send("device_loss", received_date="2025-01-01").json()["status"] == "failed"
    payload["receipts"]["as_update"] = receipt()
    assert (
        "AS 시트 기재 : 완료"
        in send("device_loss", received_date="2025-01-01").json()["response"]
    )


def test_sms_is_suppressed_for_previously_linked_guardian(monkeypatch):
    send, _ = api(monkeypatch, output("information_update"))
    result = send("information_update", GUARDIAN).json()
    assert result["verified"] and result["sms"] == NO_SMS

@pytest.mark.parametrize("workflow", ["device_collection", "device_loss", "device_replacement",
                                      "fault_confirmation", "information_update"])
def test_missing_failure_template_returns_only_stopping_issue(monkeypatch, workflow):
    payload = output(workflow)
    payload.update(status="blocked", region=None, response="요청 보류")
    for key in payload["receipts"]:
        payload["receipts"][key] = receipt("skipped", False)
    key = next(iter(payload["receipts"]))
    payload["receipts"][key] = {**receipt("blocked", False), "reason":"대상 행이 두 개입니다."}
    payload.update(signal_status="not_checked", signal_checks=0)
    send, _ = api(monkeypatch, payload)
    data = send(workflow, manager="관리자", received_date="2025-01-01").json()
    assert not data["verified"] and data["response"] == data["kakao-reply"]
    assert data["response"].endswith("대상 행이 두 개입니다.")
    assert "■ 반영 영역" not in data["response"] and "감사합니다" not in data["response"]


def test_fault_uncertain_write_requires_verified_disconnection(monkeypatch):
    payload = output("fault_confirmation")
    payload.update(status="failed")
    payload["receipts"]["fault"] = receipt("unknown", False)
    send, _ = api(monkeypatch, payload)
    assert send("fault_confirmation", manager="가상", received_date="2025-01-01").json()["status"] == "failed"

@pytest.mark.parametrize("fields", permutations(("기기교체", NAME + "님", ADDRESS, "0217")))
def test_replacement_field_order_preserves_message_and_identity(monkeypatch, fields):
    send, requests = api(monkeypatch, output("device_replacement"))
    message = "/".join(fields)
    response = send("auto", message, manager="관리인")
    assert response.status_code == 200
    data = response.json()
    assert data["workflow_id"] == "device_replacement" and data["verified"] is True
    assert NAME + "님 교체한 기기 신호 확인" in data["kakao-reply"]
    assert json.loads(requests[1].content)["input"]["message"] == message


@pytest.mark.parametrize("source", ("kakao", "direct"))
def test_gwangmyeong_replacement_with_no_as_case_reports_completion(source):
    payload = output("device_replacement")
    payload["region"] = "광명"
    payload["subscriber_name"] = "김영기"
    payload["receipts"]["roster"]["rows"] = [59]
    payload["receipts"]["inventory"]["rows"] = [195, 213]
    payload["receipts"]["as_update"] = {
        "status": "skipped", "reason": "해당 기기교체 AS 건이 없습니다.",
        "rows": [], "changes": [], "verified": True,
    }
    message = "기기교체/김영기/시청로 101번길 12-14/00300111"
    from app.ax768_dispatch import format_response

    if source == "kakao":
        selected = command(message)
        assert selected is not None
        result = format_response(
            {**sheet_reply(payload, "device_replacement", selected[1], selected[2]),
             "workflow_id": "device_replacement"},
            "test-run",
        )
        assert "AS 시트 기재 : 패스" in result["response"]
    else:
        from app.ax768_information import normalize

        checked = normalize(
            payload, ("roster", "inventory", "as_update", "member"),
            "device_replacement",
        )
        result = format_response(
            {**checked, "workflow_id": "device_replacement"}, "test-run"
        )
    assert result["status"] == "completed" and result["verified"]
    assert result["issues"] == []
    assert result["receipts"]["as_update"]["status"] == "skipped"


@pytest.mark.parametrize("identity", [(NAME, ADDRESS), (NAME,), (ADDRESS,), ("2208",)])
def test_manual_collection_commands_and_verified_replies(monkeypatch, identity):
    for fields in permutations(("기기회수", "사망", *identity)):
        wf = "device_collection"
        message = "/".join(fields)
        assert command(message)[0] == wf
    payload = output(wf)
    if NAME not in identity:
        payload["collection_target"] = {"query":identity[0], "row":6, "serial":"00002208"}
    send, requests = api(monkeypatch, payload)
    data = send("auto", message, manager="관리인").json()
    assert data["verified"] and NAME + "님 기기회수 반영 완료" in data["kakao-reply"]
    sent = json.loads(requests[-1].content)["input"]
    assert sent["message"] == message and sent["collection_command_version"] == "2"


def test_nameless_collection_requires_a_receipt_for_the_requested_serial(monkeypatch):
    payload = output("device_collection")
    payload["collection_target"] = {"query":"2208", "row":6, "serial":"00009999"}
    send, _ = api(monkeypatch, payload)
    assert send("auto", "2208/기기회수/사망", manager="관리인").json()["status"] == "failed"


def test_mixed_collection_and_power_commands_do_not_dispatch(monkeypatch):
    send, calls = api(monkeypatch, {})
    result = send("auto", f"기기회수/전원연결/{ADDRESS}", manager="관리인").json()
    assert result["status"] == "needs_confirmation" and not calls


@pytest.mark.parametrize("metadata", [{}, {"manager": "이은경"}])
def test_collection_sender_is_optional_and_not_forwarded(monkeypatch, metadata):
    send, requests = api(monkeypatch, output("device_collection"))
    message = f"기기회수/사망/{NAME}/{ADDRESS}"
    response = send("device_collection", message, **metadata)
    assert response.json()["verified"]
    sent = json.loads(requests[-1].content)["input"]
    assert sent["message"] == message
    assert "manager" not in sent and "faulty" not in sent


@pytest.mark.parametrize("target", ["device_loss", "device_collection"])
@pytest.mark.parametrize("auto", [False, True])
@pytest.mark.parametrize("metadata", [{}, {"received_date": None}, {"received_date": ""},
                                     {"received_date": "2026-11-20"}])
def test_kakao_collection_and_loss_receipt_date(monkeypatch, target, auto, metadata):
    from datetime import datetime, timezone

    class Clock:
        @classmethod
        def now(cls, tz):
            assert str(tz) == "Asia/Seoul"
            # UTC is still November 26, but Korea has crossed midnight.
            return datetime(2026, 11, 26, 16, 0, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr("app.ax768_kakao.datetime", Clock)
    payload = output(target)
    payload.update(subscriber_name="이은경", addressee="이은경")
    send, requests = api(monkeypatch, payload)
    message = ("기기회수" if target == "device_collection" else "기기분실") + "/이은경/헌릉로8길58"
    response = send("auto" if auto else target, message, **metadata)
    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert "카톡을 받은 날짜를 확인" not in response.json()["response"]
    submitted = json.loads(requests[1].content)["input"]
    assert submitted["message"] == message
    assert submitted["received_date"] == (metadata.get("received_date") or "2026-11-27")
    assert submitted["source"] == "kakao"


@pytest.mark.parametrize("workflow", ["device_loss", "device_collection", "device_replacement",
                                     "installation_confirmation", "information_update"])
def test_workflow_preserves_address_typo_evidence(monkeypatch, workflow):
    payload = output(workflow)
    correction = {"original": "현릉로8길58", "corrected": "헌릉로8길58",
                  "reason": "현/헌의 철자 차이이며 건물번호가 같습니다."}
    payload["address_correction"] = correction
    send, _ = api(monkeypatch, payload)
    args = {"manager": "관리자"} if workflow == "device_replacement" else {}
    result = send(workflow, **args).json()
    assert result["status"] == "completed"
    assert result["address_correction"] == correction


@pytest.mark.parametrize("correction", [{}, {"original": "현릉로8길58", "corrected": "헌릉로8길58",
                                          "reason": "invalid\nreason"}])
def test_workflow_rejects_invalid_correction_evidence(monkeypatch, correction):
    payload = output("device_loss")
    payload["address_correction"] = correction
    send, _ = api(monkeypatch, payload)
    assert send("device_loss").json()["status"] == "failed"


@pytest.mark.parametrize("workflow", ["device_loss", "device_collection", "device_replacement",
                                     "information_update"])
def test_workflow_preserves_model_identity_evidence(monkeypatch, workflow):
    payload = output(workflow)
    review = {"member_id": 23938, "reference_name": "이은경", "stored_name": "이은경_기기분실",
              "reference_address": "헌릉로8길58", "stored_address": "헌릉로8길 58",
              "reason": "이름이 같고 업무 상태가 추가된 기록입니다."}
    payload["identity_review"] = review
    send, _ = api(monkeypatch, payload)
    args = {"manager": "관리자"} if workflow == "device_replacement" else {}
    result = send(workflow, **args).json()
    assert result["status"] == "completed"
    assert result["identity_review"] == review


@pytest.mark.parametrize("override", [{"member_id": 0}, {"member_id": True},
                                      {"reason": "bad\nreason"}, {"stored_name": ""}])
def test_workflow_rejects_invalid_identity_evidence(monkeypatch, override):
    payload = output("device_loss")
    payload["identity_review"] = {
        "member_id": 23938, "reference_name": "이은경", "stored_name": "이은경_기기분실",
        "reference_address": "헌릉로8길58", "stored_address": "헌릉로8길 58",
        "reason": "동일 인물", **override}
    send, _ = api(monkeypatch, payload)
    assert send("device_loss").json()["status"] == "failed"


@pytest.mark.parametrize("workflow", ("auto", "device_replacement"))
@pytest.mark.parametrize("metadata", ({}, {"manager": None}, {"manager": " "}, {"manager": "다른발신자"}))
def test_replacement_dispatch_does_not_require_or_forward_sender(monkeypatch, workflow, metadata):
    payload = output("device_replacement")
    payload["subscriber_name"] = "권태순"
    send, requests = api(monkeypatch, payload)
    message = "기기교체/권태순/영덕군 남정면 사암길 48-3/00100563"
    response = send(workflow, message, **metadata)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "completed" and result["verified"]
    sent = json.loads(requests[-1].content)
    assert sent["assistant_id"] == "ax768_device_replacement"
    assert sent["input"]["message"] == message
    assert "manager" not in sent["input"]
    assert "카톡을 보낸" not in result["response"]


def test_reviewed_roster_spelling_requires_matching_row():
    payload = output("information_update")
    fields = command("정보수정/주소/가상민/가상로 12/가상로 13")[1]
    review = dict(reference_name="가상민", stored_name=payload["subscriber_name"],
                  reference_address=fields[3], stored_address="가상로 12",
                  reason="이름 표기 차이", region=payload["region"],
                  row=payload["receipts"]["roster"]["rows"][0])
    payload["roster_identity_review"] = review
    result = sheet_reply(payload, "information_update", fields, "가상민")
    assert result["subscriber_name"] == review["stored_name"]
    review["row"] += 1
    with pytest.raises(ValueError):
        sheet_reply(payload, "information_update", fields, "가상민")
