import re

import pytest
from test_ax768_device_collection import MemoryTable

from workflows.ax768 import collection_sheets as sheets
from workflows.ax768 import installation_confirmation as flow

NAME = "김하늘"
ADDRESS = "가상로8길 58"
MESSAGE = "설치확인/김하늘/가상로8길58"


def register(tables, region, name, address):
    cfg = sheets.REGIONS[region]
    tables[cfg.roster_gid].update({f"{cfg.name}8": name, f"{cfg.address}8": address})


@pytest.fixture
def tables(monkeypatch):
    tables = {cfg.roster_gid: dict(cfg.headers) for cfg in sheets.REGIONS.values()}

    def table_for(http, token, book, gid, start, layout):
        cfg = next(cfg for cfg in sheets.REGIONS.values() if cfg.book == book)
        assert gid == cfg.roster_gid

        class ReadOnlyRoster(MemoryTable):
            async def read(self, ranges, render="FORMATTED_VALUE"):
                assert all(
                    re.match(r"[A-Z]+", cell)[0] in {cfg.name, cfg.address}
                    for cell in ranges
                )
                return await super().read(ranges, render)

            async def write(self, before, changes):
                pytest.fail("Installation confirmation wrote to a roster")

        return ReadOnlyRoster(gid, start, layout, tables[gid], [])

    monkeypatch.setattr(sheets, "table_for", table_for)
    monkeypatch.setattr(
        flow, "auth_settings", lambda: (lambda _: None, "TEST_INSTALL_TOKEN")
    )
    monkeypatch.setenv("TEST_INSTALL_TOKEN", "fake")
    return tables


async def lookup(message=MESSAGE):
    return await flow.graph.ainvoke({"confirmation_version": "1", "message": message})


@pytest.mark.asyncio
@pytest.mark.parametrize("region", sheets.REGIONS)
async def test_unique_row_without_device_information(tables, region):
    register(tables, region, "넥스터_" + NAME, ADDRESS + " (가상아파트)")
    result = await lookup()
    cfg = sheets.REGIONS[region]
    assert result["status"] == "completed"
    assert result["roster"] == {
        "status": "found",
        "city": region,
        "spreadsheet_id": cfg.book,
        "sheet_id": cfg.roster_gid,
        "row": 8,
        "address": ADDRESS + " (가상아파트)",
        "name": "넥스터_" + NAME,
    }


@pytest.mark.asyncio
async def test_ambiguous_names_across_regions_need_clarification(tables):
    register(tables, "울진", NAME, ADDRESS)
    register(tables, "영덕", "넥스터_" + NAME, ADDRESS)
    result = await lookup()
    assert (result["status"], result["roster"]) == ("needs_confirmation", None)
    exact = await lookup(MESSAGE.replace(NAME, "넥스터_" + NAME))
    assert exact["roster"]["city"] == "영덕"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,address",
    [
        ("하늘", ADDRESS),
        (NAME, "가상로8길 580"),
        ("다른_" + NAME, ADDRESS),
    ],
)
async def test_missing_identity_returns_no_link(tables, name, address):
    register(tables, "광명", name, address)
    result = await lookup()
    assert (result["status"], result["roster"]) == ("not_found", None)


@pytest.mark.asyncio
async def test_schema_drift_in_last_roster_invalidates_earlier_match(tables):
    register(tables, "울진", NAME, ADDRESS)
    tables[sheets.REGIONS["광명"].roster_gid]["D3"] = "changed"
    result = await lookup()
    assert (result["status"], result["roster"]) == ("failed", None)


@pytest.mark.asyncio
async def test_row_changed_after_search(tables, monkeypatch):
    register(tables, "울진", NAME, ADDRESS)
    search = flow.find_roster_matches

    async def moving_row(*args, **kwargs):
        matches = await search(*args, **kwargs)
        register(tables, "울진", NAME, "가상로8길 59")
        return matches

    monkeypatch.setattr(flow, "find_roster_matches", moving_row)
    result = await lookup()
    assert (result["status"], result["roster"]) == ("failed", None)


@pytest.mark.parametrize(
    "message",
    [
        MESSAGE,
        "설치확인\n\n" + MESSAGE,
        "[삼] [오후 2:15] " + MESSAGE,
        "오전 11:30\n이름: 김하늘님\n도로명 주소: 가상로8길58",
        "요청: 설치 확인\n가입자명: 김하늘\n주소: 가상로8길58",
    ],
)
def test_text_and_reviewed_ocr(message):
    assert flow.parse_confirmation(message) == {"name": NAME, "address": "가상로8길58"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    [
        "설치확인/김하늘",
        "설치확인/김하늘/주소미상",
        "기기교체/김하늘/가상로8길58",
        MESSAGE + "\n설치확인/김바다/가상로8길59",
        "이름: 김하늘\n이름: 김바다\n주소: 가상로8길58",
    ],
)
async def test_invalid_or_conflicting_request_before_lookup(monkeypatch, message):
    monkeypatch.setattr(flow, "auth_settings", lambda: pytest.fail("Unexpected lookup"))
    result = await lookup(message)
    assert (result["status"], result["roster"]) == ("blocked", None)


@pytest.fixture
def kakao_tables(tables, monkeypatch):
    class ReadOnlyTable(MemoryTable):
        async def write(self, before, changes):
            pytest.fail("The Kakao confirmation wrote to a roster")

    monkeypatch.setattr(
        sheets,
        "table_for",
        lambda http, token, book, gid, start, layout: ReadOnlyTable(
            gid, start, layout, tables[gid], []
        ),
    )
    return tables


KAKAO = {
    "confirmation_version": "1",
    "source": "kakao",
    "kakao_version": "1",
    "message": MESSAGE,
}


@pytest.mark.asyncio
@pytest.mark.parametrize("region,day", [("울진", "AC"), ("영덕", "AB"), ("광명", "Y")])
async def test_kakao_confirmation_with_verified_metadata(kakao_tables, region, day):
    from datetime import date

    cfg = sheets.REGIONS[region]
    register(kakao_tables, region, NAME, ADDRESS)
    roster = kakao_tables[cfg.roster_gid]
    roster.update(
        {
            day + ("3" if region == "광명" else "4"): "설치일자",
            day + "8": (date(2026, 11, 25) - date(1899, 12, 30)).days,
            cfg.serial + "8": "00102030",
        }
    )
    if region == "울진":
        roster.update(
            AH4="기기분실상태",
            AJ4="교체기기 S/N",
            AK4="교체기기 IMEI",
            AH8="교체완료",
            AJ8="00201234",
            AK8="123456789012345",
        )
    result = await flow.graph.ainvoke(KAKAO)
    assert result["status"] == "completed", result["response"]
    assert (
        result["subscriber_name"] == NAME and result["installation_date"] == "26.11.25"
    )
    assert result["serial"] == ("00201234" if region == "울진" else "00102030")
    assert (
        result["roster"]["row"] == 8 and result["roster"]["sheet_id"] == cfg.roster_gid
    )
    roster.pop(day + "8")
    missing = await flow.graph.ainvoke(KAKAO)
    assert missing["status"] == "failed" and missing["roster"] is None


@pytest.mark.asyncio
async def test_kakao_confirmation_not_found_only_after_all_regions(kakao_tables):
    result = await flow.graph.ainvoke(KAKAO)
    assert result["status"] == "not_found" and result["roster"] is None
    assert set(result["checked_regions"]) == set(sheets.REGIONS)
    assert result["subscriber_name"] == NAME


@pytest.mark.asyncio
async def test_short_roster_serial_requires_inventory_imei_match(
    kakao_tables, monkeypatch
):
    cfg = sheets.REGIONS["광명"]
    register(kakao_tables, "광명", NAME, ADDRESS)
    roster = kakao_tables[cfg.roster_gid]
    roster.update(Y3="설치일자", Y8="2026-11-25", V8="2030", W8="123456789012345")

    inventory = MemoryTable(
        cfg.inventory_gid,
        2,
        sheets.Headers({}),
        {"C2": "00102030", "D2": "123456789012345", "H2": NAME},
        [],
    )
    inventory.end = 10

    async def get_inventory(http, token, region):
        assert region == "광명"
        return inventory

    monkeypatch.setattr(flow, "inventory_table", get_inventory)
    assert (await flow.graph.ainvoke(KAKAO))["serial"] == "00102030"
    inventory.values["D2"] = "223456789012345"
    result = await flow.graph.ainvoke(KAKAO)
    assert result["status"] == "failed" and "serial" not in result


@pytest.mark.asyncio
async def test_short_address_uses_model_and_holds_competing_apartments(
    tables, monkeypatch
):
    query = "경기 광명시 예시로 238"
    first = query + ", 101동 301호 (가상아파트)"
    second = query + ", 101동 302호 (가상아파트)"
    reviewed = []

    async def judge(reference, candidates, region):
        assert reference == query and region == "광명"
        reviewed.extend(candidates)
        return ["match"] * len(candidates)

    monkeypatch.setattr("ax_integrations.address_review.classify_addresses", judge)
    register(tables, "광명", NAME, first)
    message = f"설치확인/{NAME}/{query}"
    assert (await lookup(message))["roster"]["address"] == first
    cfg = sheets.REGIONS["광명"]
    tables[cfg.roster_gid].update({f"{cfg.name}9": NAME, f"{cfg.address}9": second})
    ambiguous = await lookup(message)
    assert ambiguous["status"] == "needs_confirmation" and ambiguous["roster"] is None
    assert set(reviewed) == {first, second}
