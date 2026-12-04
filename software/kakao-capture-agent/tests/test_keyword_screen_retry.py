import json
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from app.api.incoming_llm import IncomingAnalysisError, IncomingLLM
from app.api.workflow_llm import LLMConnectionError, LLMSettings
from app.automation.keyword_visual_catch import KeywordVisualCatchWorkflow
from app.capture.screen_capture import encode_png
from app.models import AgentError, Cancelled
from app.storage.image_reply_queue import ImageReplyQueue


def screen(server, frame, cancel):
    workflow = object.__new__(KeywordVisualCatchWorkflow)
    workflow.jobs = SimpleNamespace(max_analysis_attempts=ImageReplyQueue.max_analysis_attempts)
    llm = IncomingLLM(
        LLMSettings("https://llm.test/v1/chat/completions", "vision", 5),
        "synthetic-key", httpx.MockTransport(server),
    )
    png = encode_png(frame)
    return workflow.screen(llm, png, png, False, cancel)


@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError])
def test_screening_recovers_on_same_frames_after_two_failures(frame, failure, caplog):
    requests = []
    cancel = threading.Event()
    cancel.wait = Mock(return_value=False)

    def server(request):
        requests.append(request.content)
        if len(requests) < 3:
            raise failure("private transport details")
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "stop",
            "message": {"content": '{"kind":"none","text":"","sender":"","is_ai":false}'},
        }]})

    assert screen(server, frame, cancel) is None
    assert len(requests) == 3 and requests[0] == requests[1] == requests[2]
    assert [call.args[0] for call in cancel.wait.call_args_list] == [5, 10]
    assert "retry 2/2" in caplog.text
    assert "private transport details" not in caplog.text


def test_screening_stops_retrying_after_three_failures(frame):
    server = Mock(side_effect=httpx.ReadTimeout("private transport details"))
    cancel = threading.Event()
    cancel.wait = Mock(return_value=False)
    with pytest.raises(LLMConnectionError, match="after 3 attempts"):
        screen(server, frame, cancel)
    assert server.call_count == 3
    assert cancel.wait.call_count == 2


def test_length_limited_screening_raises_budget_once_then_stops(frame):
    budgets = []
    cancel = threading.Event()
    cancel.wait = Mock(return_value=False)

    def server(request):
        budgets.append(json.loads(request.content)["max_tokens"])
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "length", "message": {"content": "{"},
        }]})

    with pytest.raises(IncomingAnalysisError) as error:
        screen(server, frame, cancel)
    assert error.value.category == "LLM output token limit reached"
    assert budgets == [4096, 8192]
    cancel.wait.assert_not_called()


def test_length_limited_screening_recovers_at_larger_budget(frame):
    budgets = []

    def server(request):
        budgets.append(json.loads(request.content)["max_tokens"])
        if len(budgets) == 1:
            return httpx.Response(200, json={"choices": [{
                "finish_reason": "length", "message": {"content": "{"},
            }]})
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "stop",
            "message": {"content": '{"kind":"none","text":"","sender":"","is_ai":false}'},
        }]})

    assert screen(server, frame, threading.Event()) is None
    assert budgets == [4096, 8192]


def test_stop_during_backoff_prevents_another_request(frame):
    server = Mock(side_effect=httpx.ConnectError("unavailable"))
    cancel = threading.Event()
    cancel.wait = Mock(side_effect=lambda seconds: cancel.set())
    with pytest.raises(Cancelled):
        screen(server, frame, cancel)
    assert server.call_count == 1


@pytest.mark.parametrize("status", [401, 429, 500])
def test_http_rejection_does_not_enter_connection_retry(frame, status):
    server = Mock(return_value=httpx.Response(status))
    cancel = threading.Event()
    cancel.wait = Mock(return_value=False)
    with pytest.raises(AgentError, match=f"HTTP {status}"):
        screen(server, frame, cancel)
    assert server.call_count == 1
    cancel.wait.assert_not_called()
