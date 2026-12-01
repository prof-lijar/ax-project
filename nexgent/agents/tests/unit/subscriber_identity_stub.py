"""Synthetic model transport for identity-gate and workflow tests."""

import json
from types import SimpleNamespace

from ax_integrations import subscriber_identity


def install_identity_model(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "http://model.invalid")
    monkeypatch.setenv("OPENAI_MODEL", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    state = SimpleNamespace(
        calls=[], verdict="same", text=None, finish="stop", after=None
    )

    class Model:
        def __init__(self, settings):
            assert settings.max_attempts == 1 and settings.timeout_seconds == 15

        async def complete_structured(self, messages, **kwargs):
            assert kwargs["schema_name"] == "subscriber_identity_review"
            payload = json.loads(messages[1]["content"])
            state.calls.append(payload)
            if state.after:
                state.after()
            text = (
                state.text
                if state.text is not None
                else json.dumps(
                    {
                        "decisions": [
                            {
                                "id": row["id"],
                                "verdict": state.verdict,
                                "reason": "업무 상태 표현이 붙은 동일 가입자 이름입니다.",
                            }
                            for row in payload["candidates"]
                        ]
                    },
                    ensure_ascii=False,
                )
            )
            return SimpleNamespace(text=text, finish_reason=state.finish)

        async def aclose(self):
            pass

    monkeypatch.setattr(subscriber_identity, "OpenAICompatibleChatModel", Model)
    return state
