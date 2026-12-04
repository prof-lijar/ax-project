"""Device-loss scenarios use in-memory rosters, inventory and a master member."""

import pytest
from test_ax768_device_collection import ADDRESS, DAY, NAME, SERIAL, TODAY, setup

from workflows.ax768 import collection_sheets as sheets
from workflows.ax768 import device_loss as flow

REQUEST = {
    "loss_version": "1",
    "received_date": TODAY.isoformat(),
    "message": f"기기분실/{NAME}/{ADDRESS}",
}


def scenario(monkeypatch, tmp_path, region, *, with_as=False):
    roster, inv, cases, member, writes = setup(monkeypatch, region)
    monkeypatch.setattr(
        flow, "auth_settings", lambda: (lambda _: None, "TEST_COLLECTION_TOKEN")
    )
    monkeypatch.setattr(flow, "korea_today", lambda: TODAY)
    monkeypatch.setenv("AX768_ANSIMK_SESSION_FILE", str(tmp_path / "session"))
    roster.update(flow.ROSTER_HEADERS[region])
    reason = "P" if region == "광명" else "Q"
    inv[reason + "1"] = "분실사유"
    if with_as:
        return roster, inv, cases, member, writes
    return roster, inv, member, writes


@pytest.mark.asyncio
@pytest.mark.parametrize("region", sheets.REGIONS)
async def test_loss_and_identical_replay(monkeypatch, tmp_path, region):
    roster, inv, member, writes = scenario(monkeypatch, tmp_path, region)
    result = await flow.graph.ainvoke(REQUEST)
    assert result["status"] == "completed", result["response"]
    assert result["region"] == region and result["addressee"] == NAME
    assert all(r["verified"] for r in result["receipts"].values())
    if region == "광명":
        assert (roster["AH4"], roster["AI4"]) == (SERIAL, DAY)
        assert (inv["N2"], inv["O2"], inv["P2"]) == ("가입자 분실", DAY, "가입자분실")
    else:
        if region == "울진":
            assert (roster["AH6"], roster["AI6"]) == ("분실접수", DAY)
            assert "N2" not in inv
        else:
            assert roster["AG6"] == "기기분실"
        assert (inv["O2"], inv["P2"], inv["Q2"]) == ("가입자 분실", DAY, "가입자분실")
    assert inv["L2"] == "가입자 기기 분실/2026.11.23\n인수기록"
    assert member.member["general_notes"] == "2026.11.23 기기분실\n기존 메모\n"
    assert member.member["full_name"] == NAME + "_기기분실"
    assert (await flow.run(REQUEST))["status"] == "completed"
    assert member.ops == ["close"]
    cfg = sheets.REGIONS[region]
    assert writes == [cfg.roster_gid, cfg.inventory_gid]
    assert (await flow.run({**REQUEST, "received_date": "2026-11-22"}))[
        "status"
    ] == "blocked"
    assert len(writes) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "problem", ["typo", "ambiguous", "formula", "imei", "master", "date", "future"]
)
async def test_preflight_stops_writes(monkeypatch, tmp_path, problem):
    roster, inv, member, writes = scenario(monkeypatch, tmp_path, "울진")
    inputs = dict(REQUEST)
    if problem == "typo":
        roster["C6"] = "김바다"
    if problem == "ambiguous":
        roster.update(C7=NAME, H7=ADDRESS)
    if problem == "formula":
        inv["Q2"] = "=A1"
    if problem == "imei":
        roster.update(Z6=SERIAL[-4:], AA6="123456789012345")
        inv["D2"] = "000000000000000"
    if problem == "master":
        member.member["address"] = "다른로 7"
    if problem == "date":
        inputs["received_date"] = "2026-02-30"
    if problem == "future":
        inputs["received_date"] = "2026-11-24"
    result = await flow.run(inputs)
    assert result["status"] == "blocked"
    if problem == "typo":
        assert result["response"] == flow.TYPO_REPLY
        assert "일치하는 행을 찾지 못했습니다" in result["receipts"]["roster"]["reason"]
    assert writes == member.ops == []


@pytest.mark.asyncio
async def test_unknown_master_preserves_sheet_receipts(monkeypatch, tmp_path):
    _, _, member, writes = scenario(monkeypatch, tmp_path, "영덕")

    async def timeout(*args):
        raise TimeoutError()

    monkeypatch.setattr(member, "close_member", timeout)
    result = await flow.run(REQUEST)
    assert result["status"] == "failed" and len(writes) == 2
    assert result["receipts"]["member"]["status"] == "unknown"
    assert all(result["receipts"][s]["verified"] for s in ["roster", "inventory"])


@pytest.mark.asyncio
async def test_uljin_replacement_is_current_device_on_replay(monkeypatch, tmp_path):
    roster, inv, _, writes = scenario(monkeypatch, tmp_path, "울진")
    roster.update(AH6="교체완료", AJ6="1234", AK6="123456789012345")
    inv.update(C3="00001234", D3=roster["AK6"], H3=NAME)
    for _ in range(2):
        assert (await flow.run(REQUEST))["status"] == "completed"
    assert len(writes) == 2 and inv["Q3"] == "가입자분실" and "Q2" not in inv


def test_kakao_ocr_and_single_request():
    assert flow.parse_loss(f"[관리자] [오전 10:30] 기기분실/{NAME}/{ADDRESS}") == {
        "name": NAME,
        "address": ADDRESS,
    }
    assert (
        flow.parse_loss(f"기기분실\n가입자명: {NAME}\n도로명 주소: {ADDRESS}")["name"]
        == NAME
    )
    for bad in (
        REQUEST["message"] + "/취소",
        REQUEST["message"] + "\n" + REQUEST["message"],
        "기기회수/김하늘/가상로 58",
        "기기분실/김하늘/가상로 58?",
    ):
        with pytest.raises(ValueError):
            flow.parse_loss(bad)


@pytest.mark.asyncio
async def test_scenario_bare_name_and_short_address(monkeypatch, tmp_path):
    roster, inv, member, _ = scenario(monkeypatch, tmp_path, "울진")
    registered = "넥스터_이은경"
    address = "서울 서초구 헌릉로8길 58 (서초더샵포레)"
    roster.update(C6=registered, H6="헌릉로 8길58")
    inv["H2"] = registered
    member.member.update(full_name=registered, address=address)
    result = await flow.run({**REQUEST, "message": "기기분실/이은경/헌릉로8길58"})
    assert result["status"] == "completed" and result["addressee"] == "이은경"
    assert member.member["full_name"] == registered + "_기기분실"


@pytest.mark.asyncio
async def test_different_receipt_date_after_partial_loss(monkeypatch, tmp_path):
    _, inv, member, writes = scenario(monkeypatch, tmp_path, "영덕")
    inv.update(O2="가입자 분실", P2=DAY - 2)
    result = await flow.run(REQUEST)
    assert (
        result["status"] == "blocked"
        and result["receipts"]["inventory"]["status"] == "blocked"
    )
    assert writes == member.ops == []


@pytest.mark.asyncio
@pytest.mark.parametrize("region", sheets.REGIONS)
@pytest.mark.parametrize("eligible", [True, False])
async def test_chat_loss_checks_collection_cases_and_preserves_closed_history(
    monkeypatch, tmp_path, region, eligible
):
    _, _, cases, _, writes = scenario(monkeypatch, tmp_path, region, with_as=True)
    cases.update(C8="기기회수", S8="처리완료", Y8="회수완료", X8=DAY - 1)
    if not eligible:
        cases["E7"] = "광명" if region == "울진" else "울진"
    request = {**REQUEST, "source": "kakao", "kakao_version": "1"}
    for _ in range(2):
        result = await flow.graph.ainvoke(request)
        assert result["status"] == "completed", result["response"]
        assert result["subscriber_name"] == NAME
        assert list(result["receipts"]) == [
            "roster",
            "inventory",
            "as_update",
            "member",
        ]
        rec = result["receipts"]["as_update"]
        assert rec["verified"] and rec["rows"] == ([7] if eligible else [])
        assert rec["status"] == ("updated" if eligible else "skipped")
    assert (cases["S8"], cases["Y8"], cases["X8"]) == ("처리완료", "회수완료", DAY - 1)
    if eligible:
        assert (cases["S7"], cases["Y7"], cases["X7"]) == (
            "처리완료",
            "회수불가-분실",
            DAY,
        )
    assert writes.count(2142794645) == int(eligible)


@pytest.mark.asyncio
async def test_loss_unverified_as_lookup_blocks_every_write(monkeypatch, tmp_path):
    _, _, cases, member, writes = scenario(monkeypatch, tmp_path, "울진", with_as=True)
    cases["Y6"] = "changed"

    async def unavailable(_):
        raise ValueError()

    from workflows.ax768 import issue_summary

    monkeypatch.setattr(issue_summary, "analyze", unavailable)
    result = await flow.graph.ainvoke(
        {**REQUEST, "source": "kakao", "kakao_version": "1"}
    )
    assert (
        result["status"] == "blocked"
        and result["receipts"]["as_update"]["status"] == "blocked"
    )
    assert result["issue_summary"] and not writes and not member.ops


@pytest.mark.asyncio
async def test_kakao_loss_as_write_uncertain_stops_master(monkeypatch, tmp_path):
    from ax_integrations.google_sheets import SheetsError
    from test_ax768_device_collection import MemoryTable

    _, _, cases, member, _ = scenario(monkeypatch, tmp_path, "영덕", with_as=True)
    write = MemoryTable.write

    async def lost_reply(table, before, changes):
        await write(table, before, changes)
        if table.gid == 2142794645:
            raise SheetsError("저장 응답 누락")

    monkeypatch.setattr(MemoryTable, "write", lost_reply)
    result = await flow.run({**REQUEST, "source": "kakao", "kakao_version": "1"})
    assert result["status"] == "failed" and not member.ops
    assert cases["Y7"] == "회수불가-분실"
    assert result["receipts"]["as_update"]["status"] == "unknown"
    assert not result["receipts"]["as_update"]["verified"]
    assert all(result["receipts"][key]["verified"] for key in ("roster", "inventory"))
