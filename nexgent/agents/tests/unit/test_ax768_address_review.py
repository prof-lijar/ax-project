"""Semantic address decisions, row identity and readback use synthetic subscribers."""

import json
from types import SimpleNamespace

import pytest
from ax_integrations import address_review as review
from ax_integrations.google_sheets import SheetsError
from ax_integrations.sheets_lookup import lookup_person

from workflows.ax768.member_address import reviewed_address_matches
from workflows.ax768.request_parser import parse_request

SHORT = "경기 광명시 예시로 238"
FULL = "경기도 광명시 예시로 238, 101동 301호 (가상아파트)"
OTHER_UNIT = FULL.replace("301호", "302호")


@pytest.fixture
def configured_model(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "http://model.invalid")
    monkeypatch.setenv("OPENAI_MODEL", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    calls = []
    response = SimpleNamespace(text='{"verdicts":["match"]}', finish_reason="stop")

    class Model:
        def __init__(self, settings):
            assert settings.max_attempts == 1

        async def complete_structured(self, messages, **kwargs):
            calls.append(json.loads(messages[1]["content"]))
            assert kwargs["response_schema"]["additionalProperties"] is False
            return response

        async def aclose(self):
            pass

    monkeypatch.setattr(review, "OpenAICompatibleChatModel", Model)
    return response, calls


class Roster:
    def __init__(self, rows, readback):
        self.rows, self.readback = rows, readback
        self.rechecks = []

    async def metadata(self):
        return {
            "sheets": [
                {
                    "properties": {
                        "title": "명부",
                        "sheetId": 1,
                        "gridProperties": {
                            "rowCount": len(self.rows),
                            "columnCount": 2,
                        },
                    }
                }
            ]
        }

    async def _request(self, method, path, *, params):
        assert method == "GET"
        if path == "/values:batchGet":
            self.rechecks.append(params["ranges"])
            return {
                "valueRanges": [{"values": [["가상인"]]}, {"values": [[self.readback]]}]
            }
        return {"values": self.rows}


async def subscriber(roster):
    return await lookup_person(
        roster,
        sheet_id=1,
        name="가상인",
        address=SHORT,
        name_column="A",
        address_column="B",
        region="광명",
    )


@pytest.mark.asyncio
async def test_same_name_only_latest_verified_row(configured_model):
    _, calls = configured_model
    sheet = Roster([["가상인", FULL], ["가상인", FULL], ["다른사람", OTHER_UNIT]], FULL)
    found = await subscriber(sheet)
    assert (found["row"], found["address"], found["address_reviewed"]) == (
        2,
        FULL,
        True,
    )
    assert sheet.rechecks == [["'명부'!A2", "'명부'!B2"]]
    assert calls == [{"reference": SHORT, "candidates": [FULL], "region": "광명"}]
    assert parse_request(f"{FULL} 가상인님 전원연결 신호확인요.")["address"] == FULL


@pytest.mark.asyncio
async def test_two_apartments_need_more_information(configured_model):
    reply, _ = configured_model
    reply.text = '{"verdicts":["match","match"]}'
    sheet = Roster([["가상인", FULL], ["가상인", OTHER_UNIT]], FULL)
    with pytest.raises(review.AddressReviewError, match="여러 개"):
        await subscriber(sheet)
    assert not sheet.rechecks


@pytest.mark.asyncio
async def test_roster_changed_after_model_decision(configured_model):
    with pytest.raises(SheetsError, match="changed"):
        await subscriber(Roster([["가상인", FULL]], OTHER_UNIT))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,finish",
    [
        ('{"verdicts":["uncertain"]}', "stop"),
        ('{"verdicts":[]}', "stop"),
        ('{"verdicts":["match","match"]}', "stop"),
        ('{"verdicts":["match"]}', "length"),
        ('{"verdicts":["maybe"]}', "stop"),
        ("not json", "stop"),
    ],
)
async def test_unresolved_model_decision_stops_lookup(configured_model, text, finish):
    reply, _ = configured_model
    reply.text, reply.finish_reason = text, finish
    sheet = Roster([["가상인", FULL]], FULL)
    with pytest.raises(review.AddressReviewError):
        await subscriber(sheet)
    assert not sheet.rechecks


@pytest.mark.asyncio
async def test_conflicting_unit_and_subnumber_cannot_be_approved(configured_model):
    _, calls = configured_model
    assert not await reviewed_address_matches(FULL, OTHER_UNIT, "광명")
    assert not await reviewed_address_matches(
        SHORT, FULL.replace("238", "238-1"), "광명"
    )
    assert calls == []


@pytest.mark.asyncio
async def test_different_street_is_left_for_grounded_typo_review(configured_model):
    reply, calls = configured_model
    reply.text = '{"verdicts":["different"]}'
    assert not await reviewed_address_matches(
        SHORT, FULL.replace("예시로", "가상로"), "광명"
    )
    assert calls == []
