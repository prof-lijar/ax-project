"""New-address correction must be grounded in a live map result before writes."""

import json
from types import SimpleNamespace

import pytest

from workflows.ax768 import information_address as address

REQUESTED = "현릉로8길58"
OFFICIAL = "서울 서초구 헌릉로8길 58"


def test_map_candidates_keep_number_and_explicit_area():
    exact, possible = address.candidate_roads(REQUESTED, [
        {"road": OFFICIAL},
        {"road": "서울 서초구 헌릉로8길 59"},
        {"road": "부산 해운대구 헌릉로8길 58"},
        {"road": "서울 서초구 다른로8길 58"},
    ])
    assert exact == [] and set(possible) == {OFFICIAL, "부산 해운대구 헌릉로8길 58", "서울 서초구 다른로8길 58"}
    assert address.candidate_roads("서울 서초구 현릉로8길58", [
        {"road": OFFICIAL}, {"road": "부산 해운대구 헌릉로8길 58"},
    ]) == ([], [OFFICIAL])


@pytest.mark.asyncio
async def test_live_map_and_model_correct_one_road_typo(monkeypatch):
    searches = []

    async def search(query):
        searches.append(query)
        return [{"road": OFFICIAL}]

    async def review(query, candidates):
        assert query == REQUESTED and candidates == [OFFICIAL]
        return OFFICIAL, "현/헌 모음 오타"

    monkeypatch.setattr(address, "search_kakao_address", search)
    monkeypatch.setattr(address, "review_typo", review)
    corrected, evidence = await address.verify_new_address(REQUESTED)
    assert searches == [REQUESTED] and corrected == OFFICIAL
    assert evidence["original"] == REQUESTED
    assert evidence["corrected"] == OFFICIAL


@pytest.mark.asyncio
async def test_exact_map_address_does_not_need_model(monkeypatch):
    async def search(query):
        return [{"road": OFFICIAL}]

    async def unexpected_review(*args):
        raise AssertionError("Exact map result should not need model correction")

    monkeypatch.setattr(address, "search_kakao_address", search)
    monkeypatch.setattr(address, "review_typo", unexpected_review)
    corrected, evidence = await address.verify_new_address("헌릉로8길58")
    assert corrected == OFFICIAL and evidence["corrected"] == OFFICIAL


@pytest.mark.asyncio
async def test_no_matching_map_building_blocks_before_write(monkeypatch):
    async def search(query):
        return [{"road": "서울 서초구 헌릉로8길 59"}]

    monkeypatch.setattr(address, "search_kakao_address", search)
    with pytest.raises(ValueError, match="단일 도로명주소"):
        await address.verify_new_address(REQUESTED)


@pytest.mark.asyncio
async def test_model_can_reject_fuzzy_map_result(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "http://model.invalid")
    monkeypatch.setenv("OPENAI_MODEL", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    reply = SimpleNamespace(
        text=json.dumps({"decisions": [{"verdict": "different", "reason": "별개 도로"}]}),
        finish_reason="stop",
    )

    class Model:
        def __init__(self, settings):
            assert settings.max_attempts == 1

        async def complete_structured(self, messages, **kwargs):
            assert kwargs["schema_name"] == "new_address_map_review"
            assert json.loads(messages[1]["content"])["map_candidates"] == [OFFICIAL]
            return reply

        async def aclose(self):
            pass

    monkeypatch.setattr(address, "OpenAICompatibleChatModel", Model)
    with pytest.raises(ValueError, match="단일 도로명주소"):
        await address.review_typo(REQUESTED, [OFFICIAL])


@pytest.mark.asyncio
async def test_model_accepts_only_one_verdict_for_actual_map_candidate(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "http://model.invalid")
    monkeypatch.setenv("OPENAI_MODEL", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    reply = SimpleNamespace(
        text=json.dumps({"decisions": [{
            "verdict": "typo", "reason": "현/헌 모음 오타이며 건물번호가 같습니다."
        }]}, ensure_ascii=False),
        finish_reason="stop",
    )

    class Model:
        def __init__(self, settings):
            pass

        async def complete_structured(self, messages, **kwargs):
            return reply

        async def aclose(self):
            pass

    monkeypatch.setattr(address, "OpenAICompatibleChatModel", Model)
    assert (await address.review_typo(REQUESTED, [OFFICIAL]))[0] == OFFICIAL
