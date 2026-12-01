"""Replacement permits a stale inventory name only with matching device identity."""

import pytest
import test_ax768_device_replacement as fixtures

from workflows.ax768 import collection_sheets as sheets
from workflows.ax768 import device_replacement as flow


@pytest.mark.asyncio
@pytest.mark.parametrize("region", ("울진", "영덕", "광명"))
@pytest.mark.parametrize("serial", (fixtures.OLD, "2208"))
@pytest.mark.parametrize("inventory_name", ("다른가입자", ""))
async def test_matching_sn_and_imei_allow_inventory_name_difference(
    monkeypatch, region, serial, inventory_name
):
    roster, inv, _, member, writes = fixtures.setup(monkeypatch, region)
    cfg = sheets.REGIONS[region]
    roster[f"{cfg.serial}{cfg.start}"] = serial
    inv["H2"] = inventory_name
    result = await flow.run(fixtures.INPUT)
    assert result["status"] == "completed", result
    assert all(r["verified"] for r in result["receipts"].values())
    assert inv["H2"] == "" and inv["H3"] == fixtures.NAME
    assert inv["E3"] == inv[cfg.holder + "2"] == "정춘삼"
    assert writes and member.ops == ["uninstall", "install", "notes"]


@pytest.mark.asyncio
@pytest.mark.parametrize("region", ("울진", "영덕", "광명"))
@pytest.mark.parametrize("imei", ("", "999999999999999"))
async def test_different_name_requires_matching_roster_imei(monkeypatch, region, imei):
    roster, inv, _, member, writes = fixtures.setup(monkeypatch, region)
    cfg = sheets.REGIONS[region]
    roster[f"{cfg.serial}{cfg.start}"] = fixtures.OLD
    roster[f"{cfg.imei}{cfg.start}"] = imei
    inv["H2"] = "다른가입자"
    result = await flow.run(fixtures.INPUT)
    assert result["status"] == "blocked"
    assert "기존 기기와 명부" in result["response"]
    assert writes == member.ops == []


@pytest.mark.asyncio
async def test_inventory_name_snapshot_is_still_rechecked(monkeypatch):
    _, inv, _, member, writes = fixtures.setup(monkeypatch, "광명")
    inv["H2"] = "다른가입자"
    original = flow.prepare_swap

    async def changed_name(*args):
        swap = await original(*args)
        inv["H2"] = "처리중변경"
        return swap

    monkeypatch.setattr(flow, "prepare_swap", changed_name)
    result = await flow.run(fixtures.INPUT)
    assert result["status"] == "blocked"
    assert "변경" in result["response"]
    assert writes == member.ops == []


@pytest.mark.asyncio
async def test_reported_kwon_taesoon_replacement_with_stale_inventory_name(monkeypatch):
    for key, value in {
        "NAME": "권태순",
        "ADDRESS": "영덕군 남정면 사암길 48-3",
        "OLD": "00102650",
        "NEW": "00100625",
        "OLD_IMEI": "868953073888001",
        "NEW_IMEI": "869016079727406",
    }.items():
        monkeypatch.setattr(fixtures, key, value)
    roster, inv, _, member, _ = fixtures.setup(monkeypatch, "영덕")
    roster["Y6"] = fixtures.OLD
    inv.update(H2="장순금", E2="박오수", I2="박영준", J2="아들", K2="010-0000-0002")
    roster.update(Q6="김정무", R6="010-0000-0001", S6="자녀")

    async def observe(imei):
        assert imei == fixtures.NEW_IMEI
        return {"signal_status": "confirmed", "signal_checks": 1}

    monkeypatch.setattr(flow, "observe_signal", observe)
    result = await flow.run(
        {
            "replacement_version": "1",
            "kakao_version": "1",
            "source": "kakao",
            "message": "기기교체/권태순/영덕군 남정면 사암길 48-3/00100625",
        }
    )
    assert result["status"] == "completed", result
    assert inv["H3"] == "권태순" and inv["E3"] == "박오수"
    assert (inv["I3"], inv["J3"], inv["K3"]) == ("김정무", "자녀", "010-0000-0001")
    assert member.member["devices"][0]["sn"] == "00100625"
