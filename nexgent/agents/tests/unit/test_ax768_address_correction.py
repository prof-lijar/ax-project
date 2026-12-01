"""Grounded LLM typo decisions and opt-in roster readback boundaries."""

import json
from types import SimpleNamespace

import pytest
from ax_integrations import address_correction as correction
from ax_integrations import address_review, sheets_lookup
from ax_integrations.google_sheets import SheetsError

ORIGINAL = "현릉로 8길 58"
STORED = "헌릉로 8길58"


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "http://model.invalid")
    monkeypatch.setenv("OPENAI_MODEL", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    calls = []
    reply = SimpleNamespace(
        text=json.dumps(
            {
                "decisions": [
                    {
                        "verdict": "typo",
                        "reason": "현/헌의 모음 오타이며 나머지 주소가 같습니다.",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        finish_reason="stop",
    )

    class Model:
        def __init__(self, settings):
            assert settings.max_attempts == 1

        async def complete_structured(self, messages, **kwargs):
            calls.append(json.loads(messages[1]["content"]))
            assert kwargs["schema_name"] == "roster_address_correction"
            return reply

        async def aclose(self):
            pass

    monkeypatch.setattr(correction, "OpenAICompatibleChatModel", Model)
    return reply, calls


@pytest.mark.asyncio
async def test_model_assesses_real_candidate_and_records_reason(model):
    _, calls = model
    result = await correction.correct_roster_address(ORIGINAL, [STORED], name="가상인")
    assert result["original"] == ORIGINAL
    assert result["corrected"] == STORED
    assert "모음" in result["reason"]
    assert calls[0]["candidates"] == [STORED]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "candidate",
    [
        "헌릉로8길 59",
        "헌릉로8길 58-1",
        "헌릉로9길 58",
        "헌릉로8길 58 101호",
        "가상동 58",
        "현릉로8길 58",
    ],
)
async def test_numbers_units_parcels_and_unchanged_roads_cannot_be_corrected(
    model, candidate
):
    _, calls = model
    assert (
        await correction.correct_roster_address(ORIGINAL, [candidate], name="가상인")
        is None
    )
    assert calls == []


def test_explicit_region_conflict_is_ineligible():
    assert not correction.eligible_road_typo(
        "서울 서초구 현릉로8길58", "부산 동구 헌릉로8길58"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,finish",
    [
        ('{"decisions":[{"verdict":"uncertain","reason":"불분명"}]}', "stop"),
        ('{"decisions":[]}', "stop"),
        ('{"decisions":[{"verdict":"typo","reason":""}]}', "stop"),
        (
            '{"decisions":[{"verdict":"typo","reason":"이 주소", "corrected":"만든주소"}]}',
            "stop",
        ),
        ('{"decisions":[{"verdict":"typo","reason":"오타"}]}', "length"),
        ("not json", "stop"),
    ],
)
async def test_uncertain_or_invalid_model_output_blocks(model, text, finish):
    reply, _ = model
    reply.text, reply.finish_reason = text, finish
    with pytest.raises(address_review.AddressReviewError):
        await correction.correct_roster_address(ORIGINAL, [STORED], name="가상인")


@pytest.mark.asyncio
async def test_multiple_model_approved_addresses_block(model):
    reply, _ = model
    reply.text = json.dumps(
        {"decisions": [{"verdict": "typo", "reason": "비슷함"}] * 2}
    )
    with pytest.raises(address_review.AddressReviewError, match="하나로"):
        await correction.correct_roster_address(
            ORIGINAL, [STORED, "한릉로8길58"], name="가상인"
        )


@pytest.mark.asyncio
async def test_model_can_reject_a_unique_same_name_candidate(model):
    reply, _ = model
    reply.text = '{"decisions":[{"verdict":"different","reason":"다른 도로명"}]}'
    assert (
        await correction.correct_roster_address(
            ORIGINAL, ["가상로8길58"], name="가상인"
        )
        is None
    )


@pytest.mark.asyncio
async def test_model_timeout_blocks(monkeypatch, model):
    async def timeout(*args, **kwargs):
        raise TimeoutError()

    monkeypatch.setattr(
        correction.OpenAICompatibleChatModel, "complete_structured", timeout
    )
    with pytest.raises(address_review.AddressReviewError, match="모델"):
        await correction.correct_roster_address(ORIGINAL, [STORED], name="가상인")


class Roster:
    def __init__(self, changed=False):
        self.changed = changed
        self.rechecks = 0

    async def metadata(self):
        return {
            "sheets": [
                {
                    "properties": {
                        "sheetId": 1,
                        "title": "명부",
                        "gridProperties": {"rowCount": 2, "columnCount": 2},
                    }
                }
            ]
        }

    async def _request(self, method, path, *, params):
        assert method == "GET"
        if path == "/values:batchGet":
            self.rechecks += 1
            return {
                "valueRanges": [
                    {"values": [["바뀐이름" if self.changed else "가상인"]]},
                    {"values": [[STORED]]},
                ]
            }
        return {"values": [["가상인", STORED], ["다른이름", "한릉로8길58"]]}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "opt_in,changed", [(False, False), (True, False), (True, True)]
)
async def test_lookup_opt_in_exact_name_and_readback(
    model, monkeypatch, opt_in, changed
):
    _, calls = model

    async def ordinary(*args, **kwargs):
        return None

    monkeypatch.setattr(sheets_lookup, "unique_matching_address", ordinary)
    roster = Roster(changed)
    args = {
        "sheet_id": 1,
        "name": "가상인",
        "address": ORIGINAL,
        "name_column": "A",
        "address_column": "B",
        "allow_address_correction": opt_in,
    }
    if changed:
        with pytest.raises(SheetsError, match="changed"):
            await sheets_lookup.lookup_person(roster, **args)
    else:
        result = await sheets_lookup.lookup_person(roster, **args)
        assert result["status"] == ("found" if opt_in else "not_found")
        if opt_in:
            assert result["address"] == STORED and result["address_reviewed"]
            assert result["address_correction"]["original"] == ORIGINAL
    assert len(calls) == int(opt_in)
    if calls:
        assert calls[0]["candidates"] == [STORED]
    assert roster.rechecks == int(opt_in)
