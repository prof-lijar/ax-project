import asyncio
import os
import re
from copy import deepcopy
from datetime import date
from pathlib import Path
from threading import get_ident

import httpx
import pytest
from test_ax768_device_collection import MemoryTable

from workflows.ax768 import collection_sheets as shared
from workflows.ax768 import master_postcode
from workflows.ax768 import new_installation as flow
from workflows.ax768 import new_installation_sheets as sheets
from workflows.ax768.installation_consent import parse_consent
from workflows.ax768.new_installation_sms import message_text

TODAY = date(2026, 11, 24)
BODY = {"installation_version": "4", "manager": "삼", "received_date": "2026-11-23"}
TEXT = """신규설치
SN : 00200089
가입자: 김하늘
성별: 여성
생년월일:330925-2
가입자 번호: 010-0000-2000
주소: 광명시 가상로 101번길 12-10 B05호
보호자 성명: 김바다
보호자 번호: 010-0000-1000
대상자와의 관계: 딸"""
SECOND = "\n보호자2 성명: 김산들\n보호자2 번호: 010-0000-3000\n보호자2 관계: 아들"


class Book(MemoryTable):
    async def read(self, ranges, render="FORMATTED_VALUE"):
        if len(ranges) == 1 and re.fullmatch(r"\d+:\d+", ranges[0]):
            lo, hi = map(int, ranges[0].split(":"))
            return [
                [
                    [self.values.get(f"{chr(65 + i)}{r}", "") for i in range(26)]
                    for r in range(lo, hi + 1)
                ]
            ]
        return await super().read(ranges, render)


class Master:
    def __init__(self):
        self.ward = None
        self.other_wards = {}
        self.guardians = {}
        self.creates = []
        self.fail_link = False
        self.devices = [
            {"id": 17, "sn": "00200089", "imei": "123456789012345", "ward": None}
        ]
        self.installs = []
        self.device_queries = []

    async def login(self):
        pass

    async def search(self, name):
        wards = [*self.other_wards.values(), *([self.ward] if self.ward else [])]
        return [deepcopy(ward) for ward in wards if ward["full_name"] == name]

    async def detail(self, pk):
        if pk in self.other_wards:
            return deepcopy(self.other_wards[pk])
        assert self.ward and self.ward["id"] == pk
        return deepcopy(self.ward)

    async def search_guardians(self, mobile):
        return [deepcopy(g) for g in self.guardians.values() if g["mobile"] == mobile]

    async def guardian(self, pk):
        return deepcopy(self.guardians[pk])

    async def create_member(self, data):
        self.ward = {**data, "id": 5, "devices": []}
        self.creates.append("member")

    async def search_devices(self, query):
        self.device_queries.append(query)
        return [
            deepcopy(d) for d in self.devices if query in (d.get("sn"), d.get("imei"))
        ]

    async def install(self, device_id, member_id, place):
        device = next(d for d in self.devices if d["id"] == device_id)
        assert device["ward"] is None and self.ward["id"] == member_id
        self.installs.append((device_id, member_id, place))
        self.ward["devices"].append(
            {"id": device_id, "sn": device["sn"], "place": place}
        )
        device["ward"] = {"id": member_id}

    async def create_guardian(self, name, mobile):
        pk = 21 + len(self.guardians)
        self.guardians[pk] = {
            "id": pk,
            "full_name": name,
            "mobile": mobile,
            "wards": [],
        }
        self.creates.append("guardian")

    async def link_guardian(self, gid, mid, relation):
        assert self.ward["devices"][0]["place"] == "집"
        if self.fail_link:
            raise TimeoutError()
        self.guardians[gid]["wards"].append({"id": mid, "relation": relation})


@pytest.fixture
def parcel_rows():
    return [
        {
            "parcels": ["경북 영덕군 가상면 예시리 123-4"],
            "roads": ["경상북도 영덕군 가상면 예시길 75-2"],
            "postcode": "01234",
            "incomplete": False,
            "conflictingCode": False,
        }
    ]


@pytest.fixture
def scenario(monkeypatch, tmp_path, parcel_rows):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    async def reviewed_address(form):
        return form

    # Address lookup has focused browser/resolver and graph coverage in
    # test_ax768_installation_address; keep these registration fixtures isolated.
    monkeypatch.setattr(flow, "resolve_installation_address", reviewed_address)

    async def ping(self, imei):
        return {
            "imei": imei,
            "sn": master.devices[0]["sn"],
            "connected": True,
            "fresh": True,
        }

    monkeypatch.setattr(flow.AnsimkClient, "ping", ping)
    master = Master()
    monkeypatch.setattr(flow.AnsimkMembersClient, "from_env", lambda _: master)
    monkeypatch.setattr(flow, "korea_today", lambda: TODAY)
    monkeypatch.setattr(
        flow, "auth_settings", lambda: (lambda _: None, "TEST_INSTALL_CREDENTIAL")
    )
    for name, val in {
        "TEST_INSTALL_CREDENTIAL": "fixture",
        "AX768_JUSO_API_KEY": "fixture",
        "AX768_ANSIMK_SESSION_FILE": str(tmp_path / "session.json"),
    }.items():
        monkeypatch.setenv(name, val)
    books, writes = {}, []

    def table(http, token, book, gid, start, layout):
        values = books.setdefault(gid, dict(layout.headers))
        if gid in {c.inventory_gid for c in shared.REGIONS.values()}:
            values.setdefault("C6", "00200089")
            values.setdefault("D6", "123456789012345")
        return Book(gid, start, layout, values, writes)

    monkeypatch.setattr(shared, "table_for", table)
    monkeypatch.setattr(sheets, "table_for", table)

    async def widget(client, parcel):
        assert client is master
        assert parcel == "영덕군 예시리 123-4"
        return parcel_rows

    monkeypatch.setattr(master_postcode, "search_master_postcode", widget)
    original = httpx.AsyncClient

    def upstream(req):
        if req.url.host == "business.juso.go.kr":
            from urllib.parse import parse_qs

            data = parse_qs(req.content.decode())
            assert data["confmKey"] == [os.environ["AX768_JUSO_API_KEY"]]
            assert "B05" not in data["keyword"][0]
            rows = [{"roadAddrPart1": data["keyword"][0]}]
            assert "예시리" not in data["keyword"][0]
            return httpx.Response(
                200,
                json={
                    "results": {
                        "common": {"errorCode": "0", "totalCount": str(len(rows))},
                        "juso": rows,
                    }
                },
            )
        pytest.fail(f"Unexpected outbound request to {req.url.host}")

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: original(transport=httpx.MockTransport(upstream), **kw),
    )
    return master, books, writes


PARCEL_TEXT = TEXT.replace("광명시 가상로 101번길 12-10", "영덕군 예시리 123-4")


@pytest.mark.asyncio
async def test_parcel_registration_resolves_before_writes_and_reuses_existing_row(
    scenario,
    monkeypatch,
):
    monkeypatch.delenv("AX768_JUSO_API_KEY")
    master, books, writes = scenario
    cfg = shared.REGIONS["영덕"]
    result = await flow.graph.ainvoke({**BODY, "message": PARCEL_TEXT})
    assert result["status"] == "completed", result["response"]
    assert master.ward["address"] == "경상북도 영덕군 가상면 예시길 75-2"
    assert master.ward["detailed_address"] == "B05호"
    address_cell = f"{cfg.address}{cfg.start}"
    assert books[cfg.roster_gid][address_cell] == master.ward["address"] + " B05호"
    books[cfg.roster_gid][address_cell] = "영덕군 예시리 123-4 B05호"
    master.ward["address"] = "경상북도 영덕군 가상면 예시리 123-4"
    result = await flow.graph.ainvoke({**BODY, "message": PARCEL_TEXT})
    assert result["status"] == "completed", result["response"]
    assert writes == [cfg.roster_gid, cfg.inventory_gid]
    assert master.creates == ["member", "guardian"]


@pytest.mark.asyncio
@pytest.mark.parametrize("road_result", ["missing", "multiple"])
async def test_lookup_postal_code_allows_submitted_parcel_address(
    scenario, parcel_rows, road_result
):
    master, books, writes = scenario
    if road_result == "missing":
        parcel_rows[0]["roads"].clear()
    else:
        parcel_rows.append(
            {**parcel_rows[0], "roads": ["경상북도 영덕군 가상면 예시길 77"]}
        )
    cfg = shared.REGIONS["영덕"]
    for _ in range(2):
        result = await flow.graph.ainvoke({**BODY, "message": PARCEL_TEXT})
        assert result["status"] == "completed", result["response"]
    assert master.ward["address"] == "영덕군 예시리 123-4"
    assert master.ward["detailed_address"] == "B05호"
    assert (
        books[cfg.roster_gid][f"{cfg.address}{cfg.start}"]
        == "영덕군 예시리 123-4 B05호"
    )
    assert writes == [cfg.roster_gid, cfg.inventory_gid]
    assert master.creates == ["member", "guardian"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [
        "widget_unavailable",
        "incomplete",
        "conflicting_related_code",
        "no_hits",
        "different_parcels",
        "different_codes",
        "no_code",
        "invalid_code",
        "wrong_region",
        "wrong_number",
        "mountain",
    ],
)
async def test_unverified_parcel_blocks_before_writes(
    scenario, parcel_rows, monkeypatch, failure
):
    master, books, writes = scenario
    if failure == "widget_unavailable":

        async def unavailable(client, parcel):
            raise ValueError("마스터페이지 지번 주소 검색 결과를 확인하지 못했습니다.")

        monkeypatch.setattr(master_postcode, "search_master_postcode", unavailable)
    elif failure == "incomplete":
        parcel_rows[0]["incomplete"] = True
    elif failure == "conflicting_related_code":
        parcel_rows[0]["conflictingCode"] = True
    elif failure == "no_hits":
        parcel_rows.clear()
    elif failure == "different_parcels":
        parcel_rows.append(
            {**parcel_rows[0], "parcels": ["경북 영덕군 다른면 예시리 123-4"]}
        )
    elif failure == "different_codes":
        parcel_rows.append({**parcel_rows[0], "postcode": "56789"})
    elif failure == "no_code":
        parcel_rows[0]["postcode"] = None
    elif failure == "invalid_code":
        parcel_rows[0]["postcode"] = "1234"
    elif failure == "wrong_region":
        parcel_rows[0]["parcels"] = ["경북 울진군 가상면 예시리 123-4"]
    elif failure == "wrong_number":
        parcel_rows[0]["parcels"] = ["경북 영덕군 가상면 예시리 123-40"]
    else:
        parcel_rows[0]["parcels"] = ["경북 영덕군 가상면 예시리 산123-4"]
    result = await flow.run({**BODY, "message": PARCEL_TEXT})
    assert result["status"] == "blocked" and "지번" in result["response"]
    assert (
        not books
        and not writes
        and not master.creates
        and not result["sms"]["should_send"]
    )


@pytest.mark.asyncio
async def test_installation_file_io_stays_off_agent_server_event_loop(
    scenario, monkeypatch
):
    loop_thread = get_ident()

    def check_thread(original):
        def checked(*args, **kwargs):
            assert get_ident() != loop_thread, (
                f"Blocking call on the event loop: {original}"
            )
            return original(*args, **kwargs)

        return checked

    for owner, operation in (
        (Path, "mkdir"),
        (Path, "read_text"),
    ):
        monkeypatch.setattr(owner, operation, check_thread(getattr(owner, operation)))

    for _ in range(2):
        result = await flow.run({**BODY, "message": TEXT + SECOND})
        assert result["status"] == "completed", result["response"]
    assert result["sms"]["should_send"]


@pytest.mark.asyncio
async def test_registration_lock_released_after_cancellation(scenario):
    locked = asyncio.Event()

    async def hold_lock():
        async with flow.registration_lock():
            locked.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(hold_lock())
    try:
        await asyncio.wait_for(locked.wait(), timeout=5)
        with pytest.raises(ValueError, match="다른 신규설치"):
            async with flow.registration_lock():
                pytest.fail("Concurrent installation acquired the same lock")
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    async with flow.registration_lock():
        pass


@pytest.mark.asyncio
@pytest.mark.parametrize("serial", ["00200089", "0200089", "200089"])
@pytest.mark.parametrize(
    "gender,sex,stored", [("남성", "M", "남"), ("여성", "F", "여")]
)
@pytest.mark.parametrize(
    "region,area,mobile,phone_col,manager",
    [
        ("광명", "광명시", "010-0000-2000", "H", "삼"),
        ("울진", "울진군", "054-123-4567", "P", "김민수"),
        ("영덕", "영덕군", "010-0000-2000", "O", "영덕꽃집"),
    ],
)
async def test_register_all_regions_and_repeat(
    scenario, region, area, mobile, phone_col, manager, gender, sex, stored, serial
):
    master, books, writes = scenario
    body = {
        **BODY,
        "manager": manager,
        "message": (TEXT + SECOND)
        .replace("00200089", serial)
        .replace("광명시", area)
        .replace("성별: 여성", f"성별: {gender}")
        .replace("330925-2", "620425")
        .replace("010-0000-2000", mobile.replace("-", ""))
        .replace("010-0000-1000", "01000001000")
        .replace("010-0000-3000", "01000003000"),
    }
    for _ in range(2):
        result = await flow.graph.ainvoke(body)
        assert result["status"] == "completed", result["response"]
        assert all(r["verified"] for r in result["receipts"].values())
    assert result["region"] == region
    config = shared.REGIONS[region]
    roster = books[config.roster_gid]
    row = config.start
    assert roster[f"{config.serial}{row}"] == "00200089"
    assert roster[f"{config.imei}{row}"] == "123456789012345"
    assert roster[f"{phone_col}{row}"] == mobile
    guardian_columns = sheets.LAYOUTS[region].guardians[:2]
    assert [roster[f"{cols[1]}{row}"] for cols in guardian_columns] == [
        "010-0000-1000",
        "010-0000-3000",
    ]
    assert books[config.inventory_gid]["K6"] == "010-0000-1000"
    assert master.ward["mobile"] == mobile
    assert [g["mobile"] for g in master.guardians.values()] == [
        "010-0000-1000",
        "010-0000-3000",
    ]
    assert roster[f"E{row}"] == "620425"
    assert roster[f"F{row}"] == stored
    assert master.ward["gender"] == sex
    if region == "광명":
        assert f"C{row}" not in roster
    assert books[config.inventory_gid][f"{config.holder}6"] == "가입자 설치중"
    assert (
        books[config.inventory_gid][f"{config.checked}6"]
        == (date(2026, 11, 23) - date(1899, 12, 30)).days
    )
    assert writes == [config.roster_gid, config.inventory_gid]
    assert master.creates == ["member", "guardian", "guardian"]
    assert master.installs == [(17, 5, "집")]
    assert master.device_queries and set(master.device_queries) == {
        "00200089",
        "200089",
    }
    assert master.ward["devices"] == [{"id": 17, "sn": "00200089", "place": "집"}]
    assert (
        "디바이스 정보 S/N 00200089 기기 배정 및 설치장소 집 확인"
        in result["receipts"]["member"]["changes"]
    )
    assert (
        master.ward["general_notes"] == "26.11.23 신규설치"
        and master.ward["detailed_address"] == "B05호"
    )
    assert [g["wards"][0]["relation"] for g in master.guardians.values()] == [
        "딸",
        "아들",
    ]
    sms = result["sms"]
    assert sms["should_send"] and sms["recipients"] == ["01000001000", "01000003000"]
    assert sms["title"] == "안심지키미 기기 설치 안내"
    text = sms["text"]
    assert area in text and f"김○늘({mobile[-4:]})" in text and "#{" not in text


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["missing", "ambiguous", "incomplete"])
async def test_short_serial_requires_one_complete_inventory_identity(scenario, failure):
    master, books, writes = scenario
    cfg = shared.REGIONS["광명"]
    await shared.inventory_table(None, None, "광명")
    values = books[cfg.inventory_gid]
    if failure == "missing":
        # A matching suffix must not select a device with a nonzero prefix.
        values["C6"] = "00200089"
    elif failure == "ambiguous":
        values.update(C6="00000089", C7="00000089", D7="123456789012346")
    else:
        values["C6"] = "00000089"
        values["D6"] = "incomplete"
    result = await flow.run({**BODY, "message": TEXT.replace("00200089", "0089")})
    assert result["status"] == "blocked"
    assert "S/N" in result["response"]
    assert result["signal_status"] == "not_checked"
    assert not writes and not master.creates and not master.installs
    assert not master.device_queries and not result["sms"]["should_send"]


@pytest.mark.parametrize(
    "serial",
    ["1", "12", "208", "2208", "02208", "300311", "0300311", "00300311", "00000000"],
)
def test_consent_accepts_short_serial_and_unhyphenated_contacts(serial):
    message = (
        TEXT.replace("00200089", serial)
        .replace("330925-2", "950626")
        .replace("성별: 여성", "성별: 여")
        .replace("010-0000-2000", "01000002000")
        .replace("010-0000-1000", "01000001000")
    )
    form = parse_consent(message, "박오수", TODAY.isoformat(), TODAY)
    assert form.serial == serial.zfill(8)
    assert form.birth == date(1995, 6, 26) and form.gender == "F"
    assert form.mobile == "01000002000"
    assert form.guardians[0].mobile == "01000001000"


@pytest.mark.parametrize(
    "serial", ["000002208", "22O8", "-2208", "+2208", "22.08", "22 08"]
)
def test_consent_rejects_malformed_serial(serial):
    with pytest.raises(ValueError, match="1~8자리 숫자 SN"):
        parse_consent(
            TEXT.replace("00200089", serial), "삼", BODY["received_date"], TODAY
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stored_name,expected_status", [("김 바다", "completed"), ("김바람", "blocked")]
)
async def test_yeongdeok_primary_guardian_name_conflict(
    scenario, stored_name, expected_status
):
    master, books, writes = scenario
    message = TEXT.replace("광명시", "영덕군")
    form = parse_consent(message, BODY["manager"], BODY["received_date"], TODAY)
    cfg = shared.REGIONS[form.region]
    await sheets.plan_roster(
        None, None, form, "123456789012345", inventory_assigned=False
    )
    roster = books[cfg.roster_gid]
    roster.update(C6=form.name, H6=form.address, Q6=stored_name)

    result = await flow.graph.ainvoke({**BODY, "message": message})
    assert result["status"] == expected_status, result["response"]
    assert roster["Q6"] == stored_name
    if expected_status == "blocked":
        assert (
            "영덕 가입자명부 Q6 (보호자1 성명)"
            in result["receipts"]["roster"]["reason"]
        )
        assert not writes and not master.creates and not result["sms"]["should_send"]
    else:
        assert result["receipts"]["roster"]["rows"] == [6]


@pytest.mark.asyncio
@pytest.mark.parametrize("area", ["울진군", "영덕군", "광명시"])
@pytest.mark.parametrize("conflict", ["header", "gender"])
async def test_roster_gender_conflicts_block_before_writes(scenario, area, conflict):
    master, books, writes = scenario
    message = TEXT.replace("광명시", area)
    form = parse_consent(message, BODY["manager"], BODY["received_date"], TODAY)
    cfg = shared.REGIONS[form.region]
    await sheets.plan_roster(
        None, None, form, "123456789012345", inventory_assigned=False
    )
    roster = books[cfg.roster_gid]
    roster.update(
        {f"{cfg.name}{cfg.start}": form.name, f"{cfg.address}{cfg.start}": form.address}
    )
    cell = "F3" if conflict == "header" else f"F{cfg.start}"
    roster[cell] = "다른 항목" if conflict == "header" else "남"

    result = await flow.run({**BODY, "message": message})
    assert result["status"] == "blocked", result["response"]
    assert result["receipts"]["roster"]["status"] == "blocked"
    assert roster[cell] == ("다른 항목" if conflict == "header" else "남")
    assert not writes and not master.creates and not result["sms"]["should_send"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "phone,relation,expected_status",
    [
        ("01000001000", "사위", "completed"),
        ("010-0000-1001", "사위", "blocked"),
        ("", "사위", "blocked"),
        ("010-0000-1000", "아들", "blocked"),
    ],
)
async def test_guardian_name_repeats_relationship(
    scenario, phone, relation, expected_status
):
    master, books, writes = scenario
    message = TEXT.replace("광명시", "영덕군").replace("관계: 딸", "관계: 사위")
    form = parse_consent(message, BODY["manager"], BODY["received_date"], TODAY)
    cfg = shared.REGIONS[form.region]
    await sheets.plan_roster(
        None, None, form, "123456789012345", inventory_assigned=False
    )
    roster = books[cfg.roster_gid]
    roster.update(C6=form.name, H6=form.address, Q6="사위", R6=phone, S6=relation)
    for _ in range(2):
        result = await flow.graph.ainvoke({**BODY, "message": message})
        assert result["status"] == expected_status, result["response"]
    if expected_status == "completed":
        assert roster["Q6"] == form.guardians[0].name
        assert (roster["R6"], roster["S6"]) == (phone, relation)
        assert writes == [cfg.roster_gid, cfg.inventory_gid]
    else:
        assert roster["Q6"] == "사위"
        assert not writes and not master.creates and not result["sms"]["should_send"]


@pytest.mark.asyncio
async def test_retry_accepts_legacy_digits_only_records(scenario):
    master, books, writes = scenario
    cfg = shared.REGIONS["광명"]
    run = {**BODY, "message": TEXT}
    assert (await flow.run(run))["status"] == "completed"
    roster = books[cfg.roster_gid]
    roster[f"H{cfg.start}"] = master.ward["mobile"] = "01000002000"
    roster[f"K{cfg.start}"] = books[cfg.inventory_gid]["K6"] = "01000001000"
    master.guardians[21]["mobile"] = "01000001000"
    assert (await flow.run(run))["status"] == "completed"
    assert master.creates == ["member", "guardian"]
    assert writes == [cfg.roster_gid, cfg.inventory_gid]


@pytest.mark.asyncio
async def test_resume_after_master_failure(scenario):
    master, _, writes = scenario
    master.fail_link = True
    result = await flow.run({**BODY, "message": TEXT})
    assert result["receipts"]["member"]["status"] == "unknown"
    assert result["sms"] == {
        "should_send": False,
        "recipients": [],
        "title": "",
        "text": "",
    }
    master.fail_link = False
    recovered = await flow.run({**BODY, "message": TEXT})
    assert recovered["status"] == "completed"
    assert recovered["sms"]["recipients"] == ["01000001000"]
    assert len(writes) == 2 and master.creates == ["member", "guardian"]
    assert master.installs == [(17, 5, "집")]


@pytest.mark.asyncio
async def test_existing_guardian_conflict_stops_before_side_effects(scenario):
    master, _, writes = scenario
    master.guardians[1] = {
        "id": 1,
        "mobile": "01000001000",
        "full_name": "다른이",
        "wards": [],
    }
    assert (await flow.run({**BODY, "message": TEXT}))["status"] == "blocked"
    assert not writes and not master.creates


@pytest.mark.parametrize(
    "old,new",
    [
        ("330925-2", "330925-1"),
        ("00200089", ""),
        ("광명시", "서울시"),
        ("330925-2", "330925-2123456"),
        ("010-0000-1000", "주소없음"),
        ("김바다", ""),
        ("가입자: 김하늘", "가입자: 김하늘\n가입자: 김바다"),
    ],
)
def test_ambiguous_or_invalid_consent(old, new):
    with pytest.raises(ValueError):
        parse_consent(TEXT.replace(old, new), "삼", BODY["received_date"], TODAY)


def test_template_uses_full_installation_guide():
    form = parse_consent(TEXT, "삼", BODY["received_date"], TODAY)
    text = message_text(form)
    assert form.road == "광명시 가상로101번길 12-10" and form.detail == "B05호"
    for fragment in (
        "광명시",
        "02-2680-2556",
        "play.google.com",
        "apps.apple.com",
        "youtu.be",
        "pf.kakao.com",
    ):
        assert fragment in text
    assert len(text.encode("euc-kr")) <= 2000


@pytest.mark.asyncio
async def test_new_master_subscriber_uses_reviewed_address_without_juso_key(
    scenario, monkeypatch
):
    master, _, _ = scenario
    monkeypatch.delenv("AX768_JUSO_API_KEY")

    message = TEXT.replace(
        "광명시 가상로 101번길 12-10 B05호", "영덕군 강구면 가상길 48-11 B05호"
    )
    for _ in range(2):
        result = await flow.graph.ainvoke({**BODY, "message": message})
        assert result["status"] == "completed", result["response"]
        assert result["receipts"]["member"]["verified"]
        assert result["sms"]["should_send"]
    assert master.creates == ["member", "guardian"]
    assert master.ward["address"] == "영덕군 강구면 가상길 48-11"
    assert master.ward["detailed_address"] == "B05호"


@pytest.mark.asyncio
async def test_existing_master_identity_and_relationship_preserved(
    scenario, monkeypatch
):
    master, _, _ = scenario
    master.ward = {
        "id": 5,
        "full_name": "김하늘",
        "address": "경기도 광명시 가상로101번길 12-10 (가상동)",
        "detailed_address": "B05호",
        "mobile": "010-0000-2000",
        "general_notes": "기존 이력",
        "devices": [],
    }
    master.guardians[9] = {
        "id": 9,
        "full_name": "김바다",
        "mobile": "01000001000",
        "wards": [{"id": 5, "relation": "딸"}, {"id": 42, "relation": "딸"}],
    }
    monkeypatch.delenv("AX768_JUSO_API_KEY")
    result = await flow.run({**BODY, "message": TEXT})
    assert result["status"] == "completed", result["response"]
    assert (
        not master.creates
        and master.ward["general_notes"] == "기존 이력"
        and len(master.guardians[9]["wards"]) == 2
    )
    assert result["sms"]["recipients"] == ["01000001000"]
    assert master.installs == [(17, 5, "집")]


@pytest.mark.asyncio
@pytest.mark.parametrize("area", ["영덕군", "울진군", "광명시"])
@pytest.mark.parametrize("existing_match", [False, True])
async def test_same_name_subscribers_are_selected_by_address(
    scenario, area, existing_match
):
    master, books, writes = scenario
    message = TEXT.replace("330925-2", "420415").replace(
        "광명시 가상로 101번길 12-10 B05호", f"{area} 가상로 137-1"
    )
    form = parse_consent(message, BODY["manager"], BODY["received_date"], TODAY)
    cfg = shared.REGIONS[form.region]
    await sheets.plan_roster(
        None, None, form, "123456789012345", inventory_assigned=False
    )
    roster = books[cfg.roster_gid]
    original_cells = {}
    for offset, number in enumerate(("137", "137-2")):
        row, pk = cfg.start + offset, 40 + offset
        address = f"{area} 가상로 {number}"
        original_cells.update(
            {f"{cfg.name}{row}": form.name, f"{cfg.address}{row}": address}
        )
        master.other_wards[pk] = {
            "id": pk,
            "full_name": form.name,
            "address": address,
            "detailed_address": "",
            "mobile": "010-0000-9999",
            "devices": [],
        }
    roster.update(original_cells)
    originals = deepcopy(master.other_wards)
    target_row = cfg.start + 2
    if existing_match:
        # Place the matching roster row before another same-name subscriber.
        target_row = cfg.start + 1
        last_row = cfg.start + 2
        for col in (cfg.name, cfg.address):
            original_cells[f"{col}{last_row}"] = original_cells.pop(
                f"{col}{target_row}"
            )
        roster.update(original_cells)
        roster.update(
            {
                f"{cfg.name}{target_row}": form.name,
                f"{cfg.address}{target_row}": form.address,
            }
        )
        master.ward = {
            "id": 5,
            "full_name": form.name,
            "address": form.road,
            "detailed_address": "",
            "mobile": "010-0000-2000",
            "devices": [],
        }

    for _ in range(2):
        result = await flow.graph.ainvoke({**BODY, "message": message})
        assert result["status"] == "completed", result["response"]
        assert result["receipts"]["roster"]["rows"] == [target_row]
        assert result["receipts"]["member"]["rows"] == [5]

    assert all(roster[cell] == value for cell, value in original_cells.items())
    assert master.other_wards == originals
    assert roster[f"{cfg.address}{target_row}"] == form.address
    assert roster[f"F{target_row}"] == "여"
    assert master.ward["address"] == form.road
    assert master.creates == (
        ["guardian"] if existing_match else ["member", "guardian"]
    )
    assert master.installs == [(17, 5, "집")]
    assert writes == [cfg.roster_gid, cfg.inventory_gid]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "override,reason",
    [
        ({"H6": "다른가입자"}, "다른 가입자"),
        ({"C6": "00999999"}, "한 개"),
        ({"C7": "00200089"}, "한 개"),
        ({"D6": "1234"}, "IMEI"),
    ],
)
async def test_inventory_conflict_blocks_before_writes(scenario, override, reason):
    master, books, writes = scenario
    cfg = shared.REGIONS["광명"]
    parsed = parse_consent(TEXT, "삼", BODY["received_date"], TODAY)
    await shared.inventory_table(None, None, parsed.region)
    books[cfg.inventory_gid].update(override)
    result = await flow.run({**BODY, "message": TEXT})
    assert result["status"] == "blocked" and not writes and not master.creates
    assert reason in result["receipts"]["inventory"]["reason"]
    assert not result["sms"]["should_send"]


@pytest.mark.asyncio
async def test_yeongdeok_returned_serial_can_be_reinstalled_and_replayed(scenario):
    master, books, writes = scenario
    message = TEXT.replace("00200089", "00102746").replace(
        "광명시 가상로 101번길 12-10 B05호", "영덕군 강구면 가상길 48-11"
    )
    form = parse_consent(message, BODY["manager"], BODY["received_date"], TODAY)
    master.devices[0]["sn"] = form.serial
    cfg = shared.REGIONS[form.region]
    await shared.inventory_table(None, None, form.region)
    inventory = books[cfg.inventory_gid]
    inventory.update({"C6": form.serial, "E6": "이전 설치자", "L6": "인수 기록"})
    await sheets.plan_roster(
        None, None, form, inventory["D6"], inventory_assigned=False
    )
    roster = books[cfg.roster_gid]
    returned = {
        "C6": "이전가입자",
        "H6": "가상길 1",
        "Y6": form.serial,
        "Z6": inventory["D6"],
        "AE6": "회수완료",
    }
    roster.update(returned)
    for _ in range(2):
        result = await flow.graph.ainvoke({**BODY, "message": message})
        assert result["status"] == "completed", result["response"]
        assert result["receipts"]["roster"]["rows"] == [7]
        assert result["sms"]["recipients"] == [form.guardians[0].mobile]
    assert all(roster[cell] == value for cell, value in returned.items())
    assert (roster["C7"], roster["Y7"], roster["Z7"]) == (
        form.name,
        form.serial,
        inventory["D6"],
    )
    assert (inventory["E6"], inventory["H6"], inventory["I6"], inventory["L6"]) == (
        form.manager,
        form.name,
        form.guardians[0].name,
        "인수 기록",
    )
    assert writes == [cfg.roster_gid, cfg.inventory_gid]
    assert master.creates == ["member", "guardian"]


@pytest.mark.asyncio
async def test_existing_guardian_is_linked_after_home_installation(scenario):
    master, _, _ = scenario
    master.guardians[9] = {
        "id": 9,
        "full_name": "김바다",
        "mobile": "010-0000-1000",
        "wards": [{"id": 42, "relation": "아들"}],
    }
    result = await flow.run({**BODY, "message": TEXT})
    assert result["receipts"]["member"]["verified"]
    assert master.creates == ["member"]
    assert master.installs == [(17, 5, "집")]
    assert master.guardians[9]["wards"] == [
        {"id": 42, "relation": "아들"},
        {"id": 5, "relation": "딸"},
    ]


@pytest.mark.asyncio
async def test_unpadded_master_and_signal_complete_and_replay(scenario):
    master, _, writes = scenario
    master.devices[0]["sn"] = "200089"
    for _ in range(2):
        result = await flow.run({**BODY, "message": TEXT})
        assert result["status"] == "completed", result["response"]
        assert result["signal_status"] == "confirmed"
        assert result["receipts"]["member"]["verified"]
    assert master.installs == [(17, 5, "집")]
    assert master.creates == ["member", "guardian"]
    assert len(writes) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "devices",
    [
        [],
        [{"id": 17, "sn": "00200089", "imei": "123456789012345", "ward": {"id": 99}}],
        [{"id": 17, "sn": None, "imei": "123456789012345", "ward": None}],
        [{"id": 17, "sn": "0089", "imei": "123456789012345", "ward": None}],
        [{"id": 17, "sn": None, "imei": "123456789012345", "ward": {"id": 99}}],
        [{"id": 17, "sn": "00000089", "imei": "123456789012345", "ward": None}],
        [
            {"id": n, "sn": None, "imei": "123456789012345", "ward": None}
            for n in (17, 18)
        ],
        [
            {"id": n, "sn": "00200089", "imei": "123456789012345", "ward": None}
            for n in (17, 18)
        ],
    ],
)
async def test_unavailable_master_device_stops_before_registration(scenario, devices):
    master, _, writes = scenario
    master.devices = devices
    result = await flow.run({**BODY, "message": TEXT})
    assert result["receipts"]["member"]["status"] == "blocked"
    assert master.device_queries == ["00200089", "200089"]
    assert not writes and not master.creates and not master.installs
    assert not result["sms"]["should_send"]


@pytest.mark.asyncio
@pytest.mark.parametrize("master_fields", [{}, {"imei": "123456789012399"}])
async def test_master_device_selected_by_full_serial(scenario, master_fields):
    master, _, writes = scenario
    master.devices = [
        {"id": 17, "sn": "00200089", "ward": None, **master_fields},
        {"id": 18, "sn": "", "imei": "123456789012345", "ward": None},
    ]
    for _ in range(2):
        result = await flow.graph.ainvoke({**BODY, "message": TEXT})
        assert result["status"] == "completed", result["response"]
        assert result["receipts"]["member"]["verified"] and result["sms"]["should_send"]
    assert master.installs == [(17, 5, "집")]
    assert master.devices[0]["ward"] == {"id": 5}
    assert master.devices[1]["ward"] is None
    assert set(master.device_queries) == {"00200089", "200089"}
    assert len(writes) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["wrong_place", "lost_ack"])
async def test_master_install_must_be_verified_before_linking_guardians(
    scenario, monkeypatch, outcome
):
    master, _, _ = scenario
    install = master.install

    async def incomplete_install(device_id, member_id, place):
        await install(device_id, member_id, place)
        if outcome == "lost_ack":
            raise TimeoutError()
        master.ward["devices"][0]["place"] = "다른 장소"

    monkeypatch.setattr(master, "install", incomplete_install)
    body = {**BODY, "message": TEXT}
    result = await flow.run(body)
    assert result["receipts"]["member"]["status"] == "unknown"
    assert not result["sms"]["should_send"] and not master.guardians
    if outcome == "lost_ack":
        recovered = await flow.run(body)
        assert recovered["status"] == "completed" and recovered["sms"]["should_send"]
        assert master.installs == [(17, 5, "집")]


@pytest.mark.asyncio
async def test_inventory_claim_during_master_preflight_blocks_roster_write(
    scenario, monkeypatch
):
    master, books, writes = scenario

    original = flow.preflight

    async def claim(*args):
        result = await original(*args)
        books[shared.REGIONS["광명"].inventory_gid]["H6"] = "다른가입자"
        return result

    monkeypatch.setattr(flow, "preflight", claim)
    result = await flow.run({**BODY, "message": TEXT})
    assert result["receipts"]["inventory"]["status"] == "blocked"
    assert not writes and not master.creates


@pytest.mark.asyncio
async def test_master_create_endpoints_accept_created_responses():
    import json

    from ax_integrations.ansimk_members import AnsimkMembersClient

    calls = []

    def server(req):
        calls.append((req.method, req.url.path, json.loads(req.content)))
        return httpx.Response(201, json={"data": {"id": 10}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as http:
        client = AnsimkMembersClient(http, "unused")
        await client.create_member({"full_name": "김하늘"})
        await client.create_guardian("김바다", "01000001000")
        await client.link_guardian(10, 20, "딸")
    assert calls == [
        ("POST", "/api/admin/wards/create/", {"full_name": "김하늘"}),
        (
            "POST",
            "/api/admin/guardians/create/",
            {"full_name": "김바다", "mobile": "01000001000"},
        ),
        (
            "POST",
            "/api/admin/guardians/10/wards/add/",
            {"ward_id": 20, "relation": "딸"},
        ),
    ]


def test_six_digit_birthday_and_gender_from_unified_message():
    consent = TEXT.replace("330925-2", "430303").replace(
        "광명시 가상로 101번길 12-10 B05호", "영덕군 강구면 가상길 48-11"
    )
    form = parse_consent(consent, "박오수", TODAY.isoformat(), TODAY)
    assert (form.manager, form.received, form.birth, form.gender, form.region) == (
        "박오수",
        TODAY,
        date(1943, 3, 3),
        "F",
        "영덕",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, "confirmed"),
        ({"connected": False}, "disconnected"),
        ({"fresh": False}, "unverified"),
        ({"imei": "other"}, "unverified"),
        ({"sn": "00000001"}, "unverified"),
        (None, "unverified"),
    ],
)
async def test_signal_gates_registration(scenario, monkeypatch, overrides, expected):
    monkeypatch.setattr(flow, "SIGNAL_RETRY_WINDOW", 0.12)
    calls = []

    async def ping(self, imei):
        calls.append(imei)
        if overrides is None:
            raise TimeoutError()
        return {
            "imei": imei,
            "sn": "00200089",
            "connected": True,
            "fresh": True,
            **overrides,
        }

    monkeypatch.setattr(flow.AnsimkClient, "ping", ping)
    output = await flow.run({**BODY, "message": TEXT})
    expected_calls = 1 if expected == "confirmed" else 4
    assert calls == ["123456789012345"] * expected_calls
    if expected == "confirmed":
        assert output["status"] == "completed" and output["sms"]["should_send"]
    else:
        master, _, writes = scenario
        assert output["status"] == "blocked" and not output["sms"]["should_send"]
        assert not writes and not master.creates
    assert output["signal_status"] == expected
    blocked = await flow.run({**BODY, "message": "신규설치"})
    assert blocked["signal_status"] == "not_checked" and len(calls) == expected_calls


@pytest.mark.asyncio
@pytest.mark.parametrize("confirmed_on", [2, 3, 4, None])
async def test_three_signal_retries_share_one_window(monkeypatch, confirmed_on):
    loop = asyncio.get_running_loop()
    calls = []
    assert flow.SIGNAL_RETRY_WINDOW == 10
    window = 0.30
    monkeypatch.setattr(flow, "SIGNAL_RETRY_WINDOW", window)

    async def ping(self, imei):
        calls.append(loop.time())
        if len(calls) == 1:
            raise TimeoutError()
        if len(calls) == confirmed_on:
            return {"imei": imei, "sn": "00200089", "connected": True, "fresh": True}
        await asyncio.sleep(2)  # A stalled retry must leave time for its successors.

    monkeypatch.setattr(flow.AnsimkClient, "ping", ping)
    outcome = await flow.installation_signal("123456789012345", "00200089")
    assert outcome == ("confirmed" if confirmed_on else "unverified")
    assert len(calls) == (confirmed_on or 4)
    assert calls[1] - calls[0] < window / 3
    assert calls[-1] - calls[0] < window
    assert loop.time() - calls[0] < window + 0.1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "serial", ["1", "12", "208", "2208", "02208", "300311", "0300311", "00300311"]
)
async def test_padded_input_registers_exact_device_and_repeats(scenario, serial):
    master, books, writes = scenario
    padded = serial.zfill(8)
    cfg = shared.REGIONS["광명"]
    await shared.inventory_table(None, None, "광명")
    books[cfg.inventory_gid].update(
        C6=padded, C7="1" + padded[1:], D7="123456789012346"
    )
    master.devices[0]["sn"] = padded
    for value in (serial, padded):
        result = await flow.graph.ainvoke(
            {**BODY, "message": TEXT.replace("00200089", value)}
        )
        assert result["status"] == "completed", result["response"]
        assert all(r["verified"] for r in result["receipts"].values())
    assert books[cfg.roster_gid][f"{cfg.serial}{cfg.start}"] == padded
    assert master.ward["devices"] == [{"id": 17, "sn": padded, "place": "집"}]
    assert master.installs == [(17, 5, "집")]
    assert writes == [cfg.roster_gid, cfg.inventory_gid]
    assert "H7" not in books[cfg.inventory_gid]
