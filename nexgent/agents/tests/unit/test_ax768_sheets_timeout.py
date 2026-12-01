"""Sheets read deadlines are separate from business writes and other API calls."""

import httpx
import pytest
from ax_integrations.google_sheets import GoogleSheetsClient


async def token():
    return "test-token"


@pytest.mark.asyncio
async def test_slow_read_budget_does_not_change_writes_or_shared_client():
    observed = []

    def handle(request):
        observed.append((request.method, request.extensions["timeout"]))
        return httpx.Response(200, json={})

    timeout = httpx.Timeout(20, connect=7, write=11, pool=3)
    async with httpx.AsyncClient(timeout=timeout, transport=httpx.MockTransport(handle)) as http:
        sheets = GoogleSheetsClient("test-sheet", token, client=http)
        await sheets.metadata()
        await sheets._request("GET", "/values:batchGet")
        await sheets._request("POST", ":batchUpdate", json={})
        await sheets._request("PUT", "/values/AS!A1", json={})
        await http.get("https://example.test/other-api")
        assert http.timeout == timeout

    for method, budget in observed[:2]:
        assert method == "GET"
        assert budget == {"connect": 7, "read": 60, "write": 11, "pool": 3}
    for _, budget in observed[2:]:
        assert budget == {"connect": 7, "read": 20, "write": 11, "pool": 3}


@pytest.mark.asyncio
@pytest.mark.parametrize("read_limit", [90, None])
async def test_longer_or_disabled_client_read_limit_is_preserved(read_limit):
    def handle(request):
        assert request.extensions["timeout"]["read"] == read_limit
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(20, read=read_limit), transport=httpx.MockTransport(handle)
    ) as http:
        await GoogleSheetsClient("test-sheet", token, client=http).metadata()


@pytest.mark.asyncio
@pytest.mark.parametrize("override", [5, None])
async def test_explicit_request_timeout_is_preserved(override):
    def handle(request):
        assert request.extensions["timeout"]["read"] == override
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(timeout=20, transport=httpx.MockTransport(handle)) as http:
        await GoogleSheetsClient("test-sheet", token, client=http)._request(
            "GET", "/values:batchGet", timeout=override
        )
