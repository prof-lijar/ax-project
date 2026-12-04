"""Resolve a missing collection roster serial from the matched master member."""

from copy import deepcopy

import pytest
from test_ax768_collection_guardians import multiple_guardians
from test_ax768_device_collection import ADDRESS, INPUT, SERIAL, setup

from workflows.ax768 import collection_sheets as sheets
from workflows.ax768 import device_collection as flow


@pytest.mark.asyncio
@pytest.mark.parametrize("region", ("울진", "영덕", "광명"))
@pytest.mark.parametrize("missing", ("", " "))
async def test_missing_roster_serial_uses_master_without_filling_roster(
    monkeypatch, region, missing
):
    roster, inv, _, member, writes = setup(monkeypatch, region)
    cfg = sheets.REGIONS[region]
    serial_cell, imei_cell = f"{cfg.serial}{cfg.start}", f"{cfg.imei}{cfg.start}"
    roster[serial_cell] = missing
    roster[imei_cell] = ""
    member.member["devices"][0]["sn"] = SERIAL.lstrip("0")
    member.member["devices"][0]["imei"] = inv["D2"] = "123456789012345"
    result = await flow.run(INPUT)
    assert result["status"] == "completed", result
    assert all(r["verified"] for r in result["receipts"].values())
    assert writes and member.ops == ["uninstall", "unlink", "delete", "close"]
    assert roster[serial_cell] == missing and roster[imei_cell] == ""
    assert SERIAL in member.member["general_notes"]


@pytest.mark.asyncio
async def test_reported_nam_youngsoon_with_blank_roster_and_two_guardians(monkeypatch):
    roster, inv, _, member, _, _ = multiple_guardians(monkeypatch)
    name, address = "남영순", "울진군 평해읍 월송3길 36-77"
    roster.update(C6=name, H6=address, Z6="", AA6="", AP6="대시보드 삭제필요")
    inv.update(C2="00001526", D2="869016079609745", H2=name)
    member.member.update(full_name=name, address=address)
    member.member["devices"][0].update(sn="1526", imei=inv["D2"])
    result = await flow.run(
        {
            "collection_version": "1",
            "kakao_version": "1",
            "source": "kakao",
            "message": f"기기회수/철회요청/{name}/{address}",
        }
    )
    assert result["status"] == "completed", result
    assert roster["Z6"] == roster["AA6"] == ""
    assert member.member["full_name"] == name + "_회수완료"
    assert "기기회수/철회 요청/00001526" in member.member["general_notes"]
    assert member.member["devices"] == member.member["guardians"] == []


@pytest.mark.asyncio
async def test_blank_active_replacement_serial_uses_master(monkeypatch):
    roster, inv, _, member, _ = setup(monkeypatch, "울진")
    roster.update(AH4="기기분실상태", AJ4="교체기기 S/N", AK4="교체기기 IMEI")
    roster.update(AH6="교체완료", AJ6="", AK6="", Z6="99999999", AA6="999999999999999")
    member.member["devices"][0]["imei"] = inv["D2"] = "123456789012345"
    result = await flow.run(INPUT)
    assert result["status"] == "completed", result
    assert roster["Z6"] == "99999999" and roster["AJ6"] == ""


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "problem",
    [
        "no_member",
        "two_members",
        "wrong_address",
        "no_device",
        "two_devices",
        "bad_sn",
        "bad_imei",
        "roster_imei",
        "inventory_imei",
        "inventory_owner",
    ],
)
async def test_fallback_conflicts_stop_before_all_writes(monkeypatch, problem):
    roster, inv, _, member, writes = setup(monkeypatch, "울진")
    roster.update(Z6="", AA6="")
    member.member["devices"][0]["imei"] = inv["D2"] = "123456789012345"
    if problem in {"no_member", "two_members"}:

        async def search(name):
            return (
                []
                if problem == "no_member"
                else [deepcopy(member.member), {**deepcopy(member.member), "id": 99}]
            )

        monkeypatch.setattr(member, "search", search)
    elif problem == "wrong_address":
        member.member["address"] = ADDRESS.replace("10", "99")
    elif problem == "no_device":
        member.member["devices"] = []
    elif problem == "two_devices":
        member.member["devices"].append({"id": 99, "sn": "00009999"})
    elif problem == "bad_sn":
        member.member["devices"][0]["sn"] = ""
    elif problem == "bad_imei":
        member.member["devices"][0]["imei"] = "bad"
    elif problem == "roster_imei":
        roster["AA6"] = "223456789012345"
    elif problem == "inventory_imei":
        inv["D2"] = "223456789012345"
    else:
        inv["H2"] = "다른가입자"
    result = await flow.run(INPUT)
    assert result["status"] == "blocked", result
    assert writes == member.ops == []


@pytest.mark.asyncio
@pytest.mark.parametrize("serial", ["없음", "0010 0116", "99999999"])
async def test_nonblank_roster_serial_is_not_overridden(monkeypatch, serial):
    roster, _, _, member, writes = setup(monkeypatch, "울진")
    roster["Z6"] = serial

    async def unexpected():
        pytest.fail("A nonblank roster serial must not trigger master fallback")

    monkeypatch.setattr(member, "login", unexpected)
    assert (await flow.run(INPUT))["status"] == "blocked"
    assert writes == member.ops == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change", ["device_id", "serial", "imei", "name", "roster_serial"]
)
async def test_fallback_snapshot_is_rechecked_before_sheet_writes(monkeypatch, change):
    roster, inv, _, member, writes = setup(monkeypatch, "울진")
    roster.update(Z6="", AA6="")
    member.member["devices"][0]["imei"] = inv["D2"] = "123456789012345"
    original = flow.inventory_plan

    async def mutate(*args):
        result = await original(*args)
        if change == "device_id":
            member.member["devices"][0]["id"] = 99
        elif change == "serial":
            member.member["devices"][0]["sn"] = "00009999"
        elif change == "imei":
            member.member["devices"][0]["imei"] = "223456789012345"
        elif change == "name":
            member.member["full_name"] = "다른가입자"
        else:
            roster["Z6"] = "00009999"
        return result

    monkeypatch.setattr(flow, "inventory_plan", mutate)
    assert (await flow.run(INPUT))["status"] == "blocked"
    assert writes == member.ops == []
