"""Service-continuing device swaps tested with synthetic regional records."""

from copy import deepcopy
from datetime import date
from itertools import permutations

import pytest
from test_ax768_device_collection import MemoryTable

from workflows.ax768 import collection_sheets as sheets
from workflows.ax768 import device_replacement as flow
from workflows.ax768.information_sheets import AS_LAYOUT, LAYOUTS
from workflows.ax768.replacement_sheets import guardian_headers, replacement_address

NAME = "테스트_김하늘"
ADDRESS = "서울 서초구 가상로8길 58 (아파트)"
OLD = "00302208"
NEW = "00302197"
OLD_IMEI = "123456789012345"
NEW_IMEI = "223456789012345"
INPUT = {
    "replacement_version": "1",
    "manager": "삼",
    "message": f"기기교체/가상로 8길 58/{NAME}/ {NEW}",
}
TODAY = date(2026, 11, 23)
DAY = (TODAY - date(1899, 12, 30)).days


class Members:
    def __init__(self):
        self.old = {"id": 4, "sn": OLD, "imei": OLD_IMEI, "place": "거실"}
        self.new = {"id": 5, "sn": NEW, "imei": NEW_IMEI, "ward": None}
        self.member = {
            "id": 6,
            "full_name": NAME,
            "address": ADDRESS,
            "general_notes": "이전 기록",
            "guardians": [{"id": 7}, {"id": 8}],
            "devices": [self.old],
        }
        self.ops = []
        self.fail = False

    async def login(self):
        pass

    async def search(self, name):
        return [deepcopy(self.member)]

    async def detail(self, member_id):
        assert member_id == 6
        return deepcopy(self.member)

    async def search_devices(self, sn):
        assert sn == NEW
        return [deepcopy(self.new)]

    async def uninstall(self, id_):
        assert id_ == 4
        self.ops.append("uninstall")
        self.member["devices"] = []

    async def install(self, id_, member_id, place):
        assert (id_, member_id, place) == (5, 6, "거실")
        self.ops.append("install")
        if self.fail:
            raise TimeoutError()
        self.member["devices"] = [{**self.new, "place": place}]
        self.new["ward"] = {"id": member_id}

    async def write_notes(self, member_id, notes):
        assert member_id == 6
        self.ops.append("notes")
        self.member["general_notes"] = notes


def setup(monkeypatch, region):
    tables = {cfg.roster_gid: dict(cfg.headers) for cfg in sheets.REGIONS.values()}
    cfg = sheets.REGIONS[region]
    roster = tables[cfg.roster_gid]
    roster.update(guardian_headers(region))
    if region == "울진":
        roster.update(
            AH4="기기분실상태",
            AJ4="교체기기 S/N",
            AK4="교체기기 IMEI",
            AS6="기존 명부 메모",
        )
    elif region == "광명":
        roster.update(AJ3="교체 상태", AK3="교체일")
    row = cfg.start
    cols = [cfg.name, cfg.address, cfg.serial, cfg.imei, *LAYOUTS[region].guardians[0]]
    roster.update(
        {
            f"{col}{row}": v
            for col, v in zip(
                cols, (NAME, ADDRESS, "2208", OLD_IMEI, "보호자", "010-0000-0001", "딸")
            )
        }
    )
    inventory = tables[cfg.inventory_gid] = dict(
        zip(
            [c + "1" for c in "CDEFGHIJKL"],
            (
                "단말정보 (시리얼 넘버)",
                "단말 IMEI값(실데이타)",
                "설치자",
                "설치날짜",
                "설치확인",
                "가입자",
                "보호자",
                "관계",
                "보호자 연락처",
                "비고",
            ),
        )
    )
    inventory.update(
        {
            f"{cfg.holder}1": "보유자",
            f"{cfg.checked}1": "확인일" if region == "울진" else "확인일자",
            "C2": OLD,
            "D2": OLD_IMEI,
            "E2": "정춘삼",
            "H2": NAME,
            "K2": "01000000001",
            "L2": "인수",
            "C3": NEW,
            "D3": NEW_IMEI,
            "L3": "입고",
        }
    )
    cases = tables[2142794645] = {
        **AS_LAYOUT.headers,
        "I7": NAME,
        "E7": region,
        "H7": ADDRESS,
        "C7": "기기교체",
        "I8": NAME,
        "C8": "기기회수",
    }
    writes = []
    monkeypatch.setattr(
        sheets,
        "table_for",
        lambda http, token, book, gid, start, layout: MemoryTable(
            gid, start, layout, tables[gid], writes
        ),
    )
    monkeypatch.setattr(flow, "korea_today", lambda: TODAY)
    monkeypatch.setattr(
        flow, "auth_settings", lambda: (lambda _: None, "REPLACEMENT_TEST")
    )
    monkeypatch.setenv("REPLACEMENT_TEST", "test")
    members = Members()
    monkeypatch.setattr(flow.AnsimkMembersClient, "from_env", lambda _: members)
    return roster, inventory, cases, members, writes


@pytest.mark.asyncio
@pytest.mark.parametrize("region", ("울진", "광명", "영덕"))
async def test_swap_preserves_service(monkeypatch, region):
    roster, inventory, cases, member, writes = setup(monkeypatch, region)
    if region == "광명":
        cases.pop("I7")
    result = await flow.graph.ainvoke(INPUT)
    assert result["status"] == "completed", result["response"]
    cfg = sheets.REGIONS[region]
    assert writes.count(cfg.inventory_gid) == 1
    assert result["receipts"]["inventory"]["rows"] == [2, 3]
    assert all(r["verified"] for r in result["receipts"].values())
    if region == "울진":
        assert (roster["AH6"], roster["AJ6"], roster["AK6"], roster["Z6"]) == (
            "교체완료",
            NEW,
            NEW_IMEI,
            "2208",
        )
        assert roster["AS6"].endswith("기존 명부 메모")
    elif region == "영덕":
        assert (roster["Y6"], roster["Z6"]) == (NEW, NEW_IMEI)
    else:
        assert (roster["AJ4"], roster["AK4"]) == ("교체완료", DAY)
        assert result["receipts"]["roster"]["status"] == "updated"
        assert result["receipts"]["as_update"]["status"] == "skipped"
    assert cfg.roster_gid in writes
    assert not any(inventory.get(f"{c}2") for c in "EFGHIJK")
    assert [inventory[c + "3"] for c in "EFGHIJK"] == [
        "정춘삼",
        DAY,
        "완료",
        NAME,
        "보호자",
        "딸",
        "010-0000-0001",
    ]
    assert (
        inventory[cfg.holder + "2"] == "정춘삼"
        and inventory[cfg.holder + "3"] == "가입자 설치중"
    )
    assert inventory[cfg.checked + "2"] == inventory[cfg.checked + "3"] == DAY
    assert inventory["L2"].endswith("인수") and inventory["L3"].endswith("입고")
    if region != "광명":
        assert (cases["S7"], cases["X7"], cases["Y7"]) == (
            "처리완료",
            DAY,
            "기기교체완료",
        )
    assert "S8" not in cases
    assert member.ops == ["uninstall", "install", "notes"]
    assert [g["id"] for g in member.member["guardians"]] == [7, 8] and member.member[
        "full_name"
    ] == NAME
    assert (
        member.member["general_notes"]
        == f"26.11.23 [현지관리자 방문] 기기교체/2208 -> {NEW}\n이전 기록"
    )
    old_writes = list(writes)
    assert (await flow.run(INPUT))["status"] == "blocked"
    assert writes == old_writes and len(member.ops) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "conflict",
    [
        "owner",
        "imei",
        "duplicate",
        "same",
        "occupied",
        "master_occupied",
        "master_sn",
        "formula",
        "addr",
    ],
)
async def test_preflight_no_writes(monkeypatch, conflict):
    roster, inv, _, m, writes = setup(monkeypatch, "울진")
    msg = INPUT["message"]
    if conflict == "owner":
        inv["H2"] = "다른사람"
        roster["Z6"] = OLD
        roster["AA6"] = ""
    if conflict == "imei":
        inv["D2"] = NEW_IMEI
    if conflict == "duplicate":
            inv["C4"] = NEW
    if conflict == "same":
        msg = msg.replace("2197", "2208")
    if conflict == "occupied":
        inv["H3"] = "다른사람"
    if conflict == "master_occupied":
        m.new["ward"] = {"id": 10}
    if conflict == "master_sn":
        m.old["sn"] = NEW
    if conflict == "formula":
        roster["AS6"] = "=A6"
    if conflict == "addr":
        msg = msg.replace("58", "58-1")
    result = await flow.run({**INPUT, "message": msg})
    assert result["status"] == "blocked"
    assert m.ops == writes == []


@pytest.mark.asyncio
async def test_uncertain_master_install_stops_at_verified_uninstall(monkeypatch):
    _, _, _, m, _ = setup(monkeypatch, "영덕")
    m.fail = True
    result = await flow.run(INPUT)
    assert (
        result["status"] == "failed"
        and result["receipts"]["member"]["status"] == "unknown"
    )
    assert result["receipts"]["member"]["changes"] == ["기존 기기 설치 해제 확인"]
    assert m.ops == ["uninstall", "install"]


@pytest.mark.asyncio
async def test_ocr_and_literal_address_matching(monkeypatch):
    async def different(reference, candidates, region):
        return ["different"] * len(candidates)

    monkeypatch.setattr("ax_integrations.address_review.classify_addresses", different)
    assert flow.parse_replacement(
        f"기기교체\n가입자명: {NAME}\n도로명 주소: 가상로 8길 58\n교체 S/N: 2197"
    )["new_sn"] == "00002197"
    for wrong in ("가상로8길 5", "상로8길 58", "다른읍 가상로8길 58", "가상로8길 58-1"):
        assert not await replacement_address(wrong, ADDRESS, "울진")
    with pytest.raises(ValueError):
        flow.parse_replacement(INPUT["message"] + " 취소")


def test_selected_workflow_accepts_the_name_first_template():
    assert flow.parse_replacement(
        f"{NAME}/가상로 8길 58/고장/2197"
    )["new_sn"] == "00002197"
    with pytest.raises(ValueError):
        flow.parse_replacement("기기회수/가상로 8길 58/테스트/2197")


@pytest.mark.asyncio
async def test_uses_active_uljin_replacement_and_closes_both_matching_cases(
    monkeypatch,
):
    roster, _, cases, member, _ = setup(monkeypatch, "울진")
    roster.update(
        AH6="교체완료", AJ6="2208", AK6=OLD_IMEI, Z6="0001", AA6="000000000000001"
    )
    cases.update(C9="기기교체", E9="울진군", I9=NAME, H9="가상로 8길 58")
    result = await flow.run({**INPUT, "manager": "영덕꽃집"})
    assert result["status"] == "completed", result["response"]
    assert (
        result["receipts"]["as_update"]["rows"] == [7, 9]
        and cases["Y9"] == "기기교체완료"
    )
    assert member.ops == ["uninstall", "install", "notes"]


@pytest.mark.asyncio
async def test_master_device_search_and_install_http_contract(tmp_path):
    import json

    import httpx
    from ax_integrations.ansimk_members import AnsimkMembersClient

    requests = []

    def handle(request):
        requests.append((request.method, request.url.path))
        if request.method == "GET":
            assert dict(request.url.params) == {
                "search": NEW,
                "page": "1",
                "pageSize": "50",
            }
            return httpx.Response(
                200,
                json={
                    "data": [{"id": 5, "sn": NEW, "imei": NEW_IMEI, "ward": None}],
                    "totalItemCount": 1,
                },
            )
        assert json.loads(request.content) == {"ward_pk": 6, "place": "거실"}
        return httpx.Response(204)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        client = AnsimkMembersClient(http, tmp_path / "unused")
        assert (await client.search_devices(NEW))[0]["sn"] == NEW
        await client.install(5, 6, "거실")
    assert requests == [
        ("GET", "/api/admin/devices/"),
        ("POST", "/api/admin/devices/5/install/"),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("signal", ["confirmed", "disconnected", "unverified"])
async def test_kakao_replacement_observes_new_device_before_writes(monkeypatch, signal):
    _, _, _, member, writes = setup(monkeypatch, "영덕")

    async def observe(imei):
        assert imei == NEW_IMEI
        assert not writes and not member.ops
        return {
            "signal_status": signal,
            "signal_checks": 2,
            "signal_window_seconds": 15,
        }

    monkeypatch.setattr(flow, "observe_signal", observe)
    result = await flow.graph.ainvoke(
        {
            **INPUT,
            "message": f"기기교체/{NAME}/가상로8길58/{NEW}",
            "kakao_version": "1",
            "source": "kakao",
        }
    )
    assert result["signal_status"] == signal and result["subscriber_name"] == NAME
    if signal == "confirmed":
        assert result["status"] == "completed"
        assert all(r["verified"] for r in result["receipts"].values())
    else:
        assert result["status"] == "blocked" and not writes and not member.ops
        assert all(not r["verified"] for r in result["receipts"].values())


def test_kakao_replacement_lot_number():
    assert (
        flow.parse_replacement(f"기기교체/{NAME}/영덕군 가상면 가상리 90/{NEW}")[
            "address"
        ]
        == "영덕군 가상면 가상리 90"
    )


@pytest.mark.parametrize(
    "fields", permutations(("기기교체", NAME + "님", "가상로 8길 58", "0217"))
)
def test_replacement_identifies_each_field_by_content(fields):
    assert flow.parse_replacement("/".join(fields)) == {
        "name": NAME,
        "address": "가상로 8길 58",
        "new_sn": "00000217",
    }


@pytest.mark.parametrize(
    "supplied,expected",
    [("0", "00000000"), ("93", "00000093"), ("0217", "00000217"),
     ("00300093", "00300093")],
)
def test_replacement_pads_requested_serial_to_eight_digits(supplied, expected):
    command = f"기기교체/{NAME}/가상로 8길 58/{supplied}"
    assert flow.parse_replacement(command)["new_sn"] == expected
    labeled = f"기기교체\n가입자명: {NAME}\n도로명 주소: 가상로 8길 58\n교체 S/N: {supplied}"
    assert flow.parse_replacement(labeled)["new_sn"] == expected


@pytest.mark.parametrize("supplied", ("", "123456789", "12A", "-1"))
def test_replacement_rejects_invalid_serial(supplied):
    with pytest.raises(ValueError):
        flow.parse_replacement(f"기기교체/{NAME}/가상로 8길 58/{supplied}")


@pytest.mark.asyncio
async def test_padded_serial_selects_exact_inventory_device(monkeypatch):
    roster, inventory, _, member, writes = setup(monkeypatch, "울진")
    inventory["C3"] = "00000093"
    member.new["sn"] = "00000093"
    async def search_devices(serial):
        assert serial == "00000093"
        return [deepcopy(member.new)]
    monkeypatch.setattr(member, "search_devices", search_devices)
    message = f"기기교체/{NAME}/가상로 8길 58/93"
    result = await flow.run({**INPUT, "message": message})
    assert result["status"] == "completed", result["response"]
    assert roster["AJ6"] == "00000093"
    assert writes


@pytest.mark.asyncio
async def test_short_serial_does_not_select_suffix_match(monkeypatch):
    _, _, _, member, writes = setup(monkeypatch, "울진")
    message = f"기기교체/{NAME}/가상로 8길 58/2197"
    result = await flow.run({**INPUT, "message": message})
    assert result["status"] == "blocked"
    assert not writes and not member.ops


@pytest.mark.parametrize(
    "message",
    [
        "기기교체/가상인/다른이/2197",
        "가상로 8길 58/기기교체/2197/2198",
        "기기교체/기기교체/가상로 8길 58/2197",
    ],
)
def test_replacement_requires_unambiguous_fields(message):
    with pytest.raises(ValueError):
        flow.parse_replacement(message)


def test_replacement_schema_does_not_require_sender():
    assert "manager" not in flow.graph.get_input_jsonschema().get("required", [])


@pytest.mark.asyncio
@pytest.mark.parametrize("region", ("울진", "광명", "영덕"))
@pytest.mark.parametrize("metadata", ({}, {"manager": None}, {"manager": " "}, {"manager": "다른발신자"}))
async def test_replacement_uses_existing_installer_without_sender(monkeypatch, region, metadata):
    _, inv, _, member, _ = setup(monkeypatch, region)
    inv["E2"] = "기존설치자"
    inv[sheets.REGIONS[region].holder + "3"] = "새기기보유자"

    async def observe(imei):
        assert imei == NEW_IMEI
        return {"signal_status": "confirmed", "signal_checks": 1}

    monkeypatch.setattr(flow, "observe_signal", observe)
    result = await flow.graph.ainvoke({
        "replacement_version": "1", "source": "kakao", "kakao_version": "1",
        "message": INPUT["message"], **metadata,
    })
    assert result["status"] == "completed", result["response"]
    assert inv["E3"] == inv[sheets.REGIONS[region].holder + "2"] == "기존설치자"
    assert inv[sheets.REGIONS[region].holder + "3"] == "가입자 설치중"
    assert all(inv.get(col + "2", "") == "" for col in "EFGHIJK")
    assert member.ops == ["uninstall", "install", "notes"]


@pytest.mark.asyncio
@pytest.mark.parametrize("installer", ("", " ", None, 123, "=A1"))
async def test_replacement_missing_installer_blocks_before_writes(monkeypatch, installer):
    _, inv, _, member, writes = setup(monkeypatch, "영덕")
    inv["E2"] = installer
    result = await flow.run(INPUT)
    assert result["status"] == "blocked"
    assert not writes and not member.ops
    assert "카톡을 보낸" not in result["response"]


@pytest.mark.asyncio
async def test_replacement_rechecks_installer_before_inventory_write(monkeypatch):
    _, inv, _, member, writes = setup(monkeypatch, "광명")
    prepare = flow.prepare_swap

    async def changed_installer(*args):
        swap = await prepare(*args)
        inv["E2"] = "변경된설치자"
        return swap

    monkeypatch.setattr(flow, "prepare_swap", changed_installer)
    result = await flow.run(INPUT)
    assert result["status"] == "blocked"
    assert not writes and not member.ops
    assert "E3" not in inv
