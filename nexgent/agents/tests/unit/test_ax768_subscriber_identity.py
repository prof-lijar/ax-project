"""Model decisions control name variants; independent identity gates still apply."""

from copy import deepcopy

import pytest
from ax_integrations import subscriber_identity as review
from subscriber_identity_stub import install_identity_model
from test_ax768_device_collection import INPUT, NAME, SERIAL, TODAY, setup

from workflows.ax768 import collection_member, device_collection, member_identity

ADDRESS = "헌릉로8길 58"


@pytest.fixture
def model(monkeypatch):
    return install_identity_model(monkeypatch)


def candidate(name="이은경_기기분실", pk=23938):
    return {
        "id": pk,
        "full_name": name,
        "address": ADDRESS,
        "general_notes": "not model input",
        "guardians": [{"mobile": "not model input"}],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stored", ["이은경_기기분실", "이은경 (단말 회수 상담 중)", "철회 접수 - 이은경"]
)
async def test_name_variants_use_model_instead_of_suffix_rules(model, stored):
    result = await review.matching_subscriber_names(
        "이은경", ADDRESS, [candidate(stored)]
    )
    assert result[0]["id"] == 23938
    assert result[0]["identity_review"]["reason"]
    assert model.calls[0] == {
        "reference": {"name": "이은경", "address": ADDRESS},
        "candidates": [{"id": 23938, "name": stored, "address": ADDRESS}],
    }


@pytest.mark.asyncio
async def test_model_can_reject_the_reported_suffix(model):
    model.verdict = "different"
    assert (
        await review.matching_subscriber_names("이은경", ADDRESS, [candidate()]) == []
    )
    assert len(model.calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply,finish",
    [
        ("not json", "stop"),
        ('{"decisions":[]}', "stop"),
        ('{"decisions":[{"id":1,"verdict":"same","reason":"다른 ID"}]}', "stop"),
        ('{"decisions":[{"id":23938,"verdict":"same","reason":""}]}', "stop"),
        (
            '{"decisions":[{"id":23938,"verdict":"same","reason":"확인","name":"만든이름"}]}',
            "stop",
        ),
        ('{"decisions":[{"id":23938,"verdict":"same","reason":"확인"}]}', "length"),
        (
            '{"decisions":[{"id":23938,"verdict":"uncertain","reason":"동일인 불확실"}]}',
            "stop",
        ),
    ],
)
async def test_untrusted_model_output_never_selects_a_member(model, reply, finish):
    model.text, model.finish = reply, finish
    with pytest.raises(review.SubscriberIdentityError):
        await review.matching_subscriber_names("이은경", ADDRESS, [candidate()])


@pytest.mark.asyncio
async def test_exact_and_variant_records_remain_ambiguous(model):
    rows = [candidate("이은경", 1), candidate()]
    matches = await member_identity.matching_members(rows, "이은경", ADDRESS, "울진")
    assert len(matches) == 2
    assert len(model.calls[0]["candidates"]) == 1


@pytest.mark.asyncio
async def test_wrong_building_number_never_reaches_name_model(model):
    row = {**candidate(), "address": "헌릉로8길 59"}
    assert (
        await member_identity.matching_members([row], "이은경", ADDRESS, "울진") == []
    )
    assert not model.calls


@pytest.mark.asyncio
async def test_model_timeout_blocks(monkeypatch, model):
    async def timeout(*args, **kwargs):
        raise TimeoutError()

    monkeypatch.setattr(
        review.OpenAICompatibleChatModel, "complete_structured", timeout
    )
    with pytest.raises(review.SubscriberIdentityError, match="모델"):
        await review.matching_subscriber_names("이은경", ADDRESS, [candidate()])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "problem",
    [
        None,
        "model_different",
        "model_uncertain",
        "device",
        "shared_guardian",
        "missing_guardian_link",
        "drift",
    ],
)
async def test_collection_of_loss_marked_subscriber(monkeypatch, problem):
    roster, inventory, _, member, writes = setup(monkeypatch, "울진", cases=False)
    model = install_identity_model(monkeypatch)
    roster.update(C6="이은경", H6=ADDRESS, Z6="2208", AA6="869016079694846")
    inventory.update(H2="이은경", C2="00002208", D2=roster["AA6"])
    member.member.update(full_name="이은경_기기분실", address=ADDRESS)
    member.member["devices"][0]["sn"] = "2208"
    if problem in {"model_different", "model_uncertain"}:
        model.verdict = problem.removeprefix("model_")
    elif problem == "device":
        member.member["devices"][0]["sn"] = "2209"
    elif problem == "shared_guardian":
        member.wards.append({"id": 99})
    elif problem == "missing_guardian_link":
        member.wards = [{"id": 99}]
    elif problem == "drift":

        async def search(_):
            return [deepcopy(member.member)]

        monkeypatch.setattr(member, "search", search)
        model.after = lambda: member.member.update(full_name="이은경_다른상태")
    result = await device_collection.run(
        {**INPUT, "message": "기기회수/철회요청/이은경/헌릉로8길58"}
    )
    assert len(model.calls) == 1
    if problem not in (None, "shared_guardian"):
        assert result["status"] == "blocked", result
        assert not writes and not member.ops
    else:
        assert result["status"] == "completed", result
        assert result["identity_review"]["stored_name"] == "이은경_기기분실"
        assert member.member["full_name"] == "이은경_회수완료"
        if problem == "shared_guardian":
            assert member.wards == [{"id": 99}]
            assert not member.deleted
            assert member.ops == ["uninstall", "unlink", "close"]


@pytest.mark.asyncio
async def test_model_approval_does_not_relax_pre_uninstall_identity(monkeypatch):
    _, _, _, member, _ = setup(monkeypatch, "울진")
    member.member["full_name"] = NAME + " (서비스 종료 상담 중)"
    plan = await collection_member.prepare_member(
        member,
        "울진",
        {"name": NAME, "address": member.member["address"]},
        SERIAL,
        TODAY,
        SERIAL,
    )
    member.member["full_name"] = NAME + " (다른 상태)"
    with pytest.raises(ValueError):
        await collection_member.apply_member(member, plan, [], lambda: None)
    assert not member.ops


@pytest.mark.asyncio
async def test_review_candidate_count_is_bounded(model):
    with pytest.raises(review.SubscriberIdentityError, match="후보가 많"):
        await review.matching_subscriber_names(
            "이은경", ADDRESS, [candidate(pk=n) for n in range(1, 14)]
        )
    assert not model.calls


@pytest.mark.asyncio
async def test_replacement_uses_model_identity_and_preserves_stored_name(monkeypatch):
    from test_ax768_device_replacement import INPUT as SWAP_INPUT
    from test_ax768_device_replacement import setup as swap_setup

    from workflows.ax768 import device_replacement

    _, _, _, member, _ = swap_setup(monkeypatch, "울진")
    model = install_identity_model(monkeypatch)
    stored = member.member["full_name"] + " (단말 상담 중)"
    member.member["full_name"] = stored
    result = await device_replacement.run(SWAP_INPUT)
    assert result["status"] == "completed", result
    assert model.calls
    assert result["identity_review"]["stored_name"] == stored
    assert member.member["full_name"] == stored


@pytest.mark.asyncio
@pytest.mark.parametrize("verdict", ["same", "different", "uncertain"])
async def test_information_selection_obeys_model(model, verdict):
    from workflows.ax768.information_update import resolve_information_member

    model.verdict = verdict
    selected = {"name": "이은경", "address": ADDRESS}
    if verdict == "same":
        member, evidence = await resolve_information_member(
            [candidate()], selected, "울진"
        )
        assert member["member_id"] == evidence["member_id"] == 23938
        assert member["name"] == "이은경_기기분실"
    else:
        with pytest.raises(ValueError):
            await resolve_information_member([candidate()], selected, "울진")
    assert len(model.calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("verdict", ["same", "different", "uncertain"])
async def test_registration_existing_member_review(model, verdict):
    from test_ax768_new_installation import BODY, TEXT, TODAY, Master

    from workflows.ax768.installation_consent import parse_consent
    from workflows.ax768.new_installation_master import find_member

    form = parse_consent(TEXT, BODY["manager"], BODY["received_date"], TODAY)
    master = Master()
    master.ward = {
        "id": 5,
        "full_name": "김하늘 (설치 일정 상담 중)",
        "address": "경기도 광명시 가상로101번길 12-10",
        "detailed_address": "B05호",
        "mobile": "010-0000-2000",
        "devices": [],
    }

    async def search(name):
        assert name == form.name
        return [deepcopy(master.ward)]

    master.search = search
    model.verdict = verdict
    if verdict == "uncertain":
        with pytest.raises(review.SubscriberIdentityError):
            await find_member(master, form)
    else:
        result = await find_member(master, form)
        if verdict == "same":
            assert result["id"] == 5
            assert result["identity_review"]["stored_name"] == master.ward["full_name"]
        else:
            assert result is None
    assert len(model.calls) == 1
    assert not master.creates and not master.installs


@pytest.mark.asyncio
async def test_member_note_uncertain_identity_never_writes(monkeypatch, tmp_path):
    from test_ax768_member_note import MESSAGE, service

    from workflows.ax768.member_note import run_member_note

    _, writes = service(
        monkeypatch, tmp_path, "saved", initial_name="이은경 (접수 확인 중)"
    )
    model = install_identity_model(monkeypatch)
    model.verdict = "uncertain"
    result = await run_member_note(MESSAGE + "\n주소: 테스트로 1")
    assert result["status"] != "completed"
    assert not writes
    assert len(model.calls) == 1
