"""The same subscriber address can be recorded at different levels of detail."""

import pytest
from ax_integrations.sheets_address import person_address_predicate

from workflows.ax768.member_address import member_address_matches
from workflows.ax768.request_parser import parse_request


@pytest.mark.parametrize(
    "left,right,expected",
    [
        ("헌릉로 8길58", "서울 서초구 헌릉로8길 58 (서초더샵포레)", True),
        ("헌릉로8길58", "헌릉로 8길58", True),
        ("헌릉로8길 58 (101동)", "헌릉로8길 58 101동", True),
        ("헌릉로8길 58", "헌릉로8길 580", False),
        ("헌릉로8길 58", "헌릉로8길 58-1", False),
        ("헌릉로8길 58", "새헌릉로8길 58", False),
        ("헌릉로8길 58", "헌릉로8길 58 (101호)", False),
        ("헌릉로8길 58 101호", "헌릉로8길 58 102호", False),
        ("서울 서초구 헌릉로8길58", "서울 강남구 헌릉로8길58", False),
        ("헌릉로8길 58 (가상아파트)", "헌릉로8길 58 (다른아파트)", False),
    ],
)
def test_address_equivalence_in_roster_and_member_lookup(left, right, expected):
    for query, stored in ((left, right), (right, left)):
        assert member_address_matches(query, stored, "울진") is expected
        assert person_address_predicate(query)(stored) is expected


def test_numbered_road_in_device_request():
    parsed = parse_request("헌릉로 8길58 김가상님 신호확인요")
    assert (parsed["name"], parsed["address"]) == ("김가상", "헌릉로 8길 58")


def test_dispatcher_keeps_explicit_district_and_building_information():
    address = "서울 서초구 헌릉로 8길 58 (서초더샵포레) 101호"
    parsed = parse_request(f"{address} 김가상님 전원연결 신호확인요.")
    assert parsed["address"] == address
