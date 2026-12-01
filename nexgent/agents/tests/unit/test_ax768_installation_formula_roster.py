"""Formula-backed roster devices follow inventory writes, without live mutations."""

# ruff: noqa: F811 -- pytest injects the imported fixtures.
from dataclasses import replace

import pytest
from test_ax768_new_installation import (  # noqa: F401
    BODY,
    TEXT,
    TODAY,
    Book,
    parcel_rows,
    scenario,
)

from workflows.ax768 import collection_sheets as shared
from workflows.ax768 import new_installation as flow
from workflows.ax768 import new_installation_sheets as sheets
from workflows.ax768.installation_consent import parse_consent


async def formula_roster(monkeypatch, scenario, region="울진", row=None, message=None):
    _, books, _ = scenario
    message = message or TEXT.replace(
        "광명시", region + ("시" if region == "광명" else "군")
    )
    form = parse_consent(message, BODY["manager"], BODY["received_date"], TODAY)
    cfg = shared.REGIONS[region]
    row = row or cfg.start
    await shared.inventory_table(None, None, region)
    await sheets.plan_roster(
        None, None, form, "123456789012345", inventory_assigned=False
    )
    roster, inv = books[cfg.roster_gid], books[cfg.inventory_gid]
    if row != cfg.start:
        roster[f"{cfg.name}{row - 1}"] = "기존가입자"
        original_table = sheets.table_for

        def table(*args):
            result = original_table(*args)
            if result.gid == cfg.roster_gid:
                result.end = row
            return result

        monkeypatch.setattr(sheets, "table_for", table)
    serial_cell, imei_cell = f"{cfg.serial}{row}", f"{cfg.imei}{row}"
    formulas = {
        serial_cell: f'=IF(C{row}="","",XLOOKUP(C{row},names,serials,""))',
        imei_cell: f'=IF(C{row}="","",XLOOKUP(C{row},names,imeis,""))',
    }
    roster.update(formulas)
    state = {"mode": "match", "reads": 0, "written_cells": [], "initial": ""}
    original_read, original_write = Book.read, Book.write

    async def read(self, ranges, render="FORMATTED_VALUE"):
        values = await original_read(self, ranges, render)
        if self.values is not roster or render == "FORMULA":
            return values
        installed = inv.get("H6") == form.name
        if installed and render == "UNFORMATTED_VALUE":
            state["reads"] += 1
        computed = {serial_cell: int(inv["C6"]), imei_cell: inv["D6"]}
        if not installed:
            computed = dict.fromkeys(formulas, state["initial"])
        elif (
            state["mode"] == "blank" or state["mode"] == "delay" and state["reads"] < 3
        ):
            computed = dict.fromkeys(formulas, "")
        elif state["mode"] == "wrong_serial":
            computed[serial_cell] = "99999999"
        elif state["mode"] == "wrong_imei":
            computed[imei_cell] = "999999999999999"
        return [
            [
                [
                    next(
                        (
                            computed[key]
                            for key, formula in formulas.items()
                            if value == formula
                        ),
                        value,
                    )
                    for value in cells
                ]
                for cells in area
            ]
            for area in values
        ]

    async def write(self, before, changes):
        if self.values is roster:
            state["written_cells"].extend(f"{col}{row}" for row, col, _, _ in changes)
        await original_write(self, before, changes)

    monkeypatch.setattr(Book, "read", read)
    monkeypatch.setattr(Book, "write", write)
    monkeypatch.setattr(sheets, "FORMULA_SETTLE_DELAYS", (0, 0, 0, 0, 0))
    return form, roster, inv, formulas, state


@pytest.mark.asyncio
@pytest.mark.parametrize("region", ["울진", "영덕", "광명"])
@pytest.mark.parametrize("mode", ["match", "delay"])
async def test_formulas_preserved_and_verified_after_inventory(
    scenario, monkeypatch, region, mode
):
    master, _, writes = scenario
    _, roster, _, formulas, state = await formula_roster(monkeypatch, scenario, region)
    state["mode"] = mode
    message = TEXT.replace("광명시", region + ("시" if region == "광명" else "군"))
    result = await flow.run({**BODY, "message": message})
    assert result["status"] == "completed", result
    assert all(roster[key] == value for key, value in formulas.items())
    assert not set(formulas) & set(state["written_cells"])
    assert state["reads"] == (3 if mode == "delay" else 1)
    assert all(r["verified"] for r in result["receipts"].values())
    assert writes == [
        shared.REGIONS[region].roster_gid,
        shared.REGIONS[region].inventory_gid,
    ]
    assert master.installs and result["sms"]["should_send"]
    # A retry accepts numeric formula results and does not duplicate writes/records.
    state["mode"] = "match"
    repeated = await flow.run({**BODY, "message": message})
    assert repeated["status"] == "completed", repeated
    assert len(writes) == 2 and master.creates == ["member", "guardian"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode,cell", [("blank", "Z6"), ("wrong_serial", "Z6"), ("wrong_imei", "AA6")]
)
async def test_unverified_formula_results_hold_master_and_sms(
    scenario, monkeypatch, mode, cell
):
    master, _, writes = scenario
    _, _, _, _, state = await formula_roster(monkeypatch, scenario)
    state["mode"] = mode
    result = await flow.run({**BODY, "message": TEXT.replace("광명시", "울진군")})
    assert result["status"] == "failed"
    assert result["receipts"]["inventory"]["status"] == "unknown"
    assert not result["receipts"]["inventory"]["verified"]
    assert cell in result["receipts"]["inventory"]["reason"]
    assert result["receipts"]["roster"]["verified"]
    assert "수식 보존 확인" in result["receipts"]["roster"]["reason"]
    assert state["reads"] == 6 and len(writes) == 2
    assert (
        not master.creates and not master.installs and not result["sms"]["should_send"]
    )


@pytest.mark.asyncio
async def test_conflicting_formula_value_blocks_before_writes(scenario, monkeypatch):
    master, _, writes = scenario
    _, _, _, _, state = await formula_roster(monkeypatch, scenario)
    state["initial"] = "99999999"
    result = await flow.run({**BODY, "message": TEXT.replace("광명시", "울진군")})
    assert result["status"] == "blocked"
    assert "Z6" in result["receipts"]["roster"]["reason"]
    assert not writes and not master.creates and not result["sms"]["should_send"]


@pytest.mark.asyncio
@pytest.mark.parametrize("cell", ["Z6", "C6", "R6"])
async def test_formula_or_dependency_edits_after_inventory_are_rejected(
    scenario, monkeypatch, cell
):
    master, _, writes = scenario
    _, roster, inv, _, _ = await formula_roster(monkeypatch, scenario)
    original = Book.write

    async def write(self, before, changes):
        await original(self, before, changes)
        if self.values is inv:
            roster[cell] = "=changed()" if cell == "Z6" else "다른사람"

    monkeypatch.setattr(Book, "write", write)
    result = await flow.run({**BODY, "message": TEXT.replace("광명시", "울진군")})
    assert result["status"] == "failed"
    assert cell in result["receipts"]["inventory"]["reason"]
    assert len(writes) == 2 and not master.creates and not result["sms"]["should_send"]


@pytest.mark.asyncio
async def test_inventory_failure_preserves_ordered_partial_receipts(
    scenario, monkeypatch
):
    master, _, writes = scenario
    _, _, inv, _, _ = await formula_roster(monkeypatch, scenario)
    original = Book.write

    async def write(self, before, changes):
        if self.values is inv:
            raise TimeoutError()
        await original(self, before, changes)

    monkeypatch.setattr(Book, "write", write)
    result = await flow.run({**BODY, "message": TEXT.replace("광명시", "울진군")})
    assert result["receipts"]["roster"]["status"] == "updated"
    assert result["receipts"]["roster"]["verified"]
    assert "수식 보존 확인" in result["receipts"]["roster"]["reason"]
    assert result["receipts"]["inventory"]["status"] == "unknown"
    assert len(writes) == 1 and not master.creates and not result["sms"]["should_send"]


@pytest.mark.asyncio
async def test_reported_empty_template_row_4015(scenario, monkeypatch):
    master, _, writes = scenario
    message = """신규설치
SN: 2208
가입자: 이은경
성별: 여
생년월일:950626
가입자 번호: 01048006260
주소: 울진군 기양영양길 29
보호자 성명: 이은경
보호자 번호: 01048006260
대상자와의 관계: 딸"""
    _, roster, inv, formulas, state = await formula_roster(
        monkeypatch, scenario, row=4015, message=message
    )
    inv.update(C6="00002208", D6="869016079694846")
    master.devices[0].update(sn="00002208", imei=inv["D6"])

    async def map_result(form):
        return replace(
            form,
            region="울진",
            road="경북 울진군 매화면 기양영양길 29",
            verified_address=True,
        )

    monkeypatch.setattr(flow, "resolve_installation_address", map_result)
    result = await flow.run(
        {**BODY, "manager": "박오수", "message": message.replace("울진군 ", "")}
    )
    assert result["status"] == "completed", result
    assert result["receipts"]["roster"]["rows"] == [4015]
    assert roster["C4015"] == "이은경"
    assert all(roster[key] == formula for key, formula in formulas.items())
    assert not set(formulas) & set(state["written_cells"])
    assert len(writes) == 2 and master.installs


@pytest.mark.asyncio
async def test_formula_edit_before_write_blocks_without_mutations(
    scenario, monkeypatch
):
    master, _, writes = scenario
    _, roster, _, _, _ = await formula_roster(monkeypatch, scenario)

    async def signal(*args):
        roster["Z6"] = "=changed()"
        return "confirmed"

    monkeypatch.setattr(flow, "installation_signal", signal)
    result = await flow.run({**BODY, "message": TEXT.replace("광명시", "울진군")})
    assert result["status"] == "blocked"
    assert not writes and not master.creates and not result["sms"]["should_send"]


@pytest.mark.asyncio
async def test_new_formula_conflict_before_write_blocks_without_mutations(
    scenario, monkeypatch
):
    master, _, writes = scenario
    _, _, _, _, state = await formula_roster(monkeypatch, scenario)

    async def signal(*args):
        state["initial"] = "99999999"
        return "confirmed"

    monkeypatch.setattr(flow, "installation_signal", signal)
    result = await flow.run({**BODY, "message": TEXT.replace("광명시", "울진군")})
    assert result["status"] == "blocked"
    assert "Z6" in result["response"] and "저장 직전" in result["response"]
    assert not writes and not master.creates


@pytest.mark.asyncio
async def test_non_device_formula_is_not_overwritten(scenario, monkeypatch):
    master, _, writes = scenario
    _, roster, _, _, _ = await formula_roster(monkeypatch, scenario)
    roster["E6"] = "=TODAY()"
    result = await flow.run({**BODY, "message": TEXT.replace("광명시", "울진군")})
    assert result["status"] == "blocked"
    assert "E6" in result["response"]
    assert roster["E6"] == "=TODAY()"
    assert not writes and not master.creates


@pytest.mark.asyncio
@pytest.mark.parametrize("literal", ["Z6", "AA6"])
async def test_mixed_literal_and_formula_devices(scenario, monkeypatch, literal):
    _, roster, _, _, state = await formula_roster(monkeypatch, scenario)
    roster[literal] = ""
    result = await flow.run({**BODY, "message": TEXT.replace("광명시", "울진군")})
    assert result["status"] == "completed", result
    assert literal in state["written_cells"]
    assert not str(roster[literal]).startswith("=")


@pytest.mark.asyncio
async def test_resume_after_formula_settles_does_not_repeat_sheet_writes(
    scenario, monkeypatch
):
    master, _, writes = scenario
    _, _, _, _, state = await formula_roster(monkeypatch, scenario)
    state["mode"] = "blank"
    message = TEXT.replace("광명시", "울진군")
    assert (await flow.run({**BODY, "message": message}))["status"] == "failed"
    assert len(writes) == 2 and not master.creates
    state["mode"] = "match"
    result = await flow.run({**BODY, "message": message})
    assert result["status"] == "completed", result
    assert len(writes) == 2 and master.creates == ["member", "guardian"]
