"""All address-based workflow entry points use grounded road-typo review."""
# ruff: noqa: F811 -- imported pytest fixtures are injected by parameter name.

import json
from types import SimpleNamespace

import pytest
from ax_integrations import address_correction, address_review
from test_ax768_device_collection import INPUT, NAME, setup
from test_ax768_device_loss import REQUEST
from test_ax768_device_loss import scenario as loss_scenario
from test_ax768_device_replacement import INPUT as SWAP_INPUT
from test_ax768_device_replacement import setup as swap_setup
from test_ax768_information_update import kakao  # noqa: F401
from test_ax768_information_update import plan as information_plan
from test_ax768_information_update import setup as information_setup
from test_ax768_new_installation import (  # noqa: F401
    BODY,
    TEXT,
    TODAY,
    parcel_rows,
    scenario,
)

from workflows.ax768 import (
    collection_sheets,
    device_collection,
    device_loss,
    device_replacement,
    information_update,
    installation_confirmation,
    new_installation,
    new_installation_sheets,
)
from workflows.ax768.installation_consent import parse_consent

ORIGINAL = "현릉로8길58"
STORED = "헌릉로 8길58"


@pytest.fixture
def reviewer(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "http://model.invalid")
    monkeypatch.setenv("OPENAI_MODEL", "fixture")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    review = SimpleNamespace(calls=[], verdict="typo", after=None)

    async def ordinary(reference, candidates, region):
        return ["different"] * len(candidates)

    monkeypatch.setattr(address_review, "classify_addresses", ordinary)

    class Model:
        def __init__(self, settings):
            assert settings.max_attempts == 1

        async def complete_structured(self, messages, **kwargs):
            payload = json.loads(messages[1]["content"])
            review.calls.append(payload)
            if review.after:
                review.after()
            return SimpleNamespace(
                finish_reason="stop",
                text=json.dumps(
                    {
                        "decisions": [
                            {
                                "verdict": review.verdict,
                                "reason": "현/헌의 철자 차이이며 숫자는 같습니다.",
                            }
                            for _ in payload["candidates"]
                        ]
                    },
                    ensure_ascii=False,
                ),
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(address_correction, "OpenAICompatibleChatModel", Model)
    return review


@pytest.mark.asyncio
@pytest.mark.parametrize("region", collection_sheets.REGIONS)
@pytest.mark.parametrize(
    "workflow", ["loss", "collection", "confirmation", "replacement"]
)
async def test_regional_workflows_resolve_typo_and_use_stored_address(
    monkeypatch, tmp_path, reviewer, region, workflow
):
    cfg = collection_sheets.REGIONS[region]
    if workflow == "loss":
        roster, _inventory, member, writes = loss_scenario(
            monkeypatch, tmp_path, region
        )
        module, inputs = (
            device_loss,
            {**REQUEST, "message": f"기기분실/{NAME}/{ORIGINAL}"},
        )
    elif workflow == "replacement":
        roster, _inventory, cases, member, writes = swap_setup(monkeypatch, region)
        cases["H7"] = STORED
        module, inputs = (
            device_replacement,
            {**SWAP_INPUT, "message": f"기기교체/{NAME}/{ORIGINAL}/2197"},
        )
    else:
        roster, _inventory, _, member, writes = setup(monkeypatch, region, cases=False)
        if workflow == "collection":
            module, inputs = (
                device_collection,
                {**INPUT, "message": f"기기회수/철회요청/{NAME}/{ORIGINAL}"},
            )
        else:
            module, inputs = (
                installation_confirmation,
                {"confirmation_version": "1", "message": f"설치확인/{NAME}/{ORIGINAL}"},
            )
            monkeypatch.setattr(
                module, "auth_settings", device_collection.auth_settings
            )
    roster[f"{cfg.address}{cfg.start}"] = STORED
    member.member["address"] = STORED
    result = await module.graph.ainvoke(inputs)
    assert result["status"] == "completed", result
    assert result["address_correction"]["corrected"] == STORED
    assert result["message"] == inputs["message"]
    assert roster[f"{cfg.address}{cfg.start}"] == STORED
    assert reviewer.calls == [
        {"reference": ORIGINAL, "name": NAME, "candidates": [STORED], "region": None}
    ]
    if workflow == "confirmation":
        assert result["roster"]["address"] == STORED
        assert not writes and not member.ops
    else:
        assert all(r["verified"] for r in result["receipts"].values())


@pytest.mark.asyncio
@pytest.mark.parametrize("ordinary_verdict", ("match", "different", "uncertain"))
@pytest.mark.parametrize("address", ("헌릉로8길58", "현릉로8길58"))
async def test_reported_kakao_loss_typo_completes(
    monkeypatch, tmp_path, reviewer, ordinary_verdict, address
):
    roster, inventory, cases, member, _ = loss_scenario(
        monkeypatch, tmp_path, "울진", with_as=True
    )

    async def ordinary(reference, candidates, region):
        return [ordinary_verdict] * len(candidates)

    monkeypatch.setattr(address_review, "classify_addresses", ordinary)
    roster.update(C6="이은경", H6=STORED)
    inventory["H2"] = "이은경"
    cases.update(I7="이은경", H7=STORED, C7="기기회수")
    member.member.update(full_name="이은경", address=STORED)
    for _ in range(3):
        result = await device_loss.run(
            {
                **REQUEST,
                "source": "kakao",
                "kakao_version": "1",
                "message": f"기기분실/이은경/{address}",
            }
        )
        assert result["status"] == "completed", result
        if address == ORIGINAL:
            assert result["address_correction"]["corrected"] == STORED
        else:
            assert "address_correction" not in result
    assert cases["Y7"] == "회수불가-분실"
    assert member.member["full_name"] == "이은경_기기분실"
    assert member.ops == ["close"]


@pytest.mark.asyncio
async def test_exact_address_is_not_blocked_by_same_name_on_another_road(
    monkeypatch, tmp_path, reviewer
):
    roster, inventory, member, _ = loss_scenario(monkeypatch, tmp_path, "울진")
    roster.update(C6="이은경", H6=STORED, C7="이은경", H7="다른로8길58")
    inventory["H2"] = "이은경"
    member.member.update(
        full_name="이은경", address="서울 서초구 헌릉로8길 58 (서초더샵포레)"
    )

    async def uncertain(*args):
        return ["uncertain"]

    monkeypatch.setattr(address_review, "classify_addresses", uncertain)
    result = await device_loss.run(
        {**REQUEST, "message": "기기분실/이은경/헌릉로8길58"}
    )
    assert result["status"] == "completed", result
    assert reviewer.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "problem",
    [
        "duplicate",
        "different_road_candidates",
        "uncertain",
        "different",
        "changed",
        "number",
        "name",
    ],
)
async def test_typo_does_not_override_identity_gates(
    monkeypatch, tmp_path, reviewer, problem
):
    roster, _, member, writes = loss_scenario(monkeypatch, tmp_path, "울진")
    roster["H6"] = STORED
    member.member["address"] = STORED
    if problem in {"duplicate", "different_road_candidates"}:
        roster.update(C7=NAME, H7=STORED if problem == "duplicate" else "한릉로8길58")
    elif problem in {"uncertain", "different"}:
        reviewer.verdict = problem
    elif problem == "changed":
        reviewer.after = lambda: roster.update(H6="헌릉로8길59")
    elif problem == "number":
        roster["H6"] = "헌릉로8길59"
    elif problem == "name":
        roster["C6"] = "다른사람"
    result = await device_loss.run(
        {**REQUEST, "message": f"기기분실/{NAME}/{ORIGINAL}"}
    )
    assert result["status"] == "blocked", result
    assert not writes and not member.ops
    if problem in {"number", "name"}:
        assert reviewer.calls == []


@pytest.mark.asyncio
async def test_ordinary_match_precedes_typo_review_across_regions(
    monkeypatch, tmp_path, reviewer
):
    roster, _, _, _ = loss_scenario(monkeypatch, tmp_path, "영덕")
    roster["H6"] = ORIGINAL
    table_for = collection_sheets.table_for

    def with_earlier_lookalike(*args):
        table = table_for(*args)
        if table.gid == collection_sheets.REGIONS["울진"].roster_gid:
            table.values.update(C6=NAME, H6=STORED)
        return table

    monkeypatch.setattr(collection_sheets, "table_for", with_earlier_lookalike)
    matches = await collection_sheets.find_roster_matches(
        None,
        None,
        {"name": NAME, "address": ORIGINAL},
        device_loss.roster_address_matches,
    )
    assert [m.region for m in matches] == ["영덕"]
    assert reviewer.calls == []


@pytest.mark.asyncio
async def test_same_typo_candidate_in_multiple_regions_blocks(
    monkeypatch, tmp_path, reviewer
):
    roster, _, member, writes = loss_scenario(monkeypatch, tmp_path, "울진")
    roster["H6"] = STORED
    table_for = collection_sheets.table_for

    def duplicate(*args):
        table = table_for(*args)
        if table.gid == collection_sheets.REGIONS["영덕"].roster_gid:
            table.values.update(C6=NAME, H6=STORED)
        return table

    monkeypatch.setattr(collection_sheets, "table_for", duplicate)
    result = await device_loss.run(
        {**REQUEST, "message": f"기기분실/{NAME}/{ORIGINAL}"}
    )
    assert result["status"] == "blocked" and "여러 개" in result["response"]
    assert not writes and not member.ops


@pytest.mark.asyncio
async def test_workbench_information_uses_canonical_address(monkeypatch, reviewer):
    _, roster, _, member = information_setup(
        monkeypatch, as_rows=[], p=information_plan(address=ORIGINAL)
    )
    roster.rows[0]["address"] = STORED
    roster.values["H6"] = STORED
    member.row["address"] = STORED
    result = await information_update.graph.ainvoke(
        {"information_version": "2", "message": "fixture"}
    )
    assert result["status"] == "completed", result
    assert result["context"]["selected"]["address"] == STORED
    assert result["address_correction"]["corrected"] == STORED


@pytest.mark.asyncio
async def test_information_typo_does_not_override_current_phone(monkeypatch, reviewer):
    log, roster, _, member = information_setup(
        monkeypatch,
        as_rows=[],
        p=information_plan(address=ORIGINAL, current_phone="01000009999"),
    )
    roster.rows[0]["address"] = STORED
    roster.values["H6"] = STORED
    member.row["address"] = STORED
    result = await information_update.graph.ainvoke(
        {"information_version": "2", "message": "fixture"}
    )
    assert result["status"] == "blocked" and not log and not reviewer.calls


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "command",
    [
        f"정보수정/성별/김하늘/{ORIGINAL}/남성",
        f"보호자 추가/{ORIGINAL}/김하늘/김보호/010-0000-5555/언니",
        f"보호자 수정/{ORIGINAL}/김하늘/김보호/010-0000-5555/언니",
    ],
)
async def test_information_and_guardian_workflows_correct_identity_address(
    kakao,
    reviewer,
    command,
):
    invoke, _, roster, member, _ = kakao
    roster.rows[0]["address"] = STORED
    roster.values.update(H6=STORED, Q6="김보호", R6="01000004444", S6="딸")
    member.row["address"] = STORED
    result = await invoke(command)
    assert result["status"] == "completed", result
    assert result["context"]["selected"]["address"] == STORED
    assert result["address_correction"]["corrected"] == STORED
    assert roster.values["H6"] == STORED


@pytest.mark.asyncio
async def test_new_installation_uses_existing_roster_spelling_for_master(
    scenario,
    reviewer,
):
    master, books, _ = scenario
    form = parse_consent(TEXT, BODY["manager"], BODY["received_date"], TODAY)
    cfg = collection_sheets.REGIONS[form.region]
    await new_installation_sheets.plan_roster(
        None, None, form, "123456789012345", inventory_assigned=False
    )
    books[cfg.roster_gid].update(D4=form.name, G4=form.address)
    message = TEXT.replace("가상로", "가샹로")
    result = await new_installation.graph.ainvoke({**BODY, "message": message})
    assert result["status"] == "completed", result
    assert result["address_correction"]["corrected"] == form.address
    assert books[cfg.roster_gid]["G4"] == form.address
    assert "가상로" in master.ward["address"] and "가샹로" not in master.ward["address"]
    assert master.ward["detailed_address"] == form.detail


@pytest.mark.asyncio
async def test_standalone_member_note_uses_same_name_typo_candidate(
    monkeypatch, tmp_path, reviewer
):
    from test_ax768_member_note import MESSAGE, service

    from workflows.ax768.member_note import run_member_note

    _, writes = service(monkeypatch, tmp_path, "saved", initial_address=STORED)
    result = await run_member_note(MESSAGE + "\n주소: " + ORIGINAL)
    assert result["status"] == "completed", result
    assert len(writes) == 1
    assert (
        result["observations"][0]["result"]["address_correction"]["corrected"] == STORED
    )


@pytest.mark.asyncio
async def test_named_sheet_lookup_uses_grounded_typo_reviewer(reviewer):
    from ax_integrations.sheets_person import search_person
    from test_ax768_address_correction import Roster

    result = await search_person(
        Roster(),
        sheet_id=1,
        name="가상인",
        address=ORIGINAL,
        name_column="A",
        address_column="B",
    )
    assert result["status"] == "found"
    assert result["address_correction"]["corrected"] == STORED


@pytest.mark.asyncio
@pytest.mark.parametrize("second_match", [False, True])
async def test_corrected_imei_lookup_checks_all_regions_before_signal(
    monkeypatch, second_match
):
    from workflows.ax768 import imei_case

    monkeypatch.setattr(
        imei_case, "parse_request", lambda _: {"name": "이은경", "address": ORIGINAL}
    )
    visited, pings = [], []
    correction = {"original": ORIGINAL, "corrected": STORED, "reason": "모음 오타"}

    async def lookup(client, **kwargs):
        assert kwargs["allow_address_correction"]
        visited.append(kwargs["sheet_id"])
        found = len(visited) == 1 or (second_match and len(visited) == 3)
        return {
            "status": "found" if found else "not_found",
            "row": 6,
            "name": "이은경",
            "address": STORED,
            "sheet_title": "명부",
            "address_correction": correction,
        }

    async def read_imei(*args):
        assert len(visited) == 3
        return "123456789012345"

    async def ping(self, imei):
        pings.append(imei)
        return {"connected": True, "sn": "2208"}

    monkeypatch.setattr(imei_case, "lookup_person", lookup)
    monkeypatch.setattr(imei_case, "read_roster_imei", read_imei)
    monkeypatch.setattr(
        imei_case.AnsimkClient,
        "from_env",
        lambda _: SimpleNamespace(ping=lambda imei: ping(None, imei)),
    )
    result = await imei_case.run_imei_case("fixture", None)
    assert result["status"] == ("failed" if second_match else "completed")
    assert len(pings) == int(not second_match)
