"""Parse real FastAPI responses with the sibling desktop's production parser.

External workflows are simulated at their HTTP boundary; dispatcher and receipt
validation run unchanged. AX768_DESKTOP_ROOT overrides the sibling checkout path.
"""
import json
import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest

from conftest import authenticated_headers
import test_ax768_dispatch as dispatch_tests
import test_ax768_kakao_dispatch as kakao_tests
from test_ax768_workflow import payload, setup

PATH = "/api/ax768/runs"
PARSER = """
import json, sys
from app.api.unified_operations import parse_unified_result
responses = json.load(sys.stdin)
for body in responses:
    parsed = parse_unified_result(body)
    assert parsed.response == body['response'] == body['kakao-reply']
    assert parsed.completed == body['ok'] == body['verified']
    assert parsed.api_response == body
print(f'Accepted {len(responses)} backend responses')
"""


@pytest.fixture
def desktop_contract(monkeypatch):
    root = Path(os.environ.get("AX768_DESKTOP_ROOT", Path(__file__).resolve().parents[3] / "software/kakao-capture-agent"))
    if not (root / "app/api/unified_operations.py").is_file():
        pytest.skip("Set AX768_DESKTOP_ROOT to run production desktop parser parity")
    responses = []
    request = TestClient.request

    def capture(self, method, url, **kwargs):
        response = request(self, method, url, **kwargs)
        if str(url) == PATH and response.status_code == 200:
            responses.append(response.json())
        return response

    monkeypatch.setattr(TestClient, "request", capture)
    yield responses
    assert responses, "No backend responses exercised"
    # Both projects use the top-level `app` package; isolate imports by process.
    checked = subprocess.run(
        [sys.executable, "-c", PARSER], cwd=root,
        env={**os.environ, "PYTHONPATH": str(root), "PYTHONDONTWRITEBYTECODE": "1"},
        input=json.dumps(responses), text=True, capture_output=True, timeout=30,
    )
    assert checked.returncode == 0, checked.stderr


@pytest.mark.parametrize("action", ["위치조정", "전원연결"])
@pytest.mark.parametrize("outcome", ["completed", "as_skip", "disconnected", "unknown", "invalid", "timeout", "stale", "not_found"])
def test_device_results_parse(monkeypatch, desktop_contract, action, outcome):
    result = payload()
    result["member_note"]["note"] = "2026-11-04 [현지관리자 방문] " + ("기기위치조정" if action == "위치조정" else action)
    if outcome == "as_skip":
        result.update(as_lookup={"status": "not_found"}, as_update={"status": "skipped", "verified": False})
    if outcome == "disconnected":
        result.update(status="disconnected", member_note=None, as_lookup={"status": "skipped"}, as_update={"status": "skipped", "verified": False})
        result["signal"].update(status="disconnected", connected=False, fresh=False)
    if outcome == "unknown":
        result.update(status="failed")
        result["member_note"].update(status="unknown", verified=False, reason="저장 여부를 확인하지 못했습니다.")
    if outcome == "invalid":
        result["member_note"]["verified"] = False
    if outcome == "not_found":
        result.update(status="not_found", roster={"status": "not_found"}, signal={"status": "skipped"},
                      member_note=None, as_lookup={"status": "skipped"}, as_update={"status": "skipped", "verified": False})
    client, requests = setup(monkeypatch, result=result, error=outcome == "timeout", version="0" if outcome == "stale" else "5")
    response = client.post(PATH, json={"workflow_id": "device_adjustment_power", "message": f"{action}/김순옥/울진북로 164"}, headers=authenticated_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is (outcome in {"completed", "as_skip"})
    assert bool(body["issues"]) is not body["ok"]
    assert len(requests) == (0 if outcome == "stale" else 1)
    if outcome not in {"invalid", "timeout", "stale"}:
        assert all(key in body for key in ("signal", "as_lookup", "as_update", "member_note"))
    if outcome == "unknown":
        assert body["issues"][0]["code"] == "SAVE_UNVERIFIED"
        assert body["issues"][0]["stage"] == "member_note"


def test_clarification_ids_are_unique(monkeypatch, desktop_contract):
    client, requests = setup(monkeypatch)
    bodies = [client.post(PATH, json={"message": "안녕하세요"}, headers=authenticated_headers()).json() for _ in range(2)]
    assert bodies[0]["id"] != bodies[1]["id"]
    assert all(body["status"] == "needs_confirmation" for body in bodies)
    assert not requests


@pytest.mark.parametrize("workflow", kakao_tests.SAMPLES)
def test_kakao_completions_parse(monkeypatch, desktop_contract, workflow):
    kakao_tests.test_each_kakao_command_reaches_versioned_graph(monkeypatch, workflow, True)


@pytest.mark.parametrize("selection", [{}, {"workflow_id": "auto"}, {"workflow_id": "new_installation"}, {"source": "kakao", "workflow_id": "new_installation"}])
def test_installation_all_outcomes_parse(monkeypatch, desktop_contract, selection):
    dispatch_tests.test_new_installation_returns_frontend_sms_after_verified_registration(monkeypatch, selection)


@pytest.mark.parametrize("test", [
    kakao_tests.test_partial_updates_show_actual_stages_and_uncertain_write,
    kakao_tests.test_installation_negative_requires_all_regions,
    kakao_tests.test_id_mismatch_and_graph_version_gate,
    kakao_tests.test_verified_addition_returns_only_requested_sms,
    kakao_tests.test_replacement_offline_holds_all_stages,
    dispatch_tests.test_installation_confirmation_dispatch,
    dispatch_tests.test_fault_confirmation_dispatch_and_verified_receipt,
])
def test_other_return_paths_parse(monkeypatch, desktop_contract, test):
    test(monkeypatch)


@pytest.mark.parametrize("reply", ["가" * 5000, "\x00\x01", "", "  \n "])
def test_reply_bounds_and_empty_output_fail_closed(monkeypatch, desktop_contract, reply):
    result = payload()
    result.update(status="failed", member_note=None, response=reply,
                  as_lookup={"status": "failed"}, as_update={"status": "skipped", "verified": False})
    client, _ = setup(monkeypatch, result=result)
    body = client.post(PATH, json={"workflow_id": "device_adjustment_power", "message": "위치조정/김순옥/울진북로 164"}, headers=authenticated_headers()).json()
    assert not body["ok"] and 0 < len(body["response"]) <= 2000
    assert "\x00" not in body["response"]


@pytest.mark.parametrize("operation", ["saved", "not_found", "unknown"])
def test_legacy_member_case_uses_verified_outcome(monkeypatch, desktop_contract, operation):
    from test_ax768_member_note import BODY, client, receipt
    api, _ = client(monkeypatch, result=receipt(operation))
    body = api.post(PATH, json=BODY, headers=authenticated_headers()).json()
    assert body["workflow_id"] == "ax768_case"
    assert body["ok"] is (operation == "saved")


def test_whitespace_reason_has_nonempty_issue(monkeypatch, desktop_contract):
    result = kakao_tests.output("information_update")
    result["status"] = "blocked"
    result["response"] = " "
    result["receipts"] = {stage: {**kakao_tests.receipt("blocked", False), "reason": " "}
                          for stage in result["receipts"]}
    send, _ = kakao_tests.api(monkeypatch, result)
    body = send("information_update").json()
    assert all(issue["message"].strip() for issue in body["issues"])
