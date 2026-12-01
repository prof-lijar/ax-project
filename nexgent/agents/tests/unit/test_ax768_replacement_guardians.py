"""Replacement takes guardian details from the roster, including stale inventory."""

import pytest
import test_ax768_device_replacement as fixtures

from workflows.ax768 import collection_sheets as sheets
from workflows.ax768 import device_replacement as flow
from workflows.ax768.information_sheets import LAYOUTS


@pytest.mark.asyncio
@pytest.mark.parametrize("region", ("울진", "영덕", "광명"))
@pytest.mark.parametrize(
    "case", ("different", "second_match", "duplicate_phone", "empty")
)
async def test_roster_guardian_is_written_to_new_device(monkeypatch, region, case):
    roster, inv, _, member, writes = fixtures.setup(monkeypatch, region)
    cfg = sheets.REGIONS[region]
    first = ("명부보호자1", "010-0000-0001", "딸")
    second = ("명부보호자2", "010-0000-0002", "아들")
    inv.update(I2="오래된보호자", J2="기타", K2="010-0000-0099")
    expected = first
    if case == "second_match":
        inv["K2"] = "01000000002"
        expected = second
    elif case == "duplicate_phone":
        second = (second[0], first[1], second[2])
        inv["K2"] = "01000000001"
    elif case == "empty":
        first = second = expected = ("", "", "")
    for columns, values in zip(LAYOUTS[region].guardians, (first, second)):
        roster.update(
            {f"{col}{cfg.start}": value for col, value in zip(columns, values)}
        )
    before = dict(roster)
    result = await flow.run(fixtures.INPUT)
    assert result["status"] == "completed", result
    name, mobile, relation = expected
    assert tuple(inv.get(f"{col}3", "") for col in "IJK") == (name, relation, mobile)
    assert all(not inv.get(f"{col}2") for col in "EFGHIJK")
    for columns in LAYOUTS[region].guardians:
        for col in columns:
            cell = f"{col}{cfg.start}"
            assert roster.get(cell) == before.get(cell)
    assert writes and member.ops == ["uninstall", "install", "notes"]
    assert member.member["guardians"] == [{"id": 7}, {"id": 8}]


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ("roster", "inventory"))
async def test_guardian_snapshot_change_still_stops_transfer(monkeypatch, target):
    # 광명 skips roster writes, so either conflict must stop before any write.
    roster, inv, _, member, writes = fixtures.setup(monkeypatch, "광명")
    inv["K2"] = "010-0000-0099"
    original = flow.prepare_swap

    async def changed(*args):
        swap = await original(*args)
        if target == "roster":
            roster["K4"] = "010-0000-0003"
        else:
            inv["K2"] = "010-0000-0003"
        return swap

    monkeypatch.setattr(flow, "prepare_swap", changed)
    result = await flow.run(fixtures.INPUT)
    assert result["status"] == "blocked", result
    assert not writes and not member.ops
