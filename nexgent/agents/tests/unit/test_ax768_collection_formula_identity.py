"""Collection readback with formula recalculation, without live business writes."""

import pytest
from test_ax768_device_collection import INPUT, SERIAL, MemoryTable, setup

from workflows.ax768 import collection_sheets as sheets
from workflows.ax768 import device_collection as flow


def formula_sheet(monkeypatch, region="울진"):
    roster, inventory, cases, member, writes = setup(monkeypatch, region)
    cfg = sheets.REGIONS[region]
    row = cfg.start
    serial, imei = f"{cfg.serial}{row}", f"{cfg.imei}{row}"
    roster[imei] = inventory["D2"] = "869016079596066"
    formulas = {serial: '=IF(A1="", "", B1)', imei: '=IF(A1="", "", C1)'}
    state = {"saved": False, "reads": 0, "on_read": lambda: None}
    original_cells, original_write = MemoryTable.cells, MemoryTable.write

    async def cells(self, addresses, render="FORMATTED_VALUE"):
        if self.values is roster:
            if (
                render == "FORMATTED_VALUE"
                and state["saved"]
                and f"{cfg.name}{row}" in addresses
                and serial in addresses
            ):
                state["reads"] += 1
                state["on_read"]()
            result = await original_cells(self, addresses, render)
            if render == "FORMULA":
                result.update(
                    {key: formulas[key] for key in addresses if key in formulas}
                )
            return result
        return await original_cells(self, addresses, render)

    async def write(self, before, changes):
        await original_write(self, before, changes)
        if self.values is roster:
            state["saved"] = True

    monkeypatch.setattr(MemoryTable, "cells", cells)
    monkeypatch.setattr(MemoryTable, "write", write)
    monkeypatch.setattr(sheets, "FORMULA_RECHECK_DELAYS", (0, 0, 0))
    return roster, inventory, cases, member, writes, formulas, state, serial, imei


@pytest.mark.asyncio
@pytest.mark.parametrize("region", ["울진", "영덕", "광명"])
@pytest.mark.parametrize("transient", [False, True])
async def test_formula_values_settle_without_repeating_writes(
    monkeypatch, region, transient
):
    roster, _, _, member, writes, _, state, serial, imei = formula_sheet(
        monkeypatch, region
    )

    def recalculate():
        if transient and state["reads"] < 3:
            roster.update({serial: "", imei: "#N/A"})
        else:
            roster.update({serial: SERIAL.lstrip("0"), imei: "869016079596066"})

    state["on_read"] = recalculate
    result = await flow.run(INPUT)
    assert result["status"] == "completed", result
    assert state["reads"] == (3 if transient else 1)
    assert writes.count(sheets.REGIONS[region].roster_gid) == 1
    assert len(writes) == 3
    assert member.ops == ["uninstall", "unlink", "delete", "close"]


@pytest.mark.asyncio
@pytest.mark.parametrize("populates", [False, True])
async def test_reported_command_with_blank_formula_resolved_from_master(
    monkeypatch, populates
):
    roster, inv, cases, member, writes, _, state, serial, imei = formula_sheet(
        monkeypatch
    )
    name, address = "남금자", "울진군 북면 고목1길 163-33"
    roster.update(C6=name, H6=address, Z6="", AA6="")
    inv.update(C2="00002180", H2=name)
    member.member.update(full_name=name, address=address)
    member.member["devices"][0].update(sn="2180", imei=inv["D2"])
    for row in (7, 8):
        cases.update({f"I{row}": name, f"H{row}": address})
    if populates:
        state["on_read"] = lambda: roster.update({serial: "2180", imei: inv["D2"]})
    result = await flow.run(
        {
            **INPUT,
            "source": "kakao",
            "kakao_version": "1",
            "message": f"기기회수/철회요청/{name}/{address}",
        }
    )
    assert result["status"] == "completed", result
    assert len(writes) == 3
    assert member.member["full_name"] == name + "_회수완료"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "cell,value", [("Z6", "99999999"), ("AA6", "999999999999999"), ("Z6", "")]
)
async def test_unresolved_or_conflicting_device_stops_after_bounded_reads(
    monkeypatch, cell, value
):
    roster, _, _, member, writes, _, state, _, _ = formula_sheet(monkeypatch)
    state["on_read"] = lambda: roster.update({cell: value})
    result = await flow.run(INPUT)
    assert result["status"] == "failed"
    assert result["receipts"]["roster"]["status"] == "unknown"
    assert cell in result["receipts"]["roster"]["reason"]
    assert "기기 수식 결과" in result["receipts"]["roster"]["reason"]
    assert state["reads"] == 4
    assert len(writes) == 1 and not member.ops


@pytest.mark.asyncio
@pytest.mark.parametrize("cell", ["C6", "H6", "AD6", "AH6"])
async def test_non_device_identity_changes_stop_immediately(monkeypatch, cell):
    roster, _, _, member, writes, _, state, _, _ = formula_sheet(monkeypatch)
    state["on_read"] = lambda: roster.update({cell: "changed", "Z6": ""})
    result = await flow.run(INPUT)
    assert result["status"] == "failed"
    assert cell in result["receipts"]["roster"]["reason"]
    assert state["reads"] == 1
    assert len(writes) == 1 and not member.ops


@pytest.mark.asyncio
@pytest.mark.parametrize("when", ["before_write", "after_write"])
async def test_formula_edits_stop_even_when_displayed_value_is_unchanged(
    monkeypatch, when
):
    _, _, _, member, writes, formulas, _, serial, _ = formula_sheet(monkeypatch)
    original = (
        sheets.CollectionRosterPlan.recheck
        if when == "before_write"
        else MemoryTable.write
    )

    async def recheck(self):
        formulas[serial] = '=IF(A2="", "", B2)'
        await original(self)

    async def write(self, before, changes):
        await original(self, before, changes)
        formulas[serial] = '=IF(A2="", "", B2)'

    if when == "before_write":
        monkeypatch.setattr(sheets.CollectionRosterPlan, "recheck", recheck)
    else:
        monkeypatch.setattr(MemoryTable, "write", write)
    result = await flow.run(INPUT)
    assert result["status"] == ("blocked" if when == "before_write" else "failed")
    assert "기기 수식이 변경" in result["receipts"]["roster"]["reason"]
    assert serial in result["receipts"]["roster"]["reason"]
    assert len(writes) == (0 if when == "before_write" else 1)
    assert not member.ops


@pytest.mark.asyncio
async def test_static_serial_changes_remain_strict(monkeypatch):
    roster, _, _, member, writes, formulas, state, serial, _ = formula_sheet(
        monkeypatch
    )
    formulas.pop(serial)
    state["on_read"] = lambda: roster.update({serial: SERIAL.lstrip("0")})
    result = await flow.run(INPUT)
    assert result["status"] == "failed"
    assert serial in result["receipts"]["roster"]["reason"]
    assert state["reads"] == 1
    assert len(writes) == 1 and not member.ops


@pytest.mark.asyncio
async def test_formula_conflict_on_last_read_is_not_accepted(monkeypatch):
    roster, _, _, member, writes, _, state, serial, _ = formula_sheet(monkeypatch)

    def recalculate():
        roster[serial] = "" if state["reads"] < 4 else "99999999"

    state["on_read"] = recalculate
    result = await flow.run(INPUT)
    assert result["status"] == "failed"
    assert state["reads"] == 4
    assert len(writes) == 1 and not member.ops


@pytest.mark.asyncio
@pytest.mark.parametrize("displayed", ["0116", "116", SERIAL])
async def test_verified_abbreviated_serial_can_recalculate_to_full_serial(
    monkeypatch, displayed
):
    roster, _, _, _, _, _, state, serial, _ = formula_sheet(monkeypatch)
    roster[serial] = "0116"
    state["on_read"] = lambda: roster.update({serial: displayed})
    result = await flow.run(INPUT)
    assert result["status"] == "completed", result


@pytest.mark.asyncio
async def test_blank_imei_can_populate_from_verified_inventory(monkeypatch):
    roster, inv, _, _, _, _, state, _, imei = formula_sheet(monkeypatch)
    roster[imei] = ""
    state["on_read"] = lambda: roster.update({imei: inv["D2"]})
    result = await flow.run(INPUT)
    assert result["status"] == "completed", result


@pytest.mark.asyncio
@pytest.mark.parametrize("changed_cell", [None, "Z6", "AJ6"])
async def test_active_replacement_formulas_do_not_reassign_old_device(
    monkeypatch, changed_cell
):
    roster, _, _, member, writes, formulas, state, _, _ = formula_sheet(monkeypatch)
    roster.update(AH4="기기분실상태", AJ4="교체기기 S/N", AK4="교체기기 IMEI")
    roster.update(AH6="교체완료", AJ6=SERIAL, AK6=roster["AA6"], Z6="99999999")
    formulas.update(AJ6="=B2", AK6="=C2")

    def recalculate():
        roster["AJ6"] = SERIAL.lstrip("0")
        if changed_cell:
            roster[changed_cell] = "12345678"

    state["on_read"] = recalculate
    result = await flow.run(INPUT)
    assert result["status"] == ("failed" if changed_cell else "completed"), result
    if changed_cell:
        assert changed_cell in result["receipts"]["roster"]["reason"]
        assert len(writes) == 1 and not member.ops
