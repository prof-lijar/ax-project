"""Information updates: identity, bounded writes and failure ordering."""

from copy import deepcopy
from datetime import date

import pytest
from ax_integrations.google_sheets import SheetsError

from workflows.ax768 import information_update as flow
from workflows.ax768.information_policy import (
    GuardianChange,
    InformationPlan,
    analyzed_kakao_plan,
    grounded_plan,
    kakao_plan,
    map_sheet_edits,
)
from workflows.ax768.information_sheets import (
    AS_LAYOUT,
    LAYOUTS,
    Table,
    matching_roster_rows,
    resolve_roster,
    roster_changes,
    select_as,
)


def plan(**kw):
    return (
        InformationPlan(
            name="김하늘",
            address="테스트길 10",
            current_phone="",
            birthday="380215",
            new_phone="",
            guardian=None,
            visit_date="",
            memo="",
            blocked_reason="",
            **kw,
        )
        if not kw
        else InformationPlan.model_validate({**plan().model_dump(), **kw})
    )


def person(row=6, phone="010-0000-1111", address="테스트길 10"):
    return {"row": row, "name": "김하늘", "address": address, "phone": phone}


def test_grounding_preserves_zero_and_separates_numbers():
    p = plan(
        birthday="030215", new_phone="010-0000-2222", current_phone="010-0000-1111"
    )
    assert (
        grounded_plan(
            p,
            "김하늘 테스트길 10 기존 010-0000-1111 새 010-0000-2222 생년월일030215로수정",
        ).birthday
        == "030215"
    )
    with pytest.raises(ValueError):
        grounded_plan(p, "김하늘 테스트길 10")
    with pytest.raises(ValueError):
        grounded_plan(
            plan(new_phone="010-0000-1111", current_phone="010-0000-1111"),
            "김하늘 테스트길 10 380215 010-0000-1111",
        )
    with pytest.raises(ValueError):
        plan(birthday="381332")


def test_master_birthday_uses_existing_century_and_recovers_partial_roster_write():
    assert flow.master_birthday("960626", "950626", "1995-06-26") == "1996-06-26"
    assert flow.master_birthday("960626", "960626", "1995-06-26") == "1996-06-26"
    assert flow.master_birthday("380215", "380214", "1938-02-14") == "1938-02-15"
    with pytest.raises(ValueError, match="다릅니다"):
        flow.master_birthday("960626", "940626", "1995-06-26")
    with pytest.raises(flow.MembersError, match="기존 생년월일"):
        flow.master_birthday("960626", "950626", None)


def test_master_gender_requires_compatible_roster_and_master_values():
    assert flow.master_gender("남", "여", "F") == "M"
    assert flow.master_gender("남", "남", "F") == "M"
    assert flow.master_gender("남", "남", "M") == "M"
    with pytest.raises(ValueError, match="기존 성별"):
        flow.master_gender("남", "여", "여자")
    with pytest.raises(ValueError, match="기존 성별이 다릅니다"):
        flow.master_gender("남", "", "F")


def test_master_phone_requires_compatible_contact_evidence():
    assert flow.master_phone("01012346260", "010-4800-6260", "01048006260") == "010-1234-6260"
    assert flow.master_phone("01012346260", "01012346260", "010-4800-6260") == "010-1234-6260"
    with pytest.raises(ValueError, match="다릅니다"):
        flow.master_phone("01012346260", "010-9999-6260", "010-4800-6260")
    with pytest.raises(ValueError, match="확인해 주세요"):
        flow.master_phone("01012346260", "010-4800-6260", None)


@pytest.mark.parametrize(
    ("region", "column"),
    [("울진", "P"), ("영덕", "P"), ("광명", "I")],
)
def test_non_mobile_contact_uses_home_phone_column(region, column):
    layout = LAYOUTS[region]
    before = before_roster(region)
    before[f"{column}6"] = ""
    changes = roster_changes(plan(birthday="", new_phone="0547306198"), layout, 6, before)
    assert changes == [(6, column, "0547306198", False)]


@pytest.mark.asyncio
async def test_subscriber_contact_label_selects_phone_field_without_model(monkeypatch):
    class NoModel:
        def __init__(self, *args, **kwargs):
            raise AssertionError("Known contact label must not call a model")

    monkeypatch.setattr("workflows.ax768.information_policy.OpenAICompatibleChatModel", NoModel)
    result = await analyzed_kakao_plan(
        "정보수정/가입자연락처/이은경/기양영양길 29/01012346260"
    )
    assert result.name == "이은경"
    assert result.address == "기양영양길 29"
    assert result.new_phone == "01012346260"
    assert roster_changes(
        result, LAYOUTS["울진"], 4015, {"O4015": "010-4800-6260"}
    ) == [(4015, "O", "01012346260", False)]
    guardian = await analyzed_kakao_plan(
        "정보수정/보호자연락처/이은경/기양영양길 29/01012346260"
    )
    assert guardian.guardian.mode == "contact"
    assert guardian.guardian.name == "이은경"


@pytest.mark.asyncio
async def test_unfamiliar_field_label_uses_bounded_classification(monkeypatch):
    from types import SimpleNamespace

    from ax_integrations.chat import OpenAICompatibleSettings

    monkeypatch.setattr(
        "workflows.ax768.information_policy.OpenAICompatibleSettings.from_env",
        lambda: OpenAICompatibleSettings(
            base_url="http://localhost:1", model="test", api_key="test"
        ),
    )

    class Model:
        def __init__(self, settings):
            assert settings.max_attempts == 1

        async def complete_structured(self, messages, **kwargs):
            assert '"label": "휴대폰번호"' in messages[-1]["content"]
            assert '"휴대전화"' in messages[-1]["content"]
            return SimpleNamespace(text='{"columns":["O"]}', finish_reason="stop")

        async def aclose(self):
            pass

    monkeypatch.setattr("workflows.ax768.information_policy.OpenAICompatibleChatModel", Model)
    plan = await analyzed_kakao_plan(
        "정보수정/휴대폰번호/이은경/기양영양길 29/01012346260",
        ["휴대전화", "생년월일"],
    )
    assert plan.sheet_edits[0].label == "휴대폰번호"
    assert await map_sheet_edits(plan.sheet_edits, {"O": "휴대전화"}) == ["O"]


@pytest.mark.asyncio
async def test_model_cannot_choose_a_column_outside_live_headers(monkeypatch):
    from types import SimpleNamespace

    from ax_integrations.chat import OpenAICompatibleSettings

    from workflows.ax768.information_policy import SheetEdit

    monkeypatch.setattr(
        "workflows.ax768.information_policy.OpenAICompatibleSettings.from_env",
        lambda: OpenAICompatibleSettings(
            base_url="http://localhost:1", model="test", api_key="test"
        ),
    )

    class Model:
        def __init__(self, settings):
            pass

        async def complete_structured(self, messages, **kwargs):
            return SimpleNamespace(text='{"columns":["ZZ"]}', finish_reason="stop")

        async def aclose(self):
            pass

    monkeypatch.setattr("workflows.ax768.information_policy.OpenAICompatibleChatModel", Model)
    with pytest.raises(ValueError, match="대응하지 못했습니다"):
        await map_sheet_edits(
            [SheetEdit(label="휴대폰번호", value="01012346260")],
            {"O": "휴대전화"},
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    [
        "정보수정/이은경/기양영양길 29/가입자연락처/01012346260/생년월일/96.06.26/성별/남성",
        "정보수정/이은경/기양영양길 29\n가입자 연락처: 01012346260\n생년월일: 96.06.26\n성별: 남성",
    ],
)
async def test_long_information_request_maps_each_field(message):
    plan = await analyzed_kakao_plan(message, ["휴대전화", "생년월일", "성별"])
    assert (plan.new_phone, plan.birthday, plan.new_gender) == (
        "01012346260", "960626", "남"
    )
    changes = roster_changes(
        plan,
        LAYOUTS["울진"],
        4015,
        {"O4015": "010-4800-6260", "E4015": "950626", "F4015": "여"},
    )
    assert {(col, value) for _, col, value, _ in changes} == {
        ("O", "01012346260"), ("E", "960626"), ("F", "남")
    }


@pytest.mark.asyncio
async def test_long_information_request_rejects_duplicate_field():
    with pytest.raises(ValueError, match="여러 번"):
        await analyzed_kakao_plan(
            "정보수정/이은경/기양영양길 29/연락처/01012346260/가입자연락처/01012346261"
        )


@pytest.mark.asyncio
async def test_header_mapped_extra_column_is_written_and_verified(monkeypatch):
    log = []
    roster = FakeTable(LAYOUTS["영덕"], [person()], before_roster(), log)
    cases = FakeTable(AS_LAYOUT, [], {}, log)
    roster.values["P6"] = "기존값"

    async def find(http, plan):
        return "영덕", roster, cases, person(), []

    async def headers(table):
        return {"P": "비상연락처"}

    monkeypatch.setattr(flow, "find_roster", find)
    monkeypatch.setattr(flow, "roster_header_columns", headers)
    command = "정보수정/김하늘/테스트길 10/비상연락처/01012346260"
    plan = await analyzed_kakao_plan(command)
    result = await flow.roster_step(
        {
            "source": "kakao",
            "kakao_version": "1",
            "information_version": "2",
            "message": command,
            "plan": plan.model_dump(),
            "receipts": {s: flow.receipt() for s in flow.STAGES},
        }
    )
    assert result["receipts"]["roster"]["verified"]
    assert roster.values["P6"] == "01012346260"
    assert "비상연락처" in result["context"]["note"]


@pytest.mark.asyncio
async def test_header_mapped_formula_column_blocks_before_write(monkeypatch):
    log = []
    roster = FakeTable(LAYOUTS["영덕"], [person()], before_roster(), log)
    roster.values["P6"] = "=O6"
    cases = FakeTable(AS_LAYOUT, [], {}, log)

    async def find(http, plan):
        return "영덕", roster, cases, person(), []

    async def headers(table):
        return {"P": "비상연락처"}

    monkeypatch.setattr(flow, "find_roster", find)
    monkeypatch.setattr(flow, "roster_header_columns", headers)
    command = "정보수정/김하늘/테스트길 10/비상연락처/01012346260"
    result = await flow.roster_step(
        {
            "source": "kakao",
            "kakao_version": "1",
            "information_version": "2",
            "message": command,
            "plan": (await analyzed_kakao_plan(command)).model_dump(),
            "receipts": {s: flow.receipt() for s in flow.STAGES},
        }
    )
    assert result["receipts"]["roster"]["status"] == "blocked"
    assert not log


@pytest.mark.asyncio
async def test_header_mapped_numeric_column_preserves_number_type(monkeypatch):
    log = []
    roster = FakeTable(LAYOUTS["영덕"], [person()], before_roster(), log)
    roster.values["P6"] = 3
    cases = FakeTable(AS_LAYOUT, [], {}, log)

    async def find(http, plan):
        return "영덕", roster, cases, person(), []

    async def headers(table):
        return {"P": "점검횟수"}

    monkeypatch.setattr(flow, "find_roster", find)
    monkeypatch.setattr(flow, "roster_header_columns", headers)
    command = "정보수정/김하늘/테스트길 10/점검횟수/4"
    result = await flow.roster_step(
        {
            "source": "kakao",
            "kakao_version": "1",
            "information_version": "2",
            "message": command,
            "plan": (await analyzed_kakao_plan(command)).model_dump(),
            "receipts": {s: flow.receipt() for s in flow.STAGES},
        }
    )
    assert result["receipts"]["roster"]["verified"]
    assert roster.values["P6"] == 4
    assert type(roster.values["P6"]) is int


@pytest.mark.asyncio
async def test_roster_header_columns_uses_live_group_and_detail_rows():
    class HeaderTable:
        width = 3

        async def read(self, ranges):
            assert ranges == ["A3:C4"]
            return [[ ["가입자", "보호자1", ""], ["이름", "성명", "연락처"] ]]

    assert await flow.roster_header_columns(HeaderTable()) == {
        "A": "가입자 이름",
        "B": "보호자1 성명",
        "C": "보호자1 연락처",
    }


@pytest.mark.asyncio
async def test_multiple_fields_reach_roster_and_master_in_one_plan(monkeypatch):
    log = []
    roster = FakeTable(LAYOUTS["영덕"], [person()], before_roster(), log)
    roster.values.update(F3="성별", F6="여")
    cases = FakeTable(AS_LAYOUT, [], {}, log)
    member = FakeMember(log)

    async def find(http, plan):
        return "영덕", roster, cases, person(), []

    async def resolve(rows, selected, region):
        return flow.identity(rows[0]), None

    monkeypatch.setattr(flow, "find_roster", find)
    monkeypatch.setattr(flow, "resolve_information_member", resolve)
    monkeypatch.setattr(flow.AnsimkMembersClient, "from_env", lambda http: member)
    monkeypatch.setattr(flow, "korea_today", lambda: date(2026, 12, 1))
    command = (
        "정보수정/김하늘/테스트길 10/가입자연락처/01000002222/"
        "생년월일/38.02.15/성별/남성"
    )
    plan = await analyzed_kakao_plan(command)
    state = {
        "source": "kakao",
        "kakao_version": "1",
        "information_version": "2",
        "message": command,
        "plan": plan.model_dump(),
        "region": "영덕",
        "receipts": {s: flow.receipt() for s in flow.STAGES},
    }
    roster_result = await flow.roster_step(state)
    assert roster_result["receipts"]["roster"]["verified"]
    assert (roster.values["O6"], roster.values["E6"], roster.values["F6"]) == (
        "01000002222", "380215", "남"
    )
    member_result = await flow.member_step({**state, **roster_result})
    assert member_result["status"] == "completed"
    assert member_result["receipts"]["member_note"]["verified"]
    assert (member.row["mobile"], member.row["birth_date"], member.row["gender"]) == (
        "010-0000-2222", "1938-02-15", "M"
    )
    assert [event for event, _ in log] == ["roster", "member"]


@pytest.mark.asyncio
async def test_member_step_updates_master_contact_after_roster_already_changed(
    monkeypatch,
):
    log = []
    member = FakeMember(log)

    async def resolve(rows, selected, region):
        return flow.identity(rows[0]), None

    monkeypatch.setattr(flow, "resolve_information_member", resolve)
    monkeypatch.setattr(flow.AnsimkMembersClient, "from_env", lambda http: member)
    command = "정보수정/가입자연락처/김하늘/테스트길 10/01000002222"
    result = await flow.member_step(
        {
            "source": "kakao",
            "kakao_version": "1",
            "information_version": "2",
            "message": command,
            "plan": (await analyzed_kakao_plan(command)).model_dump(),
            "region": "영덕",
            "receipts": {s: flow.receipt() for s in flow.STAGES},
            "context": {
                "selected": person(),
                "roster_old_phone": "01000002222",
                "note": "2026-12-01 [현지관리자 방문] 정보확인/가입자 전화번호 수정",
                "guardian_added_to_roster": False,
            },
        }
    )
    assert result["status"] == "completed"
    assert member.row["mobile"] == "010-0000-2222"
    assert result["receipts"]["member_note"]["verified"]
    assert log[0][1]["mobile"] == "010-0000-2222"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode, command, expected", [
    ("contact", "정보수정/보호자연락처/이수경/테스트길 10/01033334444", "010-3333-4444"),
    ("relation", "보호자관계수정/이수경/테스트길 10/딸", "딸"),
])
async def test_member_step_verifies_guardian_scenario_write(monkeypatch, mode, command, expected):
    log = []
    member = FakeMember(log)
    guardian = {"id": 91, "full_name": "이수경", "mobile": "010-1111-2222",
                "wards": [{"id": 12, "relation": "언니"}]}

    async def resolve(rows, selected, region):
        return flow.identity(rows[0]), None

    async def read_guardian(id):
        return deepcopy(guardian)

    async def update_mobile(id, mobile):
        guardian["mobile"] = mobile

    async def update_relation(id, ward, relation):
        guardian["wards"][0]["relation"] = relation

    member.guardian = read_guardian
    member.update_guardian_mobile = update_mobile
    member.link_guardian = update_relation
    monkeypatch.setattr(flow, "resolve_information_member", resolve)
    monkeypatch.setattr(flow.AnsimkMembersClient, "from_env", lambda http: member)
    state = {
        "source": "kakao", "kakao_version": "1", "information_version": "2",
        "message": command, "plan": (await analyzed_kakao_plan(command)).model_dump(),
        "region": "영덕", "receipts": {s: flow.receipt() for s in flow.STAGES},
        "context": {"selected": person(), "note": "2026-12-01 정보수정 보호자",
                    "guardian_target": {"member_id": 12, "guardian_id": 91,
                                        "old_phone": "010-1111-2222", "old_relation": "언니"}},
    }
    result = await flow.member_step(state)
    assert result["status"] == "completed", result["response"]
    assert result["receipts"]["member_note"]["verified"]
    if mode == "contact":
        assert guardian["mobile"] == expected
        assert result["sms"]["recipients"] == ["01033334444"]
    else:
        assert guardian["wards"][0]["relation"] == expected
        assert not result.get("sms", {}).get("should_send")


@pytest.mark.asyncio
async def test_guardian_inventory_updates_only_matching_subscriber_and_guardian(monkeypatch):
    from types import SimpleNamespace

    values = {"H2": "김하늘", "I2": "이수경", "K2": "010-1111-2222",
              "H3": "김하늘", "I3": "다른보호", "K3": "010-7777-8888"}
    writes = []

    class Inventory:
        async def matching_rows(self, column, matches):
            assert column == "H"
            return [row for row in (2, 3) if matches(values[f"H{row}"])]

        async def cells(self, addresses, render="FORMULA"):
            return {address: values[address] for address in addresses}

        async def write(self, before, changes):
            writes.extend(changes)
            values.update({f"{col}{row}": value for row, col, value, _ in changes})

    async def table(*args):
        return Inventory()

    monkeypatch.setattr(flow, "inventory_table", table)
    monkeypatch.setattr(flow, "person_sheets_client", lambda http: SimpleNamespace(token_provider=None))
    targets = await flow.guardian_inventory_targets(
        None, "영덕", person(), "이수경", "010-1111-2222", "01033334444"
    )
    assert list(targets) == [2]
    command = "정보수정/보호자연락처/이수경/테스트길 10/01033334444"
    result = await flow.inventory_step({
        "source": "kakao", "kakao_version": "1", "message": command,
        "plan": (await analyzed_kakao_plan(command)).model_dump(),
        "region": "영덕", "context": {"inventory_before": targets},
        "receipts": {s: flow.receipt() for s in flow.STAGES},
    })
    assert result["receipts"]["inventory"]["verified"]
    assert writes == [(2, "K", "01033334444", False)]
    assert values["K3"] == "010-7777-8888"


@pytest.mark.asyncio
async def test_header_mapped_guardian_contact_uses_cross_system_path(monkeypatch):
    log = []
    roster = FakeTable(LAYOUTS["영덕"], [person()], before_roster(), log)
    roster.values.update(T6="이수경", U6="010-1111-2222", V6="언니")
    cases = FakeTable(AS_LAYOUT, [], {}, log)

    async def find(http, plan):
        return "영덕", roster, cases, person(), []

    async def headers(table):
        return {"U": "보호자2 연락처"}

    async def target(http, selected, region, change, old_phone, old_relation):
        assert (change.name, old_phone, old_relation) == (
            "이수경", "010-1111-2222", "언니"
        )
        return {"member_id": 12, "guardian_id": 91,
                "old_phone": old_phone, "old_relation": old_relation}

    async def inventory(http, region, selected, name, old_phone, new_phone):
        assert (name, new_phone) == ("이수경", "01033334444")
        return {}

    monkeypatch.setattr(flow, "find_roster", find)
    monkeypatch.setattr(flow, "roster_header_columns", headers)
    monkeypatch.setattr(flow, "guardian_master_target", target)
    monkeypatch.setattr(flow, "guardian_inventory_targets", inventory)
    command = "정보수정/김하늘/테스트길 10/보호자2 연락처/01033334444"
    result = await flow.roster_step({
        "source": "kakao", "kakao_version": "1", "information_version": "2",
        "message": command, "plan": (await analyzed_kakao_plan(command)).model_dump(),
        "receipts": {s: flow.receipt() for s in flow.STAGES},
    })
    assert result["receipts"]["roster"]["verified"], result.get("response", "")
    assert result["plan"]["guardian"]["mode"] == "contact"
    assert roster.values["U6"] == "01033334444"


@pytest.mark.asyncio
async def test_guardian_lookup_requires_one_address_and_slot_match(monkeypatch):
    log = []
    roster = FakeTable(LAYOUTS["영덕"], [], before_roster(), log)
    roster.values.update(T6="이수경", U6="010-1111-2222", V6="언니")
    cases = FakeTable(AS_LAYOUT, [], {}, log)

    async def matching_rows(column, matches):
        return [6] if matches(str(roster.values.get(f"{column}6", ""))) else []

    roster.matching_rows = matching_rows
    empty = {region: FakeTable(LAYOUTS[region], [], {}, log)
             for region in ("울진", "광명")}
    async def no_matches(column, matches):
        return []
    for table in empty.values():
        table.matching_rows = no_matches
    monkeypatch.setattr(flow, "tables", lambda http, region: (
        roster if region == "영덕" else empty[region], cases))
    command = "정보수정/보호자연락처/이수경/테스트길 10/01033334444"
    plan = await analyzed_kakao_plan(command)
    region, _, _, selected, _ = await flow.find_roster(None, plan)
    assert region == "영덕"
    assert selected["guardian_slot"] == LAYOUTS["영덕"].guardians[1]
    roster.values["Q6"] = "이수경"
    with pytest.raises(ValueError, match="여러 칸"):
        await flow.find_roster(None, plan)


@pytest.mark.asyncio
async def test_guardian_master_preflight_requires_existing_subscriber_link(monkeypatch):
    member = FakeMember([])
    guardian = {"id": 91, "full_name": "이수경", "mobile": "010-1111-2222",
                "wards": [{"id": 12, "relation": "언니"}]}

    async def resolve(rows, selected, region):
        return flow.identity(rows[0]), None

    async def search_guardians(name):
        return [deepcopy(guardian)]

    async def read_guardian(id):
        return deepcopy(guardian)

    member.search_guardians = search_guardians
    member.guardian = read_guardian
    monkeypatch.setattr(flow, "resolve_information_member", resolve)
    monkeypatch.setattr(flow.AnsimkMembersClient, "from_env", lambda http: member)
    change = GuardianChange(mode="contact", current_phone="", name="이수경",
                            phone="01033334444", relationship="")
    result = await flow.guardian_master_target(
        None, person(), "영덕", change, "010-1111-2222", "언니"
    )
    assert result["guardian_id"] == 91
    guardian["wards"] = [{"id": 13, "relation": "언니"}]
    with pytest.raises(ValueError, match="연결된 보호자"):
        await flow.guardian_master_target(
            None, person(), "영덕", change, "010-1111-2222", "언니"
        )


@pytest.mark.asyncio
async def test_member_step_updates_master_name_and_address(monkeypatch):
    log = []
    member = FakeMember(log)

    async def resolve(rows, selected, region):
        return flow.identity(rows[0]), None

    monkeypatch.setattr(flow, "resolve_information_member", resolve)
    monkeypatch.setattr(flow.AnsimkMembersClient, "from_env", lambda http: member)
    command = "정보수정/김하늘/테스트길 10/이름/김바다/주소/가상로 20"
    plan = await analyzed_kakao_plan(command)
    result = await flow.member_step(
        {
            "source": "kakao",
            "kakao_version": "1",
            "information_version": "2",
            "message": command,
            "plan": plan.model_dump(),
            "region": "영덕",
            "receipts": {s: flow.receipt() for s in flow.STAGES},
            "context": {
                "selected": person(),
                "roster_after": {"C6": "김바다"},
                "note": "2026-12-01 [현지관리자 방문] 정보확인/이름·주소 수정",
                "guardian_added_to_roster": False,
            },
        }
    )
    assert result["status"] == "completed"
    assert member.row["full_name"] == "김바다"
    assert member.row["address"] == "가상로 20"
    assert result["receipts"]["member_note"]["verified"]


@pytest.mark.asyncio
async def test_member_step_updates_master_birthday_and_note_after_roster_already_changed(
    monkeypatch,
):
    log = []
    member = FakeMember(log)
    member.row["birth_date"] = "1995-06-26"

    async def resolve(rows, selected, region):
        return flow.identity(rows[0]), None

    monkeypatch.setattr(flow, "resolve_information_member", resolve)
    monkeypatch.setattr(flow.AnsimkMembersClient, "from_env", lambda http: member)
    state = {
        "source": "kakao",
        "kakao_version": "1",
        "information_version": "2",
        "message": "정보수정/생년월일/김하늘/테스트길 10/96.06.26",
        "plan": kakao_plan("정보수정/생년월일/김하늘/테스트길 10/96.06.26").model_dump(),
        "region": "영덕",
        "receipts": {s: flow.receipt() for s in flow.STAGES},
        "context": {
            "selected": person(),
            "roster_old_birthday": "960626",
            "note": "2026-11-27 [현지관리자 방문] 정보확인/생년월일 960626로 수정",
            "guardian_added_to_roster": False,
        },
    }
    result = await flow.member_step(state)
    assert result["status"] == "completed"
    assert member.row["birth_date"] == "1996-06-26"
    assert result["receipts"]["member_note"]["verified"]
    assert len(log) == 1
    assert log[0][1] == {
        "birth_date": "1996-06-26",
        "general_notes": member.row["general_notes"],
    }


@pytest.mark.asyncio
async def test_member_step_updates_master_gender_after_roster_already_changed(
    monkeypatch,
):
    log = []
    member = FakeMember(log)

    async def resolve(rows, selected, region):
        return flow.identity(rows[0]), None

    monkeypatch.setattr(flow, "resolve_information_member", resolve)
    monkeypatch.setattr(flow.AnsimkMembersClient, "from_env", lambda http: member)
    command = "정보수정/성별/김하늘/테스트길 10/남성"
    state = {
        "source": "kakao",
        "kakao_version": "1",
        "information_version": "2",
        "message": command,
        "plan": kakao_plan(command).model_dump(),
        "region": "영덕",
        "receipts": {s: flow.receipt() for s in flow.STAGES},
        "context": {
            "selected": person(),
            "roster_old_gender": "남",
            "note": "2026-11-27 [현지관리자 방문] 정보확인/성별 남로 수정",
            "guardian_added_to_roster": False,
        },
    }
    result = await flow.member_step(state)
    assert result["status"] == "completed"
    assert member.row["gender"] == "M"
    assert result["receipts"]["member_note"]["verified"]
    assert log[0][1] == {"gender": "M", "general_notes": member.row["general_notes"]}


@pytest.mark.asyncio
async def test_member_gender_readback_failure_is_unknown(monkeypatch):
    log = []
    member = FakeMember(log)

    async def resolve(rows, selected, region):
        return flow.identity(rows[0]), None

    async def ignored_gender(id, fields):
        log.append(("member", fields))
        member.row["general_notes"] = fields["general_notes"]

    member.update_member_fields = ignored_gender
    monkeypatch.setattr(flow, "resolve_information_member", resolve)
    monkeypatch.setattr(flow.AnsimkMembersClient, "from_env", lambda http: member)
    command = "정보수정/성별/김하늘/테스트길 10/남성"
    result = await flow.member_step(
        {
            "source": "kakao",
            "kakao_version": "1",
            "information_version": "2",
            "message": command,
            "plan": kakao_plan(command).model_dump(),
            "region": "영덕",
            "receipts": {s: flow.receipt() for s in flow.STAGES},
            "context": {
                "selected": person(),
                "roster_old_gender": "여",
                "note": "2026-11-27 [현지관리자 방문] 정보확인/성별 남로 수정",
                "guardian_added_to_roster": False,
            },
        }
    )
    assert result["status"] == "failed"
    assert result["receipts"]["member_note"]["status"] == "unknown"
    assert member.row["gender"] == "F"


@pytest.mark.asyncio
async def test_roster_ambiguity_never_updates_all_and_as_fallback_disambiguates():
    p = plan(address="")
    a, b = person(), person(7, "010-0000-2222", "다른길 5")
    with pytest.raises(ValueError):
        await resolve_roster(p, [a, b], [])
    assert await resolve_roster(p, [a, b], [person(10)]) == a
    with pytest.raises(ValueError):
        await resolve_roster(p, [a, a], [person(10)])
    # Even if the AS matches, an explicit conflicting current number cannot be ignored.
    with pytest.raises(ValueError):
        p = plan(current_phone="010-0000-9999")
        await resolve_roster(p, await matching_roster_rows(p, [a]), [person(10)])


@pytest.mark.asyncio
async def test_as_same_name_and_current_phone_all_rows_only():
    a = person()
    rows = [person(8), person(9), person(10, "010-0000-3333")]
    assert [r["row"] for r in await select_as(rows, a)] == [8, 9]
    assert await select_as([], a) == []
    with pytest.raises(ValueError):
        await select_as([person(8, ""), person(9, "")], a)
    with pytest.raises(ValueError):
        await select_as([person(8, "010-0000-3333")], a)


def before_roster(region="영덕"):
    l = LAYOUTS[region]
    cols = [l.name, l.address, l.phone, l.birthday] + [
        c for slot in l.guardians for c in slot
    ]
    values = {c + "6": "" for c in cols}
    values.update(
        {
            l.name + "6": "김하늘",
            l.address + "6": "테스트길 10",
            l.phone + "6": "010-0000-1111",
            l.birthday + "6": "380214",
        }
    )
    return values


def test_guardian_add_preserves_existing_and_uses_empty_slot():
    l = LAYOUTS["영덕"]
    before = before_roster()
    before.update(Q6="기존보호자", R6="010-0000-5555", S6="아들")
    p = plan(
        guardian=GuardianChange(
            mode="add",
            current_phone="",
            name="",
            relationship="며느님",
            phone="010-0000-6666",
        )
    )
    changes = roster_changes(p, l, 6, before)
    assert (6, "U", "010-0000-6666", False) in changes
    assert (6, "V", "며느님", False) in changes
    assert not any(c in {"Q", "R", "S"} for _, c, _, _ in changes)
    before.update(U6="010-0000-6666", V6="며느님")
    assert roster_changes(p, l, 6, before) == [(6, "E", "380215", False)]
    before.update(U6="010-0000-7777")
    assert roster_changes(p, l, 6, before) == [(6, "E", "380215", False)]


@pytest.mark.asyncio
async def test_scenario_guardian_commands_keep_address_and_target_person():
    contact = await analyzed_kakao_plan(
        "정보수정/보호자연락처/이수경/헌릉로8길58/01048006266"
    )
    relation = await analyzed_kakao_plan(
        "보호자관계수정/이수경/헌릉로8길58/딸"
    )
    added = await analyzed_kakao_plan(
        "보호자 추가/이은경/헌릉로8길58/이수경/01012345678/언니"
    )
    prefixed_add = await analyzed_kakao_plan(
        "정보수정/보호자추가/이은경/헌릉로8길58/이수경/01012345678/언니"
    )
    assert (contact.name, contact.address, contact.guardian.mode) == (
        "이수경", "헌릉로8길58", "contact"
    )
    assert (relation.name, relation.guardian.relationship) == ("이수경", "딸")
    assert (added.name, added.address, added.guardian.name) == (
        "이은경", "헌릉로8길58", "이수경"
    )
    assert prefixed_add == added


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field", "value", "attribute", "expected"),
    [
        ("가입자연락처", "01012346260", "new_phone", "01012346260"),
        ("생년월일", "96.06.26", "birthday", "960626"),
        ("이름", "이수경", "new_name", "이수경"),
        ("성별", "남성", "new_gender", "남"),
        ("주소", "헌릉로8길58", "new_address", "헌릉로8길58"),
    ],
)
async def test_field_first_information_commands_keep_existing_address(
    field, value, attribute, expected
):
    plan = await analyzed_kakao_plan(
        f"정보수정/{field}/이은경/기양영양길 29/{value}"
    )
    assert plan.name == "이은경" and plan.address == "기양영양길 29"
    assert getattr(plan, attribute) == expected


@pytest.mark.asyncio
async def test_reported_address_command_reaches_roster_planning():
    state = await flow.plan_step({
        "source": "kakao", "kakao_version": "1", "information_version": "2",
        "message": "정보수정/주소/이은경/기양영양길 29/헌릉로8길58",
    })
    assert state["status"] == "running"
    assert state["plan"]["name"] == "이은경"
    assert state["plan"]["address"] == "기양영양길 29"
    assert state["plan"]["new_address"] == "헌릉로8길58"
    assert all(value["status"] == "skipped" for value in state["receipts"].values())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    [
        "정보수정/주소/이은경/기양영양길 29/주소아님",
        "정보수정/보호자추가/이은경/기양영양길 29/이수경/잘못된번호/언니",
        "정보수정/보호자추가/이은경/주소아님/이수경/01012345678/언니",
    ],
)
async def test_field_first_information_commands_reject_bad_inputs(message):
    with pytest.raises(ValueError):
        await analyzed_kakao_plan(message)


@pytest.mark.parametrize("region", ["울진", "영덕", "광명"])
def test_guardian_contact_and_relationship_use_selected_slot(region):
    layout = LAYOUTS[region]
    slot = layout.guardians[-1] if region == "광명" else layout.guardians[1]
    before = before_roster(region)
    before.update({f"{slot[0]}6": "이수경", f"{slot[1]}6": "010-1111-2222",
                   f"{slot[2]}6": "언니"})
    common = {"name": "이수경", "address": "헌릉로8길58", "current_phone": "",
              "birthday": "", "new_phone": "", "visit_date": "", "memo": "",
              "blocked_reason": ""}
    from workflows.ax768.information_policy import KakaoInformationPlan
    contact = KakaoInformationPlan(**common, guardian=GuardianChange(
        mode="contact", current_phone="", name="이수경", phone="01033334444",
        relationship=""))
    relation = KakaoInformationPlan(**common, guardian=GuardianChange(
        mode="relation", current_phone="", name="이수경", phone="",
        relationship="딸"))
    assert roster_changes(contact, layout, 6, before, slot) == [
        (6, slot[1], "01033334444", False)
    ]
    assert roster_changes(relation, layout, 6, before, slot) == [
        (6, slot[2], "딸", False)
    ]
    with pytest.raises(ValueError, match="보호자 칸"):
        roster_changes(contact, layout, 6, before)


def test_guardian_replace_requires_existing_unique_phone():
    p = plan(
        guardian=GuardianChange(
            mode="replace",
            current_phone="010-0000-5555",
            name="새보호자",
            relationship="딸",
            phone="010-0000-6666",
        )
    )
    before = before_roster()
    before.update(R6="010-0000-5555", S6="아들")
    assert (6, "Q", "새보호자", False) in roster_changes(p, LAYOUTS["영덕"], 6, before)
    before["U6"] = "010-0000-5555"
    with pytest.raises(ValueError):
        roster_changes(p, LAYOUTS["영덕"], 6, before)
    before = before_roster()
    before["E6"] = "=D6"
    with pytest.raises(ValueError):
        roster_changes(plan(), LAYOUTS["영덕"], 6, before)


class FakeTable:
    def __init__(self, layout, rows, values, log, fail=False):
        self.layout, self.rows, self.values, self.log, self.fail = (
            layout,
            rows,
            values,
            log,
            fail,
        )

    async def initialize(self):
        pass

    async def check_headers(self):
        pass

    async def find(self, name, information_only=False, *, include_test_prefix=False):
        return deepcopy(self.rows)

    async def snapshot(self, row, cols):
        return {
            f"{c}{row}": self.values.get(f"{c}{row}", "") for c in dict.fromkeys(cols)
        }

    async def cells(self, addresses, render):
        return {a: self.values.get(a, "") for a in addresses}

    async def write(self, before, changes):
        assert await self.cells(list(before), "FORMULA") == before
        self.log.append(("AS" if self.layout == AS_LAYOUT else "roster", changes))
        self.values.update({f"{c}{r}": v for r, c, v, _ in changes})
        if self.fail:
            raise SheetsError("readback failed")


class FakeMember:
    def __init__(self, log, fail=False):
        self.log, self.fail = log, fail
        self.row = {
            "id": 12,
            "full_name": "김하늘",
            "address": "테스트길 10",
            "birth_date": "1938-02-14",
            "gender": "F",
            "mobile": "010-0000-1111",
            "general_notes": "2026-10-01 기존 메모",
        }

    async def login(self):
        pass

    async def search(self, name):
        return [deepcopy(self.row)]

    async def detail(self, id):
        return deepcopy(self.row)

    async def write_notes(self, id, notes):
        self.log.append(("member", notes))
        self.row["general_notes"] = notes
        if self.fail:
            raise flow.MembersError("dispatched timeout")

    async def update_member_fields(self, id, fields):
        self.log.append(("member", fields))
        self.row.update(fields)
        if self.fail:
            raise flow.MembersError("dispatched timeout")


def setup(
    monkeypatch,
    *,
    as_rows=None,
    fail_roster=False,
    fail_as=False,
    fail_member=False,
    p=None,
):
    log = []
    r = FakeTable(LAYOUTS["영덕"], [person()], before_roster(), log, fail_roster)
    rows = as_rows if as_rows is not None else [person(8), person(9)]
    av = {}
    for a in rows:
        n = a["row"]
        av.update(
            {
                f"{c}{n}": v
                for c, v in [
                    ("I", a["name"]),
                    ("H", a["address"]),
                    ("K", a["phone"]),
                    ("C", "정보확인"),
                    ("E", "영덕"),
                    ("S", "진행중"),
                    ("X", ""),
                    ("Y", ""),
                ]
            }
        )
    a = FakeTable(AS_LAYOUT, rows, av, log, fail_as)
    m = FakeMember(log, fail_member)

    async def prepare(message):
        return p or plan(new_phone="010-0000-2222")

    monkeypatch.setattr(flow, "prepare_plan", prepare)
    monkeypatch.setattr(
        flow,
        "tables",
        lambda http, region: (
            r if region == "영덕" else FakeTable(LAYOUTS[region], [], {}, log),
            a,
        ),
    )
    monkeypatch.setattr(flow.AnsimkMembersClient, "from_env", lambda http: m)
    monkeypatch.setattr(flow, "korea_today", lambda: date(2026, 11, 12))
    return log, r, a, m


@pytest.mark.asyncio
async def test_full_workflow_uses_old_phone_for_all_as_rows_and_appends_note(
    monkeypatch,
):
    log, r, a, m = setup(monkeypatch)
    result = await flow.graph.ainvoke({"information_version": "2", "message": "test"})
    assert result["status"] == "completed"
    assert [item[0] for item in log] == ["roster", "AS", "member"]
    assert r.values["O6"] == "010-0000-2222"
    for row in [8, 9]:
        assert a.values[f"Y{row}"] == "정보확인완료"
        assert a.values[f"S{row}"] == "처리완료"
        assert a.values[f"X{row}"] == (date(2026, 11, 12) - date(1899, 12, 30)).days
        assert a.values[f"K{row}"] == "010-0000-1111"
    assert m.row["general_notes"].startswith(
        "2026-10-01 기존 메모\n2026-11-12 [현지관리자 방문] 정보확인/생년월일 380215로 수정"
    )
    assert result["receipts"]["as_update"]["rows"] == [8, 9]


@pytest.mark.asyncio
async def test_missing_as_is_verified_skip_and_member_still_runs(monkeypatch):
    log, *_ = setup(monkeypatch, as_rows=[])
    result = await flow.graph.ainvoke({"information_version": "2", "message": "test"})
    assert result["status"] == "completed"
    assert [item[0] for item in log] == ["roster", "member"]
    assert result["receipts"]["as_update"]["status"] == "skipped"
    assert result["receipts"]["as_update"]["verified"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failed,stages",
    [
        ("roster", ["roster"]),
        ("as", ["roster", "AS"]),
        ("member", ["roster", "AS", "member"]),
    ],
)
async def test_uncertain_write_stops_dependent_stages_without_retry(
    monkeypatch, failed, stages
):
    log, *_ = setup(monkeypatch, **{f"fail_{failed}": True})
    result = await flow.graph.ainvoke({"information_version": "2", "message": "test"})
    assert result["status"] == "failed"
    assert [item[0] for item in log] == stages
    assert (
        result["receipts"][
            {"as": "as_update", "member": "member_note"}.get(failed, failed)
        ]["status"]
        == "unknown"
    )


@pytest.mark.asyncio
async def test_stale_version_never_reaches_tools(monkeypatch):
    log, *_ = setup(monkeypatch)
    result = await flow.graph.ainvoke({"information_version": "1", "message": "test"})
    assert result["status"] == "blocked" and log == []


@pytest.mark.asyncio
async def test_note_retry_deduplicates_and_preserves_previous_entries(monkeypatch):
    log, _r, _a, m = setup(monkeypatch, p=plan())
    value = {"information_version": "2", "message": "test"}
    assert (await flow.graph.ainvoke(value))["status"] == "completed"
    saved = m.row["general_notes"]
    log.clear()
    assert (await flow.graph.ainvoke(value))["status"] == "completed"
    assert log == [] and m.row["general_notes"] == saved


@pytest.mark.asyncio
async def test_table_write_checks_readback_and_exact_updatecells_mask():
    class Client:
        async def _request(self, method, suffix, **kw):
            if method == "POST":
                assert suffix == ":batchUpdate"
                cells = kw["json"]["requests"]
                assert len(cells) == 1
                assert cells[0]["updateCells"]["fields"] == "userEnteredValue"
                assert cells[0]["updateCells"]["rows"][0]["values"][0][
                    "userEnteredValue"
                ] == {"stringValue": "030215"}
                return {}
            return {"valueRanges": [{"values": [["김하늘"]]}, {"values": [["030215"]]}]}

    table = Table(Client(), 12, 6, LAYOUTS["영덕"])
    table.title = "'영덕'"
    await table.write({"C6": "김하늘", "E6": "380214"}, [(6, "E", "030215", False)])
    with pytest.raises(SheetsError):
        await table.write(
            {"C6": "다른사람", "E6": "380214"}, [(6, "E", "030215", False)]
        )


@pytest.mark.asyncio
async def test_table_write_preserves_numeric_cell_type():
    class Client:
        async def _request(self, method, suffix, **kw):
            if method == "POST":
                cell = kw["json"]["requests"][0]["updateCells"]
                assert cell["fields"] == "userEnteredValue"
                assert cell["rows"][0]["values"][0]["userEnteredValue"] == {
                    "numberValue": 4
                }
                return {}
            return {"valueRanges": [{"values": [["김하늘"]]}, {"values": [[4]]}]}

    table = Table(Client(), 12, 6, LAYOUTS["영덕"])
    table.title = "'영덕'"
    await table.write({"C6": "김하늘", "P6": 3}, [(6, "P", 4, False)])


@pytest.mark.asyncio
async def test_same_name_as_for_other_subscriber_is_skipped():
    assert await select_as([person(10, "010-0000-9999", "다른길 12")], person()) == []


@pytest.mark.asyncio
async def test_header_drift_blocks_before_any_mutation():
    class Client:
        async def _request(self, method, suffix, **kw):
            assert method == "GET"
            return {
                "valueRanges": [
                    {"values": [["changed"]]} for _ in kw["params"]["ranges"]
                ]
            }

    table = Table(Client(), 12, 6, LAYOUTS["영덕"])
    table.title = "'영덕'"
    with pytest.raises(SheetsError):
        await table.check_headers()


@pytest.mark.asyncio
async def test_snapshot_drift_stops_before_write(monkeypatch):
    log, r, _, _ = setup(monkeypatch)
    original = r.check_headers

    async def drift():
        await original()
        r.values["C6"] = "다른사람"

    r.check_headers = drift
    result = await flow.graph.ainvoke({"information_version": "2", "message": "test"})
    assert result["status"] == "blocked" and log == []


@pytest.mark.asyncio
async def test_member_ambiguity_keeps_sheet_receipts(monkeypatch):
    log, _, _, m = setup(monkeypatch)

    async def duplicate(name):
        return [m.row, {**m.row, "id": 13}]

    m.search = duplicate
    result = await flow.graph.ainvoke({"information_version": "2", "message": "test"})
    assert result["status"] == "blocked"
    assert [s[0] for s in log] == ["roster", "AS"]
    assert (
        result["receipts"]["roster"]["verified"]
        and result["receipts"]["as_update"]["verified"]
    )


@pytest.mark.asyncio
async def test_as_lookup_filters_issue_and_name_without_dropping_blank_region():
    class Client:
        async def _request(self, method, suffix, **kw):
            assert method == "GET"
            ranges = kw["params"]["ranges"]
            if ranges == ["'AS'!I7:I9"]:
                return {
                    "valueRanges": [{"values": [["김하늘"], ["김하늘"], ["다른사람"]]}]
                }
            assert ranges == [
                f"'AS'!{col}{row}" for row in [7, 8] for col in ["I", "H", "K", "C"]
            ]
            return {
                "valueRanges": [
                    {"values": [[value]]}
                    for value in [
                        "김하늘",
                        "테스트길 10",
                        "010-0000-1111",
                        "정보확인",
                        "김하늘",
                        "테스트길 10",
                        "010-0000-1111",
                        "기기전원 연결",
                    ]
                ]
            }

    table = Table(Client(), 12, 7, AS_LAYOUT)
    table.title = "'AS'"
    table.end = 9
    assert await table.find("김하늘", information_only=True) == [person(7)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "found_region, expected",
    [
        ("울진", ["울진"]),
        ("광명", ["울진", "광명"]),
        ("영덕", ["울진", "광명", "영덕"]),
    ],
)
async def test_sequential_rosters_stop_at_first_resolved_match(
    monkeypatch, found_region, expected
):
    visited = []
    cases = FakeTable(AS_LAYOUT, [], {}, [])

    def factory(http, region):
        visited.append(region)
        return FakeTable(
            LAYOUTS[region], [person()] if region == found_region else [], {}, []
        ), cases

    monkeypatch.setattr(flow, "tables", factory)
    region, _, _, selected, _ = await flow.find_roster(None, plan())
    assert region == found_region and selected == person()
    assert visited == expected


@pytest.mark.asyncio
async def test_no_match_checks_all_three_without_writes(monkeypatch):
    visited = []
    log = []

    def factory(http, region):
        visited.append(region)
        return FakeTable(
            LAYOUTS[region], [person(address="다른길 5")], {}, log
        ), FakeTable(AS_LAYOUT, [], {}, log)

    monkeypatch.setattr(flow, "tables", factory)
    with pytest.raises(ValueError, match="세 지역"):
        await flow.find_roster(None, plan())
    assert visited == ["울진", "광명", "영덕"] and log == []


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["ambiguous", "read_error"])
async def test_ambiguity_or_read_failure_does_not_skip_to_another_roster(
    monkeypatch, failure
):
    visited = []
    roster = FakeTable(LAYOUTS["울진"], [person(), person(7)], {}, [])
    if failure == "read_error":

        async def fail():
            raise SheetsError("read failed")

        roster.initialize = fail

    def factory(http, region):
        visited.append(region)
        return roster, FakeTable(AS_LAYOUT, [], {}, [])

    monkeypatch.setattr(flow, "tables", factory)
    with pytest.raises((ValueError, SheetsError)):
        await flow.find_roster(None, plan())
    assert visited == ["울진"]


@pytest.mark.asyncio
async def test_roster_read_error_identifies_sheet_and_cause(monkeypatch):
    log, roster, _, _ = setup(monkeypatch)

    async def fail():
        raise SheetsError("Google response exceeded the data limit; narrow the range")

    roster.initialize = fail
    result = await flow.graph.ainvoke({"information_version": "2", "message": "test"})
    assert result["status"] == "blocked" and log == []
    assert "영덕 명부" in result["response"] and "허용 크기" in result["response"]
    assert "보호자 빈 칸" not in result["response"]


def test_roster_error_does_not_expose_raw_validation_input():
    with pytest.raises(ValueError) as caught:
        plan(birthday="private-invalid-input")
    reason = flow.stage_failure_reason(caught.value, "가입자 조회")
    assert "private-invalid-input" not in reason
    assert "private-key" not in flow.stage_failure_reason(
        KeyError("private-key"), "가입자 조회"
    )


@pytest.mark.parametrize(
    "roster,master,region,expected",
    [
        ("영해면 대동로 1549", "영덕군 영해면 대동로 1549", "영덕", True),
        ("영해면 대동로 1549", "경상북도 영덕군 영해면 대동로 1549", "영덕", True),
        ("경북 영덕군 영해면 대동로 1549", "영해면 대동로 1549", "영덕", True),
        ("후포면 테스트길 10", "경북 울진군 후포면 테스트길 10", "울진", True),
        ("테스트로 10", "경기도 광명시 테스트로 10", "광명", True),
        ("영해면 대동로 1549", "울진군 영해면 대동로 1549", "영덕", False),
        (
            "영해면 대동로 1549",
            "강원특별자치도 영덕군 영해면 대동로 1549",
            "영덕",
            False,
        ),
        ("영해면 대동로 1549", "영덕군 영해면 대동로 15490", "영덕", False),
        ("영해면 대동로 1549", "영덕군 영해면 대동로 1549 101호", "영덕", False),
        ("영해면 대동로 1549", "영덕군길 영해면 대동로 1549", "영덕", False),
        ("", "영덕군", "영덕", False),
    ],
)
def test_member_address_only_normalizes_known_region_prefixes(
    roster, master, region, expected
):
    from workflows.ax768.member_address import member_address_matches

    assert member_address_matches(roster, master, region) is expected


@pytest.mark.asyncio
async def test_member_region_prefix_matches_and_preserves_full_master_identity(
    monkeypatch,
):
    log, _, _, m = setup(monkeypatch)
    m.row["address"] = "경상북도 영덕군 테스트길 10"
    result = await flow.graph.ainvoke({"information_version": "2", "message": "test"})
    assert result["status"] == "completed"
    assert m.row["address"] == "경상북도 영덕군 테스트길 10"
    assert m.row["general_notes"].startswith("2026-10-01 기존 메모\n")
    assert [s[0] for s in log] == ["roster", "AS", "member"]


@pytest.mark.asyncio
async def test_member_prefix_equivalent_duplicates_block(monkeypatch):
    log, _, _, m = setup(monkeypatch)

    async def duplicates(name):
        return [m.row, {**m.row, "id": 13, "address": "영덕군 테스트길 10"}]

    m.search = duplicates
    result = await flow.graph.ainvoke({"information_version": "2", "message": "test"})
    assert result["status"] == "blocked" and [s[0] for s in log] == ["roster", "AS"]
    assert "마스터페이지 대상자 확인" in result["response"]
    assert "한 명" in result["response"]


@pytest.mark.asyncio
async def test_member_login_failure_reports_cause_and_retains_sheet_success(
    monkeypatch,
):
    log, _, _, m = setup(monkeypatch)

    async def denied():
        raise flow.MembersRejected("가입자 관리 요청이 거부되었습니다 (HTTP 401).")

    m.login = denied
    result = await flow.graph.ainvoke({"information_version": "2", "message": "test"})
    assert result["status"] == "blocked" and [s[0] for s in log] == ["roster", "AS"]
    assert (
        "마스터페이지 로그인" in result["response"] and "HTTP 401" in result["response"]
    )
    assert (
        result["receipts"]["roster"]["verified"]
        and result["receipts"]["as_update"]["verified"]
    )


@pytest.mark.asyncio
async def test_member_address_drift_before_save_still_blocks(monkeypatch):
    log, _, _, m = setup(monkeypatch)
    m.row["address"] = "영덕군 테스트길 10"

    async def changed(member_id):
        return {**m.row, "address": "다른길 10"}

    m.detail = changed
    result = await flow.graph.ainvoke({"information_version": "2", "message": "test"})
    assert result["status"] == "blocked" and [s[0] for s in log] == ["roster", "AS"]
    assert "가입자 재확인" in result["response"] and "변경" in result["response"]


@pytest.mark.asyncio
async def test_conflicting_member_address_reports_candidate_without_phone_override():
    selected = {
        "name": "김하늘",
        "address": "축산면 테스트길 8-2",
        "phone": "010-0000-1111",
    }
    candidate = {
        "id": 12,
        "full_name": "김하늘",
        "address": "서울 강남구 다른길 15-5",
        "mobile": "010-0000-1111",
    }
    with pytest.raises(ValueError) as caught:
        await flow.resolve_information_member([candidate], selected, "영덕")
    assert "ID 12" in str(caught.value)
    assert selected["address"] in str(caught.value) and candidate["address"] in str(
        caught.value
    )
    assert "기록하지 않습니다" in str(caught.value)


@pytest.mark.parametrize(
    "candidates,expected",
    [
        ([], "동일 성함의 가입자를 찾지 못했습니다"),
        (
            [
                {"id": 12, "full_name": "김하늘", "address": "다른길 1"},
                {"id": 13, "full_name": "김하늘", "address": "다른길 2"},
            ],
            "2명 중 명부 주소",
        ),
    ],
)
@pytest.mark.asyncio
async def test_missing_and_unmatched_member_candidates_are_distinct(
    candidates, expected
):
    with pytest.raises(ValueError, match=expected):
        await flow.resolve_information_member(candidates, person(), "영덕")


@pytest.mark.asyncio
async def test_address_conflict_does_not_rewrite_notes_or_erase_sheet_success(
    monkeypatch,
):
    log, _, _, m = setup(monkeypatch)
    m.row["address"] = "서울 강남구 다른길 15-5"
    m.row["mobile"] = "010-0000-2222"
    original = m.row["general_notes"]
    result = await flow.graph.ainvoke({"information_version": "2", "message": "test"})
    assert (
        result["status"] == "blocked" and "주소가 명부와 다릅니다" in result["response"]
    )
    assert m.row["general_notes"] == original
    assert (
        result["receipts"]["roster"]["verified"]
        and result["receipts"]["as_update"]["verified"]
    )
    assert [s[0] for s in log] == ["roster", "AS"]


@pytest.fixture
def kakao(monkeypatch, tmp_path):
    monkeypatch.setenv("AX768_ANSIMK_SESSION_FILE", str(tmp_path / "session"))
    async def verified_fixture_address(address):
        return address, None

    monkeypatch.setattr(flow, "verify_new_address", verified_fixture_address)
    log, roster, _cases, member = setup(monkeypatch, as_rows=[])
    roster.values["F3"] = "성별"
    roster.values["F6"] = "여"
    member.row["mobile"] = person()["phone"]
    guardians = {}

    async def search_guardians(mobile):
        return [
            g
            for g in guardians.values()
            if flow.phone(g["mobile"]) == flow.phone(mobile)
        ]

    async def guardian(gid):
        return deepcopy(guardians[gid])

    async def create(name, mobile):
        log.append(("create", name))
        guardians[91] = {"id": 91, "full_name": name, "mobile": mobile, "wards": []}

    async def link(gid, mid, relation):
        log.append(("link", mid))
        guardians[gid]["wards"].append({"id": mid, "relation": relation})

    member.search_guardians = search_guardians
    member.guardian = guardian
    member.create_guardian = create
    member.link_guardian = link

    async def invoke(message):
        return await flow.graph.ainvoke(
            {
                "source": "kakao",
                "kakao_version": "1",
                "information_version": "2",
                "message": message,
            }
        )

    return invoke, log, roster, member, guardians


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("command", "cell", "value"),
    [
        ("정보수정/연락처/김하늘/테스트길 10/01000003333", "O6", "01000003333"),
        ("정보수정/김하늘/테스트길 10/01000003333", "O6", "01000003333"),
        ("정보수정/생년월일/김하늘/테스트길 10/96.06.26", "E6", "960626"),
        ("정보수정/이름/김하늘/테스트길 10/김바다", "C6", "김바다"),
        ("정보수정/성별/김하늘/테스트길 10/남성", "F6", "남"),
        ("정보수정/주소/김하늘/가상로8길60", "H6", "가상로8길60"),
        ("정보수정/주소/김하늘/테스트길 10/가상로8길60", "H6", "가상로8길60"),
        ("보호자 수정/테스트길 10/김하늘/김보호/01000005555/언니", "R6", "01000005555"),
    ],
)
async def test_kakao_information_command(kakao, command, cell, value):
    invoke, log, roster, member, _ = kakao
    roster.values.update(Q6="김보호", R6="01000004444", S6="딸")
    result = await invoke(command)
    assert result["status"] == "completed", result["response"]
    assert roster.values[cell] == value
    assert result["subscriber_name"] == result["addressee"] == "김하늘"
    assert all(value["verified"] for value in result["receipts"].values())
    assert [event for event, _ in log] == ["roster", "member"]
    assert not result["sms"]["should_send"]
    if cell == "O6":
        assert flow.phone(member.row["mobile"]) == flow.phone(value)


@pytest.mark.asyncio
async def test_verified_new_address_is_written_to_roster_and_master(kakao, monkeypatch):
    invoke, log, roster, member, _ = kakao

    async def verified(address):
        assert address == "현릉로8길58"
        return "서울 서초구 헌릉로8길 58", {
            "original": address,
            "corrected": "서울 서초구 헌릉로8길 58",
            "reason": "카카오맵 단일 검색 결과와 도로명 오타를 확인했습니다.",
        }

    monkeypatch.setattr(flow, "verify_new_address", verified)
    result = await invoke("정보수정/주소/김하늘/테스트길 10/현릉로8길58")
    assert result["status"] == "completed", result["response"]
    assert result["new_address_review"]["corrected"] == "서울 서초구 헌릉로8길 58"
    assert roster.values["H6"] == member.row["address"] == "서울 서초구 헌릉로8길 58"
    assert [event for event, _ in log] == ["roster", "member"]


@pytest.mark.asyncio
async def test_unverified_new_address_blocks_before_any_write(kakao, monkeypatch):
    invoke, log, roster, _, _ = kakao

    async def unverified(address):
        raise ValueError("새 주소를 카카오맵의 단일 도로명주소로 확인하지 못했습니다.")

    monkeypatch.setattr(flow, "verify_new_address", unverified)
    result = await invoke("정보수정/주소/김하늘/테스트길 10/현릉로8길58")
    assert result["status"] == "blocked"
    assert "새 주소 확인" in result["receipts"]["roster"]["reason"]
    assert roster.values["H6"] == "테스트길 10" and log == []


@pytest.mark.asyncio
async def test_kakao_guardian_add_checks_master_before_returning_guide(kakao):
    invoke, log, _, _, guardians = kakao
    command = "보호자 추가/테스트길 10/김하늘/김보호/010-0000-5555/언니"
    result = await invoke(command)
    assert result["status"] == "completed", result["response"]
    assert guardians[91]["wards"] == [{"id": 12, "relation": "언니"}]
    assert [event for event, _ in log] == ["roster", "create", "link", "member"]
    assert result["sms"]["recipients"] == ["01000005555"]
    assert "1111" in result["sms"]["text"] and "김○늘" in result["sms"]["text"]
    log.clear()
    replay = await invoke(command)
    assert (
        replay["status"] == "completed" and not replay["sms"]["should_send"] and not log
    )


@pytest.mark.asyncio
async def test_prefixed_guardian_add_uses_same_verified_steps_and_sms(kakao):
    invoke, log, _, _, guardians = kakao
    result = await invoke(
        "정보수정/보호자추가/김하늘/테스트길 10/김보호/010-0000-5555/언니"
    )
    assert result["status"] == "completed", result["response"]
    assert guardians[91]["wards"] == [{"id": 12, "relation": "언니"}]
    assert [event for event, _ in log] == ["roster", "create", "link", "member"]
    assert result["sms"]["recipients"] == ["01000005555"]


@pytest.mark.asyncio
async def test_kakao_unverified_guardian_link_withholds_sms(kakao):
    invoke, log, _, member, _ = kakao

    async def missing_link(*args):
        pass

    member.link_guardian = missing_link
    result = await invoke("보호자 추가/테스트길 10/김하늘/김보호/01000005555/언니")
    assert result["status"] == "failed" and not result["sms"]["should_send"]
    assert result["receipts"]["member_note"]["status"] == "unknown"
    assert "member" not in [event for event, _ in log]


@pytest.mark.asyncio
async def test_kakao_unqualified_address_change_rejects_same_name_in_two_regions(
    kakao, monkeypatch
):
    invoke, log, roster, _, _ = kakao
    cases = FakeTable(AS_LAYOUT, [], {}, log)
    monkeypatch.setattr(flow, "tables", lambda http, region: (roster, cases))
    result = await invoke("정보수정/주소/김하늘/가상길 35")
    assert result["status"] == "blocked" and not log


@pytest.mark.asyncio
async def test_kakao_guardian_modification_requires_one_matching_name(kakao):
    invoke, log, roster, _, _ = kakao
    roster.values.update(Q6="김보호", T6="김보호")
    result = await invoke("보호자 수정/테스트길 10/김하늘/김보호/01000005555/언니")
    assert result["status"] == "blocked" and not log


@pytest.mark.asyncio
async def test_roster_review_uses_current_old_building_and_model_selection(monkeypatch):
    request = await analyzed_kakao_plan("정보수정/주소/가상민/가상길 18/목적길 27")
    cases = FakeTable(AS_LAYOUT, [], {}, [])
    def tables(http, region):
        layout = LAYOUTS[region]
        table = FakeTable(layout, [], {
            f"{layout.name}8": "가상인", f"{layout.address}8": "실제도로 18",
            f"{layout.phone}8": "",
        }, [])
        async def scan(column, accepts):
            assert column == layout.address and not accepts("목적길 27")
            return [8] if region == "영덕" and accepts("실제도로 18") else []
        table.matching_rows = scan
        return table, cases
    async def review(name, address, candidates):
        assert (name, address) == ("가상민", "가상길 18")
        assert [(row["name"], row["address"]) for row in candidates] == [("가상인", "실제도로 18")]
        return candidates[0], "모델의 비교 근거"
    monkeypatch.setattr(flow, "tables", tables)
    monkeypatch.setattr(flow, "review_roster_identity", review)
    region, _, _, selected, _ = await flow.find_roster(None, request)
    assert (region, selected["row"], selected["name"]) == ("영덕", 8, "가상인")
    assert selected["roster_identity_review"]["reference_name"] == "가상민"
