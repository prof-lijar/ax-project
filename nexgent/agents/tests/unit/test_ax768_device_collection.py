"""Service termination acceptance cases. The graph sees only in-memory test records."""

import re
from datetime import date

import pytest
from ax_integrations.google_sheets import SheetsError
from subscriber_identity_stub import install_identity_model

from workflows.ax768 import collection_member
from workflows.ax768 import collection_sheets as sheets
from workflows.ax768 import device_collection as flow
from workflows.ax768.as_update import cell_update
from workflows.ax768.information_sheets import AS_LAYOUT, Table

NAME = "테스트_김하늘"
ADDRESS = "테스트로8길 10 (가상아파트)"
SERIAL = "00100116"
TODAY = date(2026, 11, 23)
DAY = (TODAY - date(1899, 12, 30)).days
INPUT = {
    "collection_version": "1",
    "manager": "삼",
    "message": f"{ADDRESS},{NAME}님 기기회수 따님집에가심~~",
    "faulty": False,
}


class MemoryTable(Table):
    def __init__(self, gid, start, layout, values, writes):
        super().__init__(None, gid, start, layout)
        self.values = values
        self.writes = writes
        self.end = 10

    async def initialize(self):
        await self.check_headers()

    async def read(self, ranges, render="FORMATTED_VALUE"):
        result = []
        for area in ranges:
            if area == "1:1":
                result.append(
                    [[self.values.get(f"{chr(65 + i)}1", "") for i in range(26)]]
                )
                continue
            first, _, last = area.partition(":")
            col, num = re.fullmatch(r"([A-Z]+)(\d+)", first).groups()
            end = int(last[len(col) :]) if last else int(num)
            result.append(
                [
                    [self.values.get(f"{col}{row}", "")]
                    for row in range(int(num), end + 1)
                ]
            )
        return result

    async def write(self, before, changes):
        self.writes.append(self.gid)
        for row, col, value, _ in changes:
            self.values[f"{col}{row}"] = value


class Members:
    mobile = "010-0000-0001"

    def __init__(self):
        self.member = {
            "id": 5,
            "full_name": NAME,
            "address": ADDRESS,
            "general_notes": "기존 메모\n",
            "devices": [{"id": 6, "sn": SERIAL}],
            "guardians": [{"id": 7, "mobile": self.mobile}],
        }
        self.wards = [{"id": 5}]
        self.deleted = False
        self.ops = []
        self.fail_delete = False

    async def login(self):
        pass

    async def search(self, name):
        return [self.member]

    async def detail(self, member_id):
        assert member_id == 5
        return self.member

    async def search_guardians(self, mobile):
        assert mobile == self.mobile
        return [] if self.deleted else [{"id": 7, "mobile": self.mobile}]

    async def guardian(self, gid):
        assert gid == 7
        return {"id": gid, "mobile": self.mobile, "wards": self.wards}

    async def uninstall(self, device_id):
        assert device_id == 6
        self.ops.append("uninstall")
        self.member["devices"] = []

    async def unlink_guardian(self, member_id, guardian_id):
        assert (member_id, guardian_id) == (5, 7)
        self.ops.append("unlink")
        self.member["guardians"] = []
        self.wards = [ward for ward in self.wards if ward["id"] != member_id]

    async def delete_guardian(self, guardian_id):
        assert guardian_id == 7
        self.ops.append("delete")
        if self.fail_delete:
            raise TimeoutError()
        self.deleted = True

    async def guardian_deleted(self, guardian_id):
        assert guardian_id == 7
        return self.deleted

    async def close_member(self, member_id, name, notes):
        self.ops.append("close")
        self.member.update(full_name=name, general_notes=notes)


def setup(monkeypatch, region, cases=True):
    install_identity_model(monkeypatch)
    tables = {cfg.roster_gid: dict(cfg.headers) for cfg in sheets.REGIONS.values()}
    cfg = sheets.REGIONS[region]
    roster = tables[cfg.roster_gid]
    row = cfg.start
    roster.update(
        {
            f"{cfg.name}{row}": NAME,
            f"{cfg.address}{row}": ADDRESS,
            f"{cfg.serial}{row}": SERIAL,
        }
    )
    if region == "광명":
        roster.update(X3="설치자", AC3="설치취소", AG3="비고", X4="명부관리자")
    else:
        policy = sheets.POLICIES[region]
        roster.update(
            {
                policy.installed + "4": "완료여부",
                policy.collected + "4": "회수필요",
                policy.received + "4": policy.received_header,
            }
        )

    async def count(*args):
        return 3000

    monkeypatch.setattr(sheets, "installation_count", count)
    inv = tables[cfg.inventory_gid] = {
        "C1": "단말정보 (시리얼 넘버)",
        "C2": SERIAL,
        "D1": "단말 IMEI값(실데이타)",
        "L1": "비고",
        "L2": "인수기록",
        "H2": NAME,
        f"{cfg.holder}1": "보유자",
        f"{cfg.checked}1": "확인일" if region == "울진" else "확인일자",
    }
    if region == "울진":
        inv["O1"] = "기기고장"
    inv.update(
        dict(
            zip(
                ("E1", "F1", "G1", "H1", "I1", "J1", "K1"),
                (
                    "설치자",
                    "설치날짜",
                    "설치확인",
                    "가입자",
                    "보호자",
                    "관계",
                    "보호자 연락처",
                ),
            )
        )
    )
    inv["K2"] = "기존 연락처"
    inv["E2"] = "기존관리자"
    inv.update(F2=DAY - 30, G2="설치완료", I2="기존 보호자", J2="자녀")
    case = tables[2142794645] = dict(AS_LAYOUT.headers)
    for n in (7, 8):
        case.update(
            {
                f"I{n}": NAME,
                f"H{n}": ADDRESS,
                f"E{n}": region,
                f"C{n}": "기기회수" if n == 7 and cases else "정보확인",
            }
        )
    writes = []
    monkeypatch.setattr(
        sheets,
        "table_for",
        lambda http, token, book, gid, start, layout: MemoryTable(
            gid, start, layout, tables[gid], writes
        ),
    )
    monkeypatch.setattr(
        flow, "auth_settings", lambda: (lambda _: None, "TEST_COLLECTION_TOKEN")
    )
    monkeypatch.setenv("TEST_COLLECTION_TOKEN", "fake")
    monkeypatch.setattr(flow, "korea_today", lambda: TODAY)
    members = Members()
    monkeypatch.setattr(flow.AnsimkMembersClient, "from_env", lambda _: members)
    return roster, inv, case, members, writes


@pytest.mark.asyncio
@pytest.mark.parametrize("region", ("울진", "영덕", "광명"))
async def test_regional_service_termination(monkeypatch, region):
    roster, inv, case, member, writes = setup(
        monkeypatch, region, cases=region != "광명"
    )
    result = await flow.graph.ainvoke(
        {
            **INPUT,
            "faulty": region == "울진",
            "manager": "영덕꽃집" if region == "영덕" else "삼",
        }
    )
    assert result["status"] == "completed", result["response"]
    assert all(r["verified"] for r in result["receipts"].values())
    cfg = sheets.REGIONS[region]
    assert inv[f"{cfg.holder}2"] == "기존관리자"
    assert all(inv[f"{col}2"] == "" for col in "EFGHIJK")
    assert (
        inv[f"{cfg.checked}2"] == DAY
        and inv["L2"] == f"26.11.23 {NAME}님 기기회수\n인수기록"
    )
    if region == "광명":
        assert (roster["AB4"], roster["AE4"], roster["AF4"]) == (
            "회수완료",
            DAY,
            "명부관리자",
        )
        assert all(not inv.get(f"{col}2") for col in "EFGHIJK")
        assert result["receipts"]["as_update"]["status"] == "skipped" and writes == [
            cfg.roster_gid,
            cfg.inventory_gid,
        ]
    else:
        assert roster["AP6" if region == "울진" else "AK6"] == "대시보드 삭제필요"
        assert (
            roster["AS6" if region == "울진" else "AN6"]
            == f"26.11.23 [현지관리자 방문] {NAME}님 기기회수"
        )
        assert (case["S7"], case["X7"], case["Y7"]) == (
            "처리완료",
            DAY,
            "정보확인완료",
        )
        assert "S8" not in case
        if region == "울진":
            assert "O2" not in inv
    assert member.ops == ["uninstall", "unlink", "delete", "close"]
    assert member.member["full_name"] == NAME + "_회수완료"
    assert (
        member.member["general_notes"]
        == f"26.11.23 [현지관리자 방문] 기기회수/{SERIAL}\n기존 메모\n"
    )
    # A replay cannot delete another account or duplicate the notes.
    assert (await flow.run(INPUT))["status"] == "blocked"
    assert len(member.ops) == 4


@pytest.mark.asyncio
async def test_collection_as_read_failure_does_not_stop_service_termination(monkeypatch):
    _, inventory, _, member, writes = setup(monkeypatch, "광명", cases=False)

    async def unavailable(*args, **kwargs):
        raise SheetsError("Google request outcome unknown; inspect the sheet before replaying any mutation")

    monkeypatch.setattr(flow, "case_plan", unavailable)
    result = await flow.run(INPUT)
    assert result["status"] == "blocked"
    assert [result["receipts"][key]["verified"] for key in ("roster", "inventory", "member")] == [True] * 3
    assert result["receipts"]["as_update"]["status"] == "blocked"
    assert member.ops == ["uninstall", "unlink", "delete", "close"]
    assert inventory["E2"] == "" and len(writes) == 2


@pytest.mark.asyncio
async def test_collection_as_uncertain_write_retains_verified_core(monkeypatch):
    _, _, _, member, writes = setup(monkeypatch, "울진")
    original = flow.case_plan

    async def uncertain(*args, **kwargs):
        plan = await original(*args, **kwargs)
        write = plan.table.write

        async def changed_then_lost(before, changes):
            await write(before, changes)
            raise SheetsError("Google request outcome unknown; inspect the sheet before replaying any mutation")

        plan.table.write = changed_then_lost
        return plan

    monkeypatch.setattr(flow, "case_plan", uncertain)
    result = await flow.run(INPUT)
    assert result["status"] == "failed"
    assert all(result["receipts"][key]["verified"] for key in ("roster", "inventory", "member"))
    assert result["receipts"]["as_update"]["status"] == "unknown"
    assert member.ops == ["uninstall", "unlink", "delete", "close"]
    assert len(writes) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "problem",
    [
        "duplicate_sn",
        "wrong_sn",
        "missing_guardian_link",
        "formula",
        "duplicate_person",
    ],
)
async def test_preflight_blocks_all_writes(monkeypatch, problem):
    roster, inv, _, member, writes = setup(monkeypatch, "광명")
    inputs = dict(INPUT)
    if problem == "duplicate_sn":
        inv["C3"] = SERIAL
    if problem == "wrong_sn":
        member.member["devices"][0]["sn"] = "other"
    if problem == "missing_guardian_link":
        member.wards = [{"id": 99}]
    if problem == "formula":
        inv["E2"] = "=1+1"
    if problem == "duplicate_person":
        roster.update(D5=NAME, G5=ADDRESS, V5=SERIAL)
    assert (await flow.run(inputs))["status"] == "blocked"
    assert writes == member.ops == []


@pytest.mark.asyncio
@pytest.mark.parametrize("region", ("울진", "영덕", "광명"))
async def test_shared_guardian_collection_preserves_other_subscribers(
    monkeypatch, region
):
    _, _, _, member, writes = setup(monkeypatch, region)
    others = [{"id": 99}, {"id": 100}]
    member.wards = [others[0], {"id": 5}, others[1]]

    result = await flow.run(INPUT)

    assert result["status"] == "completed", result["response"]
    assert all(r["verified"] for r in result["receipts"].values())
    assert writes
    assert member.ops == ["uninstall", "unlink", "close"]
    assert member.wards == others
    assert not member.deleted
    assert member.member["guardians"] == member.member["devices"] == []
    assert member.member["full_name"] == NAME + "_회수완료"
    assert result["receipts"]["member"]["changes"] == [
        "기기 설치 해제 확인",
        "가입자에서 보호자 연결 해제 확인",
        "다른 가입자와 연결된 보호자 계정 유지 확인",
        "가입자명 및 일반 사항 저장 확인",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("when", ("before_apply", "during_unlink"))
async def test_new_shared_guardian_link_preserves_account(monkeypatch, when):
    _, _, _, member, _ = setup(monkeypatch, "울진")
    plan = await collection_member.prepare_member(
        member, "울진", {"name": NAME, "address": ADDRESS}, SERIAL, TODAY, SERIAL
    )
    if when == "before_apply":
        member.wards.append({"id": 99})
    else:
        unlink = member.unlink_guardian

        async def add_link_during_unlink(member_id, guardian_id):
            await unlink(member_id, guardian_id)
            member.wards.append({"id": 99})

        monkeypatch.setattr(member, "unlink_guardian", add_link_during_unlink)

    await collection_member.apply_member(member, plan, [], lambda: None)
    assert member.ops == ["uninstall", "unlink", "close"]
    assert member.wards == [{"id": 99}]
    assert not member.deleted


@pytest.mark.asyncio
@pytest.mark.parametrize("problem", ("target_remains", "other_link_lost", "malformed"))
async def test_shared_guardian_unlink_requires_readback(monkeypatch, problem):
    _, _, _, member, _ = setup(monkeypatch, "울진")
    member.wards.append({"id": 99})
    unlink = member.unlink_guardian

    async def bad_unlink(member_id, guardian_id):
        await unlink(member_id, guardian_id)
        if problem == "target_remains":
            member.wards.append({"id": member_id})
        elif problem == "other_link_lost":
            member.wards = []
        else:
            member.wards = None

    monkeypatch.setattr(member, "unlink_guardian", bad_unlink)
    result = await flow.run(INPUT)
    assert result["status"] == "failed"
    assert not result["receipts"]["member"]["verified"]
    assert member.ops == ["uninstall", "unlink"]
    assert not member.deleted


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "wards", [None, {}, [], [{"id": 99}], [{"id": "5"}], [{"id": 5}, {"id": 5}]]
)
async def test_invalid_guardian_links_block_before_writes(monkeypatch, wards):
    _, _, _, member, writes = setup(monkeypatch, "울진")
    member.wards = wards
    result = await flow.run(INPUT)
    assert result["status"] == "blocked"
    assert member.ops == writes == []


@pytest.mark.asyncio
async def test_unknown_delete_preserves_progress_and_stops_rename(monkeypatch):
    _, _, _, member, _ = setup(monkeypatch, "울진")
    member.fail_delete = True
    result = await flow.run(INPUT)
    assert result["status"] == "failed"
    assert result["receipts"]["member"]["status"] == "unknown"
    assert result["receipts"]["member"]["changes"] == [
        "기기 설치 해제 확인",
        "가입자에서 보호자 연결 해제 확인",
    ]
    assert member.ops == ["uninstall", "unlink", "delete"]
    assert (await flow.run(INPUT))["status"] == "blocked"
    assert member.ops == ["uninstall", "unlink", "delete"]


def test_clear_removes_value_and_preserves_formatting():
    change = cell_update(3, 4, 5, "")["updateCells"]
    assert (
        change["rows"] == [{"values": [{}]}] and change["fields"] == "userEnteredValue"
    )


def test_both_scenario_formats():
    expected = {"name": NAME, "address": ADDRESS, "reason": "따님집에가심~~"}
    assert flow.parse_collection(INPUT["message"]) == expected
    assert (
        flow.parse_collection(f"기기회수/{NAME}/{ADDRESS}/따님집에가심~~") == expected
    )
    with pytest.raises(ValueError):
        flow.parse_collection(INPUT["message"] + " 회수 취소")


@pytest.mark.asyncio
@pytest.mark.parametrize("matching_imei", [True, False])
async def test_short_roster_serial_requires_independent_imei(
    monkeypatch, matching_imei
):
    roster, inventory, _, member, writes = setup(monkeypatch, "울진")
    roster.update(Z6=SERIAL[-4:], AA6="123456789012345")
    inventory["D2"] = roster["AA6"] if matching_imei else "223456789012345"
    result = await flow.run(INPUT)
    assert result["status"] == ("completed" if matching_imei else "blocked")
    if not matching_imei:
        assert writes == member.ops == []


def test_labeled_ocr_and_typed_action_keep_full_identity_and_reason():
    text = f"기기회수\n\n가입자명: {NAME}\n도로명 주소: {ADDRESS}\n사유: 이사"
    assert flow.parse_collection(text) == {
        "name": NAME,
        "address": ADDRESS,
        "reason": "이사",
    }
    with pytest.raises(ValueError):
        flow.parse_collection(text + "\n이름: 다른사람")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "master_serial, completes",
    [
        ("2208", True),
        ("00002208", True),
        (2208, True),
        ("00002209", False),
        ("10002208", False),
        ("000002208", False),
        ("2208x", False),
        (None, False),
        ("", False),
    ],
)
async def test_collection_master_serial_zero_padding(
    monkeypatch, master_serial, completes
):
    roster, inventory, _, member, writes = setup(monkeypatch, "울진", cases=False)
    roster.update(C6="이은경", H6="헌릉로 8길58", Z6="2208", AA6="869016079694846")
    inventory.update(C2="00002208", D2=roster["AA6"], H2="이은경")
    member.member.update(full_name="이은경", address="헌릉로 8길58")
    member.member["devices"][0]["sn"] = master_serial
    result = await flow.run(
        {
            "collection_version": "1",
            "kakao_version": "1",
            "source": "kakao",
            "message": "기기회수/철회요청/이은경/헌릉로8길58",
        }
    )
    assert result["status"] == ("completed" if completes else "blocked"), result
    if completes:
        assert all(r["verified"] for r in result["receipts"].values())
        assert member.ops == ["uninstall", "unlink", "delete", "close"]
    else:
        assert result["receipts"]["member"]["status"] == "blocked"
        assert writes == member.ops == []


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", ["serial", "id"])
async def test_zero_padded_serial_still_rechecks_device_before_uninstall(
    monkeypatch, changed
):
    _, _, _, member, _ = setup(monkeypatch, "울진")
    member.member["devices"][0]["sn"] = "2208"
    plan = await collection_member.prepare_member(
        member, "울진", {"name": NAME, "address": ADDRESS}, "00002208", TODAY, "2208"
    )
    member.member["devices"][0]["sn" if changed == "serial" else "id"] = (
        "10002208" if changed == "serial" else 99
    )
    with pytest.raises(ValueError, match="설치 기기가 변경"):
        await collection_member.apply_member(member, plan, [], lambda: None)
    assert member.ops == []


@pytest.mark.asyncio
@pytest.mark.parametrize("region", sheets.REGIONS)
@pytest.mark.parametrize("faulty", [False, True])
async def test_collection_does_not_require_or_write_fault_columns(
    monkeypatch, region, faulty
):
    _, inventory, _, _, _ = setup(monkeypatch, region)
    # Missing, existing and duplicate fault headers never change collection policy.
    if region != "광명":
        inventory.update(R1="기기고장", R2="기존 고장 기록")
    result = await flow.run({**INPUT, "faulty": faulty, "manager": "이은경"})
    assert result["status"] == "completed", result["response"]
    cfg = sheets.REGIONS[region]
    assert inventory[f"{cfg.holder}2"] == "기존관리자"
    assert inventory[f"{cfg.checked}2"] == DAY
    assert all(inventory[f"{col}2"] == "" for col in "EFGHIJK")
    if region != "광명":
        assert inventory["R2"] == "기존 고장 기록"
    if region == "울진":
        assert "O2" not in inventory


@pytest.mark.asyncio
@pytest.mark.parametrize("region", sheets.REGIONS)
@pytest.mark.parametrize("manager", ["", "   ", "=A2"])
async def test_invalid_installed_manager_blocks_before_writes(
    monkeypatch, region, manager
):
    _, inventory, _, member, writes = setup(monkeypatch, region)
    inventory["E2"] = manager
    result = await flow.run(INPUT)
    assert result["status"] == "blocked"
    assert result["receipts"]["inventory"]["status"] == "blocked"
    assert writes == member.ops == []


@pytest.mark.asyncio
async def test_installed_manager_change_is_detected_before_copy(monkeypatch):
    _, inventory, _, _, writes = setup(monkeypatch, "광명")
    _, plan = await sheets.inventory_plan(
        None, None, "광명", {"name": NAME, "imei": ""}, SERIAL, "회수 기록", DAY
    )
    inventory["E2"] = "변경된관리자"
    with pytest.raises(ValueError, match="저장 직전에"):
        await plan.recheck()
    assert not writes


@pytest.mark.asyncio
async def test_gwangmyeong_faulty_kakao_collection_without_fault_header(monkeypatch):
    roster, inventory, _, member, writes = setup(monkeypatch, "광명", cases=False)
    address = "경기 광명시 광명로927번길 6-10"
    roster.update(D4="김천희", G4=address)
    inventory["H2"] = member.member["full_name"] = "김천희"
    member.member["address"] = address
    result = await flow.graph.ainvoke(
        {
            **INPUT,
            "kakao_version": "1",
            "source": "kakao",
            "message": f"기기회수/김천희/{address}",
            "manager": "이은경",
            "faulty": True,
        }
    )
    assert result["status"] == "completed", result["response"]
    assert all(r["verified"] for r in result["receipts"].values())
    assert inventory["N2"] == "기존관리자" and inventory["O2"] == DAY
    assert writes == [
        sheets.REGIONS["광명"].roster_gid,
        sheets.REGIONS["광명"].inventory_gid,
    ]


@pytest.mark.asyncio
async def test_master_adapter_control_paths_and_deletion_readback():
    import json

    import httpx
    from ax_integrations.ansimk_members import AnsimkMembersClient, MembersRejected

    calls = []

    def handle(request):
        path = request.url.path
        calls.append((request.method, path))
        if request.method == "GET":
            return httpx.Response(404 if path.endswith("/7/") else 403)
        if request.method == "PUT":
            assert json.loads(request.content) == {
                "full_name": NAME + "_회수완료",
                "general_notes": "기록",
            }
            return httpx.Response(200, json={"data": {}})
        return httpx.Response(204)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        client = AnsimkMembersClient(http, "unused")
        await client.uninstall(6)
        await client.unlink_guardian(5, 7)
        await client.delete_guardian(7)
        assert await client.guardian_deleted(7)
        with pytest.raises(MembersRejected):
            await client.guardian_deleted(8)
        await client.close_member(5, NAME + "_회수완료", "기록")
    assert calls == [
        ("POST", "/api/admin/devices/6/uninstall/"),
        ("DELETE", "/api/admin/wards/5/guardians/7/"),
        ("DELETE", "/api/admin/guardians/7/delete/"),
        ("GET", "/api/admin/guardians/7/"),
        ("GET", "/api/admin/guardians/8/"),
        ("PUT", "/api/admin/wards/5/update/"),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("source", [None, "kakao"])
async def test_collection_only_needs_a_message(monkeypatch, source):
    _, _, _, _, writes = setup(monkeypatch, "광명", cases=False)
    request = {
        "collection_version": "1",
        "message": f"기기회수/{NAME}/{ADDRESS}",
    }
    if source:
        request.update(source=source, kakao_version="1")
    result = await flow.graph.ainvoke(request)
    assert result["status"] == "completed" and result["subscriber_name"] == NAME
    assert all(r["verified"] for r in result["receipts"].values())
    assert result["receipts"]["as_update"]["status"] == "skipped"
    assert writes


@pytest.mark.parametrize(
    "reason", ["사망", "장기입원", "장기 외출", "철회 요청", "타지역 이사"]
)
@pytest.mark.parametrize("identity", [(NAME, ADDRESS), (NAME,), (ADDRESS,), (SERIAL,)])
def test_manual_command_in_every_order(reason, identity):
    from itertools import permutations

    first = flow.parse_collection("/".join(("기기회수", reason, *identity)), kakao=True)
    assert first["reason"] == reason
    for fields in permutations(("기기회수", reason, *identity)):
        assert flow.parse_collection("/".join(fields), kakao=True) == first


@pytest.mark.asyncio
@pytest.mark.parametrize("source", [None, "kakao"])
@pytest.mark.parametrize(
    "identity",
    ["김천희", "경기 광명시 광명로927번길", "김천희/경기 광명시 광명로927번길"],
)
async def test_collection_uses_resolved_roster_identity(monkeypatch, identity, source):
    roster, inventory, _, member, writes = setup(monkeypatch, "광명", cases=False)
    address = "경기 광명시 광명로927번길 12, 101호 (가상동)"
    roster.update(D4="김천희", G4=address)
    inventory["H2"] = member.member["full_name"] = "김천희"
    member.member["address"] = address
    request = {
        "collection_version": "1",
        "message": f"기기회수/사망/{identity}",
    }
    if source:
        request.update(source=source, kakao_version="1")
    result = await flow.run(request)
    assert result["status"] == "completed", result["response"]
    assert writes and result["subscriber_name"] == "김천희"
    assert "기기회수/사망/" in member.member["general_notes"]
    assert roster["AC4"] == "사망" and roster["AF4"] == "명부관리자"
    assert "기기회수/사망" in roster["AG4"]
    assert inventory["N2"] == "기존관리자"


@pytest.mark.asyncio
async def test_collection_preserves_existing_roster_reason_when_omitted(monkeypatch):
    roster, _, _, _, _ = setup(monkeypatch, "광명")
    roster["AC4"] = "장기입원"
    result = await flow.run({**INPUT, "manager": "", "faulty": True})
    assert result["status"] == "completed", result["response"]
    assert roster["AC4"] == "장기입원" and roster["AF4"] == "명부관리자"


@pytest.mark.asyncio
async def test_collection_requires_roster_installer_before_any_write(monkeypatch):
    roster, _, _, member, writes = setup(monkeypatch, "광명")
    roster["X4"] = ""
    result = await flow.run(INPUT)
    assert result["status"] == "blocked" and "X열" in result["response"]
    assert writes == member.ops == []


@pytest.mark.asyncio
async def test_collection_rechecks_roster_installer_before_copy(monkeypatch):
    roster, _, _, _, writes = setup(monkeypatch, "광명")
    *_, plan = await sheets.roster_plan(
        None, None, flow.parse_collection(INPUT["message"]), TODAY
    )
    roster["X4"] = "변경된관리자"
    with pytest.raises(ValueError, match="저장 직전에"):
        await plan.recheck()
    assert not writes


@pytest.mark.asyncio
@pytest.mark.parametrize("identity", [NAME, "테스트로8길", f"{NAME}/테스트로8길"])
async def test_duplicate_collection_identifiers_block_before_writes(
    monkeypatch, identity
):
    roster, _, _, member, writes = setup(monkeypatch, "광명")
    roster.update(D5=NAME, G5="테스트로8길 99")
    result = await flow.run(
        {
            **INPUT,
            "source": "kakao",
            "kakao_version": "1",
            "message": f"{identity}/사망/기기회수",
        }
    )
    assert result["status"] == "blocked" and "여러" in result["response"]
    assert not writes and not member.ops


@pytest.mark.asyncio
@pytest.mark.parametrize("serial", [SERIAL, SERIAL[-4:]])
async def test_collection_serial_requires_inventory_owner_and_imei(monkeypatch, serial):
    roster, inventory, _, member, _ = setup(monkeypatch, "울진")
    roster["AA6"] = inventory["D2"] = "123456789012345"

    async def find(http, token, suffix):
        assert suffix == serial
        return "울진", await sheets.inventory_table(http, token, "울진"), 2, SERIAL

    monkeypatch.setattr(sheets, "find_device", find)
    req = {
        **INPUT,
        "source": "kakao",
        "kakao_version": "1",
        "message": f"{serial}/사망/기기회수",
    }
    inventory["D2"] = "923456789012345"
    assert (await flow.run(req))["status"] == "blocked" and not member.ops
    inventory["D2"] = roster["AA6"]
    result = await flow.run(req)
    assert result["status"] == "completed", result["response"]
    assert result["collection_target"] == {"query": serial, "row": 6, "serial": SERIAL}


@pytest.mark.parametrize(
    "message",
    [
        "기기회수/사망/장기입원",
        "김천희/기기회수/사망/김가상",
        "기기회수/사망/2208/1234",
        "기기회수/사망/김천희/보류",
        "기기회수/사망/김영길",
        "사망/기기회수/전원연결",
    ],
)
def test_collection_rejects_conflicting_or_ambiguous_fields(message):
    with pytest.raises(ValueError):
        flow.parse_collection(message, kakao=True)


def test_street_qualifiers_must_agree():
    from workflows.ax768.collection_command import road_location

    query = road_location("경기 광명시 광명로927번길")
    assert sheets.collection_street_matches(
        query, "경기도 광명시 광명로927번길 15", "광명"
    )
    assert not sheets.collection_street_matches(
        query, "경기 광명시 광명로927번길길 15", "광명"
    )
    assert not sheets.collection_street_matches(
        query, "경기 수원시 광명로927번길 15", "광명"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "problem", [None, "duplicate", "address", "serial", "changed_name"]
)
async def test_collection_of_master_with_pending_status(monkeypatch, problem):
    roster, inventory, _, member, writes = setup(monkeypatch, "광명", cases=False)
    address = "경기 광명시 광명로927번길 6-10"
    roster.update(D4="김천희", G4=address)
    inventory["H2"] = "김천희"
    member.member.update(full_name="김천희_사망(회수예정)", address=address)

    async def search(name):
        assert name == "김천희"
        if problem == "duplicate":
            return [member.member, {**member.member, "id": 99, "full_name": "김천희"}]
        if problem == "changed_name":
            return [{**member.member, "full_name": "김천희_사망"}]
        return [member.member]

    monkeypatch.setattr(member, "search", search)
    if problem == "address":
        member.member["address"] = "경기 광명시 광명로927번길 6-11"
    if problem == "serial":
        member.member["devices"][0]["sn"] = "99999999"
    result = await flow.run(
        {
            "collection_version": "1",
            "message": f"기기회수/사망/김천희/{address}",
        }
    )
    if problem:
        assert result["status"] == "blocked"
        assert result["receipts"]["member"]["status"] == "blocked"
        assert writes == member.ops == []
    else:
        assert result["status"] == "completed", result["response"]
        assert all(r["verified"] for r in result["receipts"].values())
        assert member.member["full_name"] == "김천희_회수완료"
        assert "기기회수/사망/" in member.member["general_notes"]
        assert member.ops == ["uninstall", "unlink", "delete", "close"]


@pytest.mark.asyncio
async def test_empty_guardians_skip_all_guardian_calls_and_complete(monkeypatch):
    _, _, _, member, _ = setup(monkeypatch, "광명", cases=False)
    member.member.update(full_name=NAME + "_사망(회수예정)", guardians=[])

    async def unexpected(*args):
        pytest.fail("An empty guardian list must not trigger guardian operations")

    for method in (
        "search_guardians",
        "guardian",
        "unlink_guardian",
        "delete_guardian",
        "guardian_deleted",
    ):
        monkeypatch.setattr(member, method, unexpected)
    result = await flow.run(
        {"collection_version": "1", "message": f"기기회수/사망/{NAME}/{ADDRESS}"}
    )
    assert result["status"] == "completed", result["response"]
    assert all(r["verified"] for r in result["receipts"].values())
    assert member.ops == ["uninstall", "close"]
    assert member.member["full_name"] == NAME + "_회수완료"
    assert result["receipts"]["member"]["changes"] == [
        "기기 설치 해제 확인",
        "가입자명 및 일반 사항 저장 확인",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("guardians", [None, {}, [{"id": 7}, {"id": 8}]])
async def test_only_an_empty_list_skips_guardian_validation(monkeypatch, guardians):
    _, _, _, member, writes = setup(monkeypatch, "광명")
    member.member["guardians"] = guardians
    result = await flow.run(INPUT)
    assert result["status"] == "blocked"
    assert writes == member.ops == []


@pytest.mark.asyncio
async def test_new_guardian_after_empty_preflight_blocks_master_writes(monkeypatch):
    _, _, _, member, _ = setup(monkeypatch, "광명")
    member.member["guardians"] = []
    plan = await collection_member.prepare_member(
        member, "광명", {"name": NAME, "address": ADDRESS}, SERIAL, TODAY, SERIAL
    )
    member.member["guardians"] = [{"id": 7, "mobile": member.mobile}]
    with pytest.raises(ValueError):
        await collection_member.apply_member(member, plan, [], lambda: None)
    assert member.ops == []


@pytest.mark.asyncio
async def test_master_collection_name_and_general_note_follow_worksheet(monkeypatch):
    _, _, _, member, _ = setup(monkeypatch, "광명")
    member.member.update(full_name="김천희_사망(회수예정)", guardians=[])
    member.member["devices"][0]["sn"] = "00001164"
    plan = await collection_member.prepare_member(
        member,
        "광명",
        {"name": "김천희", "address": ADDRESS},
        "00001164",
        date(2026, 11, 12),
        "1164",
        reason="사망",
    )
    await collection_member.apply_member(member, plan, [], lambda: None)
    assert member.member["full_name"] == "김천희_회수완료"
    assert member.member["general_notes"] == (
        "26.11.12 [현지관리자 방문] 기기회수/사망/1164\n기존 메모\n"
    )
