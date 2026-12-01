"""Scenario H17 roster writes, receipt dates and installation-count boundaries."""

from datetime import date

import httpx
import pytest
from test_ax768_device_collection import ADDRESS, DAY, INPUT, NAME, SERIAL, TODAY, setup

from workflows.ax768 import collection_roster as policy
from workflows.ax768 import collection_sheets as sheets
from workflows.ax768 import device_collection as flow


@pytest.mark.asyncio
@pytest.mark.parametrize("region", ["울진", "영덕"])
@pytest.mark.parametrize("count", [2999, 3000, 3001])
async def test_regional_columns_and_capacity(monkeypatch, region, count):
    roster, inv, case, member, writes = setup(monkeypatch, region)
    cfg, rule = sheets.REGIONS[region], policy.POLICIES[region]
    status, memo = ("AP6", "AS6") if region == "울진" else ("AK6", "AN6")
    roster.update(
        {rule.installed + "6": "완료", status: "기존 상태", memo: "기존 비고"}
    )

    async def current(*args):
        return count

    monkeypatch.setattr(sheets, "installation_count", current)
    result = await flow.run(
        {
            **INPUT,
            "source": "kakao",
            "kakao_version": "1",
            "message": f"기기회수/철회요청/{NAME}/{ADDRESS}",
            "received_date": "2026-11-20",
        }
    )
    assert result["status"] == "completed", result
    assert roster[rule.collected + "6"] == "회수완료"
    assert roster[rule.received + "6"] == DAY - 3
    assert roster[rule.installed + "6"] == ("" if count > 3000 else "완료")
    assert roster[status] == ("기존 상태" if count > 3000 else "대시보드 삭제필요")
    visit = "" if region == "울진" and count > 3000 else "[현지관리자 방문] "
    assert roster[memo] == f"26.11.23 {visit}{NAME}님 기기회수/철회 요청\n기존 비고"
    assert roster[cfg.serial + "6"] == SERIAL
    assert inv[cfg.checked + "2"] == case["X7"] == DAY
    assert writes and member.ops


@pytest.mark.asyncio
async def test_gwangmyeong_keeps_processing_date_and_installer(monkeypatch):
    roster, _, _, _, _ = setup(monkeypatch, "광명")

    async def no_count(*args):
        pytest.fail("광명 does not use the installation-count branch")

    monkeypatch.setattr(sheets, "installation_count", no_count)
    result = await flow.run({**INPUT, "received_date": "2026-11-20"})
    assert result["status"] == "completed", result
    assert (roster["AB4"], roster["AE4"], roster["AF4"]) == (
        "회수완료",
        DAY,
        "명부관리자",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "initial,latest,blocked",
    [(3000, 3001, True), (3001, 3000, True), (2999, 3000, False), (3002, 3001, False)],
)
async def test_capacity_rechecked_before_first_write(
    monkeypatch, initial, latest, blocked
):
    _, _, _, member, writes = setup(monkeypatch, "울진")
    counts = iter([initial, latest])

    async def current(*args):
        return next(counts)

    monkeypatch.setattr(sheets, "installation_count", current)
    result = await flow.run(INPUT)
    assert (result["status"] == "blocked") is blocked, result
    if blocked:
        assert not writes and not member.ops
    else:
        assert result["status"] == "completed"


@pytest.mark.asyncio
@pytest.mark.parametrize("installed", ["", "대기"])
async def test_only_completed_installation_flag_is_cleared(monkeypatch, installed):
    roster, _, _, _, _ = setup(monkeypatch, "영덕")
    roster["AC6"] = installed

    async def current(*args):
        return 3001

    monkeypatch.setattr(sheets, "installation_count", current)
    assert (await flow.run(INPUT))["status"] == "completed"
    assert roster["AC6"] == installed


@pytest.mark.asyncio
@pytest.mark.parametrize("problem", ["header", "formula", "count"])
async def test_missing_column_or_invalid_count_prevents_writes(monkeypatch, problem):
    roster, _, _, member, writes = setup(monkeypatch, "울진")
    if problem == "header":
        roster["AR4"] = "wrong"
    elif problem == "formula":
        roster["AR6"] = "=TODAY()"
    else:

        async def invalid(*args):
            raise ValueError("설치 수를 확인해 주세요.")

        monkeypatch.setattr(sheets, "installation_count", invalid)
    assert (await flow.run(INPUT))["status"] == "blocked"
    assert not writes and not member.ops


@pytest.mark.asyncio
@pytest.mark.parametrize("received", [None, "", "2026-11-20", "2026-11-23"])
async def test_receipt_date_defaults_and_history(monkeypatch, received):
    roster, _, _, _, _ = setup(monkeypatch, "울진")
    assert (await flow.run({**INPUT, "received_date": received}))[
        "status"
    ] == "completed"
    expected = date.fromisoformat(received) if received else TODAY
    assert roster["AR6"] == (expected - date(1899, 12, 30)).days


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "received", ["2026-11-24", "2026-02-30", "20261120", "26.11.20", 123]
)
async def test_invalid_date_fails_before_external_access(monkeypatch, received):
    setup(monkeypatch, "울진")

    def no_http(*args, **kwargs):
        pytest.fail("Invalid receipt date must fail before external reads")

    monkeypatch.setattr(flow.httpx, "AsyncClient", no_http)
    assert (await flow.run({**INPUT, "received_date": received}))["status"] == "blocked"


@pytest.mark.asyncio
@pytest.mark.parametrize("region", ["울진", "영덕"])
@pytest.mark.parametrize(
    "value", [3000, 3001.0, None, "3,001", "#ERROR!", -1, 3.5, True]
)
async def test_installation_count_reads_pinned_numeric_cell(region, value):
    rule = policy.POLICIES[region]
    requests = []

    def respond(request):
        requests.append(request)
        assert request.method == "GET"
        if request.url.path.endswith("/values:batchGet"):
            assert (
                request.url.params["ranges"] == f"'실시간 설치 현황'!{rule.count_cell}"
            )
            assert request.url.params["valueRenderOption"] == "UNFORMATTED_VALUE"
            return httpx.Response(200, json={"valueRanges": [{"values": [[value]]}]})
        return httpx.Response(
            200,
            json={
                "sheets": [
                    {
                        "properties": {
                            "sheetId": rule.status_gid,
                            "title": "실시간 설치 현황",
                        }
                    }
                ]
            },
        )

    async def token():
        return "fake"

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        if type(value) in (int, float) and value >= 0 and int(value) == value:
            assert (
                await policy.installation_count(http, token, "test_book", region)
                == value
            )
        else:
            with pytest.raises(ValueError, match="설치 수"):
                await policy.installation_count(http, token, "test_book", region)
    assert len(requests) == 2
