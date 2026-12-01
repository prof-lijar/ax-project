"""Exercise failed-run analysis via the registered graphs and model boundary."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from workflows.ax768 import device_loss, issue_summary, new_installation
from workflows.ax768.information_update import receipt

REASON = "가입자와 보호자의 연결을 확인하지 못했습니다."
DRAFT = {
    "evidence": "보호자의 연결을 확인하지 못했습니다",
    "explanation": "보호자 연결 여부를 확인할 수 없어 등록을 마칠 수 없습니다.",
    "next_check": "마스터페이지에서 가입자와 보호자의 연결 상태를 대조해 주세요.",
}


@pytest.fixture
def model(monkeypatch):
    calls = []

    class Model:
        draft = DRAFT
        finish_reason = "stop"

        def __init__(self, settings):
            assert settings.max_attempts == 1

        async def complete_structured(self, messages, **options):
            assert options["schema_name"] == "ax768_issue_analysis"
            calls.append(json.loads(messages[1]["content"]))
            if isinstance(self.draft, Exception):
                raise self.draft
            return SimpleNamespace(
                text=json.dumps(self.draft), finish_reason=self.finish_reason
            )

        async def aclose(self):
            pass

    monkeypatch.setenv("OPENAI_BASE_URL", "https://unused.example")
    monkeypatch.setenv("OPENAI_MODEL", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setattr(issue_summary, "OpenAICompatibleChatModel", Model)
    return Model, calls


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("graph", "workflow", "body"),
    [
        (
            device_loss.graph,
            "기기분실",
            {
                "loss_version": "1",
                "received_date": "2026-02-30",
                "message": "기기분실/가상인/가상로 58",
            },
        ),
        (
            new_installation.graph,
            "신규설치",
            {
                "installation_version": "4",
                "manager": "김하늘",
                "received_date": "2026-11-01",
                "message": "동의서 미첨부",
            },
        ),
    ],
)
async def test_registered_graph_analyzes_a_blocked_run(model, graph, workflow, body):
    client, calls = model
    # Derive the exact input validation reason from the same workflow in this fixture.
    run = device_loss.run if workflow == "기기분실" else new_installation.run
    raw = await run(body)
    reason = raw["receipts"]["roster"]["reason"]
    client.draft = {
        "evidence": reason,
        "explanation": "입력 정보를 확인할 수 없어 접수가 보류되었습니다.",
        "next_check": "요청에 필요한 항목을 확인해 주세요.",
    }
    out = await graph.ainvoke(body)
    assert out["status"] == "blocked" and out["receipts"] == raw["receipts"]
    assert (
        out["issue_summary"]
        == client.draft["explanation"] + "\n" + client.draft["next_check"]
    )
    assert calls == [
        {
            "workflow": workflow,
            "stage": "요청 입력",
            "status": "blocked",
            "write_outcome": "blocked",
            "reason": reason,
            "verified_stages": [],
        }
    ]
    assert issue_summary.after_run({"status": "completed"}) == "__end__"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "problem",
    [
        None,
        "timeout",
        "ungrounded",
        "fabricated_id",
        "claims_success",
        "claims_unsaved",
        "truncated",
        "malformed",
    ],
)
async def test_uncertain_master_write_and_model_fallback(model, problem):
    client, calls = model
    state = {
        "status": "failed",
        "response": REASON,
        "receipts": {
            "roster": receipt(
                "updated", "시트 값 확인", [10], ["비공개 명부 값"], True
            ),
            "inventory": receipt("updated", "시트 값 확인", [8], ["비공개 S/N"], True),
            "member": receipt("unknown", REASON, [9], ["비공개 연락처"]),
        },
    }
    original = deepcopy(state)
    if problem == "timeout":
        client.draft = TimeoutError()
    elif problem == "ungrounded":
        client.draft = {**DRAFT, "evidence": "전원 연결이 해제됨"}
    elif problem == "fabricated_id":
        client.draft = {**DRAFT, "next_check": "대상자 123번을 확인해 주세요."}
    elif problem == "claims_success":
        client.draft = {**DRAFT, "explanation": "등록이 완료되었습니다."}
    elif problem == "claims_unsaved":
        client.draft = {**DRAFT, "explanation": "마스터페이지에 저장되지 않았습니다."}
    elif problem == "truncated":
        client.finish_reason = "length"
    elif problem == "malformed":
        client.draft = {"explanation": "사유 없음"}
    update = await issue_summary.summarize_issue(state, workflow="신규설치")
    assert set(update) == {"issue_summary"} and state == original
    text = update["issue_summary"]
    assert text.startswith(
        REASON if problem else DRAFT["explanation"] + "\n" + DRAFT["next_check"]
    )
    assert "반영 확인: 가입자 명부, 기기 시트." in text
    assert text.endswith("재실행 전에 마스터페이지의 실제 저장 내용을 확인해 주세요.")
    assert len(calls) == 1 and "비공개" not in str(calls)
