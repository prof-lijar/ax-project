# ruff: noqa: F811 -- imported pytest fixtures are injected by parameter name.

from copy import deepcopy
from dataclasses import replace

import pytest
from test_ax768_new_installation import (  # noqa: F401
    BODY,
    TEXT,
    TODAY,
    parcel_rows,
    scenario,
)

from workflows.ax768 import installation_address as address
from workflows.ax768 import new_installation as flow
from workflows.ax768.collection_sheets import REGIONS
from workflows.ax768.installation_consent import parse_consent

CASES = [
    (
        "영덕",
        "영덕군 영덕대게로 167-1",
        "경북 영덕군 강구면 영덕대게로 167-1",
        [],
        "강구면 영덕대게로 167-1",
    ),
    (
        "울진",
        "울진군 막금1길 31",
        "경북 울진군 근남면 막금1길 31",
        [],
        "근남면 막금1길 31",
    ),
    (
        "울진",
        "울진군 월송3길 36-77",
        "경북 울진군 평해읍 월송3길 36-77",
        [],
        "평해읍 월송3길 36-77",
    ),
    (
        "광명",
        "광명시 시청로 20",
        "경기 광명시 시청로 20",
        ["철산동 222-1"],
        "경기 광명시 철산동 시청로 20",
    ),
]


def consent(road, detail="101동 202호"):
    message = TEXT.replace("광명시 가상로 101번길 12-10 B05호", road)
    if detail:
        message += "\n상세주소: " + detail
    return parse_consent(message, BODY["manager"], BODY["received_date"], TODAY)


@pytest.mark.asyncio
@pytest.mark.parametrize("region,query,road,parcels,roster", CASES)
async def test_search_and_format_regional_addresses(
    monkeypatch, region, query, road, parcels, roster
):
    form = consent(query)

    async def search(value):
        assert value == query
        assert "101동" not in value and "202호" not in value
        return [{"road": road, "parcels": parcels}]

    monkeypatch.setattr(address, "search_kakao_address", search)
    result = await address.resolve_installation_address(form)
    assert result.verified_address
    assert result.roster_address == roster + " 101동 202호"
    assert result.road == (roster if region == "광명" else road)
    assert result.detail == "101동 202호"
    assert await result.matches_address(form.address)
    assert await result.matches_address(result.roster_address)
    assert not await result.matches_address(form.address.replace("202호", "203호"))


@pytest.mark.asyncio
@pytest.mark.parametrize("region,query,road,parcels,roster", CASES)
async def test_missing_region_comes_from_map_result(
    monkeypatch, region, query, road, parcels, roster
):
    query = query.split(" ", 1)[1]
    form = consent(query)
    assert not form.region

    async def search(value):
        assert value == query
        return [{"road": road, "parcels": parcels}]

    monkeypatch.setattr(address, "search_kakao_address", search)
    result = await address.resolve_installation_address(form)
    assert result.region == region
    assert result.roster_address == roster + " 101동 202호"
    assert result.detail == "101동 202호"


def test_unique_returned_road_spelling_is_used_without_guessing():
    form = consent("영덕대로로 170", detail="")
    # Synthetic returned evidence; the live query currently has no results.
    assert (
        address.select_address(form, [{"road": "경북 영덕군 강구면 영덕대게로 170"}])
        == "경북 영덕군 강구면 영덕대게로 170"
    )


@pytest.mark.parametrize(
    "query,rows",
    [
        ("영덕대로로 170", []),
        ("영덕대로로 170", [{"road": "경북 영덕군 강구면 영덕대게로 170-1"}]),
        ("가상1길 170", [{"road": "경북 영덕군 강구면 가상2길 170"}]),
        ("남정면 영덕대로로 170", [{"road": "경북 영덕군 강구면 영덕대게로 170"}]),
        ("경기 영덕대로로 170", [{"road": "경북 영덕군 강구면 영덕대게로 170"}]),
        (
            "영덕대로로 170",
            [
                {"road": "경북 영덕군 강구면 영덕대게로 170"},
                {"road": "경북 울진군 근남면 영덕대게로 170"},
            ],
        ),
        (
            "영덕대로로 170",
            [
                {"road": "경북 영덕군 강구면 영덕대게로 170"},
                {"road": "경북 포항시 북구 영덕대게로 170"},
            ],
        ),
    ],
)
def test_missing_region_still_requires_one_compatible_address(query, rows):
    with pytest.raises(ValueError, match="카카오맵"):
        address.select_address(consent(query, detail=""), rows)


@pytest.mark.asyncio
async def test_reported_input_reaches_map_and_uses_returned_region(
    scenario, monkeypatch
):
    master, books, writes = scenario
    cfg = REGIONS["영덕"]
    from workflows.ax768 import collection_sheets

    await collection_sheets.inventory_table(None, None, "영덕")
    books[cfg.inventory_gid]["C6"] = "00002208"
    master.devices[0]["sn"] = "00002208"
    monkeypatch.setattr(
        flow, "resolve_installation_address", address.resolve_installation_address
    )
    queries = []

    async def search(value):
        queries.append(value)
        assert not writes and not master.creates and not master.device_queries
        return [{"road": "경북 영덕군 강구면 영덕대게로 170"}]

    monkeypatch.setattr(address, "search_kakao_address", search)
    result = await flow.run(
        {
            **BODY,
            "manager": "박오수",
            "message": """신규설치
SN: 2208
가입자: 이은경
성별: 여
생년월일:950626
가입자 번호: 01048006260
주소: 영덕대로로 170
보호자 성명: 이은경
보호자 번호: 01048006260
대상자와의 관계: 딸""",
        }
    )
    assert result["status"] == "completed", result
    assert queries == ["영덕대로로 170"]
    assert result["region"] == "영덕"
    assert result["address_correction"]["corrected"] == master.ward["address"]
    assert books[cfg.roster_gid][f"{cfg.address}{cfg.start}"] == "강구면 영덕대게로 170"
    assert master.ward["address"] == "경북 영덕군 강구면 영덕대게로 170"
    assert "영덕군" in result["sms"]["text"]
    assert writes == [cfg.roster_gid, cfg.inventory_gid]


@pytest.mark.asyncio
async def test_missing_region_no_map_result_blocks_before_records(
    scenario, monkeypatch
):
    master, books, writes = scenario
    monkeypatch.setattr(
        flow, "resolve_installation_address", address.resolve_installation_address
    )
    queries = []

    async def search(value):
        queries.append(value)
        raise ValueError("카카오맵에서 입력 주소의 검색 결과가 없습니다.")

    monkeypatch.setattr(address, "search_kakao_address", search)
    result = await flow.run(
        {
            **BODY,
            "message": TEXT.replace(
                "광명시 가상로 101번길 12-10 B05호", "영덕대로로 170"
            ),
        }
    )
    assert queries == ["영덕대로로 170"]
    assert result["status"] == "blocked" and result["region"] is None
    assert "카카오맵" in result["response"] and "요청 입력:" not in result["response"]
    assert result["signal_status"] == "not_checked" and not result["sms"]["should_send"]
    assert not books and not writes and not master.creates and not master.device_queries


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [{"road": "경북 영덕군 강구면 영덕대게로 167"}],
        [{"road": "경북 영덕군 강구면 영덕대게로 167-2"}],
        [{"road": "경북 울진군 강구면 영덕대게로 167-1"}],
        [{"road": "경기 영덕군 강구면 영덕대게로 167-1"}],
        [{"road": "경북 영덕군 영덕대게로 167-1"}],
        [{"road": "경북 영덕군 강구면 영덕대게로 167-1 303호"}],
        [
            {"road": "경북 영덕군 강구면 영덕대게로 167-1"},
            {"road": "경북 영덕군 남정면 영덕대게로 167-1"},
        ],
    ],
)
def test_unverified_or_ambiguous_result_never_changes_road(rows):
    with pytest.raises(ValueError, match="카카오맵"):
        address.select_address(consent("영덕군 영덕대게로 167-1"), rows)


def test_explicit_town_conflict_is_not_overwritten():
    with pytest.raises(ValueError, match="카카오맵"):
        address.select_address(
            consent("영덕군 남정면 영덕대게로 167-1"),
            [{"road": "경북 영덕군 강구면 영덕대게로 167-1"}],
        )


@pytest.mark.parametrize(
    "parcels", [[], ["철산동 222-1", "하안동 222-1"], ["서울시 철산동 222-1"]]
)
def test_gwangmyeong_dong_requires_paired_evidence(parcels):
    with pytest.raises(ValueError, match="카카오맵"):
        address.select_address(
            consent("광명시 시청로 20"),
            [{"road": "경기 광명시 시청로 20", "parcels": parcels}],
        )


@pytest.mark.parametrize(
    "stored,expected",
    [
        ("영덕대게로 167-1 101동 202호", True),
        ("영덕군 영덕대게로 167-1 101동 202호", True),
        ("경상북도 영덕군 강구면 영덕대게로 167-1 101동 202호", True),
        ("남정면 영덕대게로 167-1 101동 202호", False),
        ("울진군 강구면 영덕대게로 167-1 101동 202호", False),
        ("강구면 영덕대로 167-1 101동 202호", False),
        ("강구면 영덕대게로 167-1 101동 203호", False),
        ("강구면 영덕대게로 167-2 101동 202호", False),
        ("강구면 영덕대게로 167-1", False),
    ],
)
def test_verified_address_matching_preserves_identity(stored, expected):
    assert (
        address.verified_road_matches(
            "경북 영덕군 강구면 영덕대게로 167-1 101동 202호", stored, "영덕"
        )
        is expected
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("region,query,road,parcels,roster", CASES)
async def test_graph_searches_before_writes_and_replays_without_duplicates(
    scenario,
    monkeypatch,
    region,
    query,
    road,
    parcels,
    roster,
):
    master, books, writes = scenario
    monkeypatch.setattr(
        flow, "resolve_installation_address", address.resolve_installation_address
    )
    from workflows.ax768 import new_installation_master, new_installation_sheets

    async def unexpected_rewrite(*args, **kwargs):
        pytest.fail("A verified Kakao address must not be replaced by another source")

    monkeypatch.setattr(new_installation_master, "search_juso", unexpected_rewrite)
    monkeypatch.setattr(
        new_installation_sheets, "correct_roster_address", unexpected_rewrite
    )
    searches = []

    async def search(value):
        assert value == query
        if not searches:
            assert (
                not books
                and not writes
                and not master.creates
                and not master.device_queries
            )
        searches.append(value)
        return [{"road": road, "parcels": parcels}]

    monkeypatch.setattr(address, "search_kakao_address", search)
    message = TEXT.replace("광명시 가상로 101번길 12-10 B05호", query + " 101동 202호")
    cfg = REGIONS[region]
    for _ in range(2):
        result = await flow.run({**BODY, "message": message})
        assert result["status"] == "completed", result
        assert all(r["verified"] for r in result["receipts"].values())
    assert len(searches) == 2
    assert books[cfg.roster_gid][f"{cfg.address}{cfg.start}"] == roster + " 101동 202호"
    assert master.ward["address"] == (roster if region == "광명" else road)
    assert master.ward["detailed_address"] == "101동 202호"
    assert master.creates == ["member", "guardian"]
    assert writes == [cfg.roster_gid, cfg.inventory_gid]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["missing", "ambiguous", "browser_error"])
async def test_failed_lookup_holds_all_business_writes_and_sms(
    scenario, monkeypatch, failure
):
    master, books, writes = scenario
    monkeypatch.setattr(
        flow, "resolve_installation_address", address.resolve_installation_address
    )

    async def search(value):
        if failure == "browser_error":
            raise ValueError("카카오맵 주소 검색에 실패했습니다.")
        if failure == "missing":
            return []
        return [
            {"road": f"경북 영덕군 {town} 영덕대게로 167-1"}
            for town in ("강구면", "남정면")
        ]

    monkeypatch.setattr(address, "search_kakao_address", search)
    result = await flow.run(
        {
            **BODY,
            "message": TEXT.replace(
                "광명시 가상로 101번길 12-10 B05호", "영덕군 영덕대게로 167-1"
            ),
        }
    )
    assert result["status"] == "blocked"
    assert "카카오맵" in result["response"]
    assert not books and not writes and not master.creates and not master.device_queries
    assert result["signal_status"] == "not_checked"
    assert result["sms"] == {
        "should_send": False,
        "recipients": [],
        "title": "",
        "text": "",
    }


@pytest.mark.asyncio
async def test_existing_abbreviated_address_is_enriched_without_duplicate(
    scenario, monkeypatch
):
    master, books, writes = scenario
    query = "영덕군 영덕대게로 167-1"
    message = TEXT.replace("광명시 가상로 101번길 12-10 B05호", query + " 101동 202호")
    first = await flow.run({**BODY, "message": message})
    assert first["status"] == "completed", first
    original_master = deepcopy(master.ward)
    monkeypatch.setattr(
        flow, "resolve_installation_address", address.resolve_installation_address
    )

    async def search(value):
        return [{"road": "경북 영덕군 강구면 영덕대게로 167-1"}]

    monkeypatch.setattr(address, "search_kakao_address", search)
    for _ in range(2):
        result = await flow.run({**BODY, "message": message})
        assert result["status"] == "completed", result
    cfg = REGIONS["영덕"]
    assert (
        books[cfg.roster_gid][f"{cfg.address}{cfg.start}"]
        == "강구면 영덕대게로 167-1 101동 202호"
    )
    assert master.ward == original_master
    assert master.creates == ["member", "guardian"]
    assert writes == [cfg.roster_gid, cfg.inventory_gid, cfg.roster_gid]


@pytest.mark.asyncio
async def test_parcel_only_retains_existing_verified_postcode_policy(monkeypatch):
    form = replace(
        consent("영덕군 영덕대게로 167-1"), road="", parcels=("영덕군 가상리 1",)
    )

    async def unexpected(value):
        pytest.fail("Parcel-only inputs must use the master postcode lookup")

    monkeypatch.setattr(address, "search_kakao_address", unexpected)
    assert await address.resolve_installation_address(form) is form


@pytest.fixture
def browser(monkeypatch):
    from types import SimpleNamespace

    data = SimpleNamespace(
        rows=[{"road": "경기 광명시 시청로 20", "parcels": ["철산동 222-1"]}],
        count="1",
        more=False,
        similar=False,
        no_results=False,
        no_results_once=False,
        no_results_first_two=False,
        page_count=0,
        error=None,
        closed=False,
        route=None,
        url=None,
        query=None,
        pressed=None,
    )

    class Locator:
        def __init__(self, selector):
            self.selector = selector
            self.first = self
            self.visible_only = False

        async def wait_for(self, **kw):
            if data.error:
                raise data.error

        def or_(self, other):
            assert other.selector == "no_results"
            assert self.visible_only and other.visible_only
            return self

        def filter(self, *, visible):
            assert visible is True
            self.visible_only = True
            return self

        async def fill(self, value):
            assert self.selector == '[id="search.keyword.query"]'
            data.query = value

        async def press(self, key):
            assert self.selector == '[id="search.keyword.query"]'
            data.pressed = key

        async def inner_text(self):
            return data.count

        async def evaluate_all(self, script):
            assert script == address.EXTRACT_ADDRESSES
            return data.rows

        async def is_visible(self):
            if self.selector == "no_results":
                return (
                    data.no_results
                    or (data.no_results_once and data.page_count == 1)
                    or (data.no_results_first_two and data.page_count <= 2)
                )
            return data.more if ".more" in self.selector else data.similar

    class Browser:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        @property
        def chromium(self):
            return self

        async def launch(self):
            return self

        async def new_context(self, **kw):
            assert kw == {"service_workers": "block"}
            return self

        async def route(self, pattern, handler):
            data.route = handler

        async def new_page(self):
            data.page_count += 1
            return self

        def set_default_timeout(self, timeout):
            assert timeout == 15000

        async def goto(self, url, **kw):
            assert kw == {"wait_until": "load"}
            data.url = url

        def locator(self, selector):
            return Locator(selector)

        def get_by_text(self, pattern):
            assert pattern.search("\n  영덕대로로 170 검색 결과가 없어요.\n  ")
            return Locator("no_results")

        async def close(self):
            data.closed = True

    monkeypatch.setattr(address, "async_playwright", Browser)
    return data


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", [None, "count", "more", "no_results", "timeout", "cancel"]
)
async def test_browser_requires_complete_address_results_and_closes(browser, failure):
    import asyncio
    from urllib.parse import urlsplit

    if failure == "count":
        browser.count = "2"
    elif failure == "more":
        browser.more = True
    elif failure == "no_results":
        browser.no_results = True
    elif failure == "timeout":
        browser.error = address.BrowserError("private diagnostic")
    elif failure == "cancel":
        browser.error = asyncio.CancelledError()
    if failure:
        expected = asyncio.CancelledError if failure == "cancel" else ValueError
        with pytest.raises(expected) as exc:
            await address.search_kakao_address("광명시 시청로 20")
        assert "private diagnostic" not in str(exc.value)
        if failure == "no_results":
            assert "검색 결과가 없습니다" in str(exc.value)
    else:
        assert await address.search_kakao_address("광명시 시청로 20") == browser.rows
    assert browser.closed
    url = urlsplit(browser.url)
    assert url.netloc == "map.kakao.com"
    assert not url.query
    assert browser.query == "광명시 시청로 20"
    assert browser.pressed == "Enter"
    assert browser.page_count == (3 if failure == "no_results" else 1)


@pytest.mark.asyncio
async def test_transient_no_results_retries_in_fresh_page(browser):
    browser.no_results_once = True
    assert await address.search_kakao_address("영덕대게로 103-53") == browser.rows
    assert browser.page_count == 2
    assert browser.closed


@pytest.mark.asyncio
async def test_two_transient_no_results_allow_third_search(browser):
    browser.no_results_first_two = True
    assert await address.search_kakao_address("영덕대게로 103-53") == browser.rows
    assert browser.page_count == 3
    assert browser.closed


@pytest.mark.asyncio
async def test_site_suggestion_banner_uses_returned_address_evidence(browser):
    browser.similar = True
    rows = await address.search_kakao_address("시청로로 20")
    assert address.select_address(consent("시청로로 20", detail=""), rows) == (
        "경기 광명시 철산동 시청로 20"
    )
    assert browser.query == "시청로로 20"
    assert browser.closed


@pytest.mark.asyncio
async def test_browser_allows_only_reads_and_required_site_session(browser):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    await address.search_kakao_address("광명시 시청로 20")
    for method, url, allowed in [
        ("GET", "https://map.kakao.com/", True),
        ("POST", "https://map.kakao.com/api/v1/settings/web/gate-token", True),
        (
            "POST",
            "https://map.kakao.com/api/v1/settings/web/gate-token/challenge",
            True,
        ),
        ("POST", "https://map.kakao.com/other", False),
        ("DELETE", "https://map.kakao.com/", False),
    ]:
        route = SimpleNamespace(
            request=SimpleNamespace(method=method, url=url),
            continue_=AsyncMock(),
            abort=AsyncMock(),
        )
        await browser.route(route)
        assert route.continue_.await_count == int(allowed)
        assert route.abort.await_count == int(not allowed)
