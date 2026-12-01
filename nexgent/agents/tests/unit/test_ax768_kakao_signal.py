import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from workflows.ax768 import kakao_signal as flow


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fault,readings,times,result",
    [
        (False, ["confirmed"], [0], "confirmed"),
        (False, ["unverified", "confirmed"], [0, 15], "confirmed"),
        (False, ["disconnected"] * 2, [0, 15], "disconnected"),
        (False, ["unverified", "disconnected"], [0, 15], "unverified"),
        (True, ["disconnected"] * 13, list(range(0, 181, 15)), "disconnected"),
        (True, ["disconnected", "confirmed"], [0, 15], "confirmed"),
        (True, ["disconnected", "unverified"], [0, 15], "unverified"),
    ],
)
async def test_observation_schedule(monkeypatch, fault, readings, times, result):
    from types import SimpleNamespace

    now = 0
    observed = []

    async def sleep(seconds):
        nonlocal now
        now += seconds

    async def check(client, imei, serial, deadline):
        assert serial == ("00300001" if fault else None)
        observed.append(now)
        return readings[len(observed) - 1]

    monkeypatch.setattr(
        flow,
        "asyncio",
        SimpleNamespace(
            sleep=sleep, get_running_loop=lambda: SimpleNamespace(time=lambda: now)
        ),
    )
    monkeypatch.setattr(flow, "check_signal", check)
    monkeypatch.setattr(flow.httpx, "AsyncClient", lambda **_: AsyncMock())
    monkeypatch.setattr(flow.AnsimkClient, "from_env", lambda _: object())
    evidence = await flow.observe_signal(
        "123456789012345", "00300001" if fault else None, fault=fault
    )
    assert observed == times
    assert evidence == {
        "signal_checks": len(times),
        "signal_window_seconds": times[-1],
        "signal_status": result,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("update", "expected"),
    [
        ({"sn": "1", "connected": False, "fresh": False}, "disconnected"),
        ({"sn": "1"}, "confirmed"),
        ({}, "confirmed"),
        ({"imei": "000000000000001"}, "unverified"),
        ({"imei": "000000000000001", "connected": False}, "unverified"),
        ({"fresh": False}, "unverified"),
    ],
)
async def test_replacement_ping_uses_inventory_imei(tmp_path, update, expected):
    imei = "223456789012345"

    def ping(request):
        assert request.method == "POST" and request.url.path == "/api/admin/ping"
        assert json.loads(request.content) == {"sn": imei}
        return httpx.Response(
            200, json={"imei": imei, "connected": True, "fresh": True, **update}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(ping)) as http:
        http.cookies.set(
            "device_check_session", "fixture", domain="dev-check.ansimk.com"
        )
        client = flow.AnsimkClient(
            http, code_file=tmp_path / "unused", session_file=tmp_path / "unused"
        )
        status = await flow.check_signal(
            client, imei, None, asyncio.get_running_loop().time() + 5
        )
    assert status == expected
