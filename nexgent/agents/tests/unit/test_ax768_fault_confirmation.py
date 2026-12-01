import re
from datetime import date

import pytest
from ax_integrations.google_sheets import SheetsError

from workflows.ax768 import fault_confirmation as flow
from workflows.ax768.collection_sheets import REGIONS

DAY = "2026-10-01"
SOURCE = [
    "유심",
    "전화",
    2208,
    "IMEI",
    "설치자",
    45001,
    "완료",
    "가입자",
    "보호자",
    "관계",
    "연락처",
]
BODY = {
    "fault_version": "1",
    "message": "고장확인/2208/통신",
    "manager": "삼",
    "received_date": DAY,
}


class Table:
    start = 2
    end = 8

    def __init__(self, gid, client):
        self.gid = gid
        self.title = "'고장 기기'"
        self.rows = {}
        self.client = client

    async def initialize(self):
        pass

    async def matching_rows(self, column, predicate):
        assert column == "C"
        return [
            r
            for r, data in self.rows.items()
            if data[2] != "" and predicate(str(data[2]))
        ]

    async def cells(self, cells):
        return {key: self.rows[int(key[1:])][2] for key in cells}

    async def read(self, ranges, render):
        assert render in ("FORMULA", "UNFORMATTED_VALUE")
        first, start, last, end = re.fullmatch(
            r"([A-Z])(\d+):([A-Z])(\d+)", ranges[0]
        ).groups()
        return [
            [
                self.rows.get(r, [])[ord(first) - 65 : ord(last) - 64]
                for r in range(int(start), int(end) + 1)
            ]
        ]


def rule(*choices):
    return {
        "dataValidation": {
            "condition": {
                "type": "ONE_OF_LIST",
                "values": [{"userEnteredValue": s} for s in choices],
            }
        }
    }


class Workbook:
    def __init__(self):
        self.sources = {
            region: Table(cfg.inventory_gid, self)
            for region, cfg in REGIONS.items()
        }
        self.target = Table(flow.FAULT_GID, self)
        self.applied = []
        self.lost = False
        self.target.rows[2] = [
            "",
            "기존",
            5050,
        ]  # A is blank, but this row is occupied.
        self.target.rows[3] = [""] * 16 + ['=IF(TRUE,"","")']
        self.sources["울진"].rows[5] = SOURCE[:]

    async def _request(self, method, suffix="", **kwargs):
        if method == "GET":
            rules = [
                rule(*flow.CATEGORIES.values()),
                {},
                rule("정춘삼", "이지헌", "박경자"),
                {},
                {},
                rule(*REGIONS),
            ]
            return {
                "sheets": [
                    {
                        "properties": {"sheetId": flow.FAULT_GID},
                        "data": [
                            {
                                "startRow": int(re.search(r"!M(\d+)", area)[1]) - 1,
                                "rowData": [
                                    {"values": rules if "!M2:" in area else [rules[0]]}
                                ],
                            }
                            for area in kwargs["params"]["ranges"]
                        ],
                    }
                ]
            }
        assert method == "POST" and suffix == ":batchUpdate"
        requests = kwargs["json"]["requests"]
        self.applied.append(requests)
        cp = next(r["copyPaste"] for r in requests if "copyPaste" in r)
        src, dst = cp["source"], cp["destination"]
        assert cp["pasteType"] == "PASTE_VALUES" and dst["sheetId"] == flow.FAULT_GID
        assert dst["startColumnIndex"] == src["startColumnIndex"] == 0
        assert dst["endColumnIndex"] == src["endColumnIndex"] == 11
        table = next(t for t in self.sources.values() if t.gid == src["sheetId"])
        saved = self.target.rows[dst["startRowIndex"] + 1] = (
            table.rows[src["startRowIndex"] + 1][:] + [""] * 7
        )
        for item in requests:
            if "updateCells" not in item:
                continue
            update = item["updateCells"]
            cell = update["rows"][0]["values"][0]["userEnteredValue"]
            assert update["range"]["sheetId"] == self.target.gid
            saved[update["range"]["startColumnIndex"]] = next(iter(cell.values()))
        if self.lost:
            raise SheetsError("저장 응답 누락")


@pytest.fixture
def book(monkeypatch):
    fixture = Workbook()

    async def source(http, token, region):
        return fixture.sources[region]

    monkeypatch.setattr("workflows.ax768.collection_sheets.inventory_table", source)
    monkeypatch.setattr(
        flow, "table_for", lambda http, token, book, gid, start, layout: fixture.target
    )
    monkeypatch.setattr(
        flow, "auth_settings", lambda: (lambda _: None, "TEST_FAULT_TOKEN")
    )
    monkeypatch.setenv("TEST_FAULT_TOKEN", "fixture")
    return fixture


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "region,manager,expected",
    [
        ("울진", "삼", "정춘삼"),
        ("영덕", "영덕꽃집", "이지헌"),
        ("광명", "박경자", "박경자"),
    ],
)
async def test_copy_region_register_and_verified_replay(
    book, region, manager, expected
):
    source = book.sources["울진"].rows.pop(5)
    book.sources[region].rows[5] = source
    request = {**BODY, "manager": manager}
    for _ in range(2):
        result = await flow.graph.ainvoke(request)
        assert result["status"] == "completed", result["response"]
        assert result["receipts"]["fault"]["rows"] == [4]
        assert result["region"] == region
    assert book.sources[region].rows[5] == SOURCE
    assert len(book.applied) == 1
    assert book.target.rows[2] == ["", "기존", 5050]
    assert book.target.rows[4] == [
        *SOURCE,
        "통신",
        "통신불량",
        expected,
        expected,
        (date.fromisoformat(DAY) - date(1899, 12, 30)).days,
        "",
        region,
    ]
    rules = [
        r["setDataValidation"]["range"]["startColumnIndex"]
        for r in book.applied[0]
        if "setDataValidation" in r
    ]
    assert rules == [14, 17]


@pytest.mark.asyncio
async def test_sheet_example_collision_and_full_serial_recovery(book):
    book.sources["영덕"].rows[6] = [*SOURCE[:2], 102208, *SOURCE[3:]]
    result = await flow.run(BODY)
    assert "00002208" in result["response"] and "00102208" in result["response"]
    assert result["status"] == "blocked" and not book.applied
    exact = await flow.run(
        {**BODY, "message": "고장확인/00102208/움직임/움직임센서고장"}
    )
    assert exact["region"] == "영덕" and book.target.rows[4][11:13] == [
        "움직임센서고장",
        "움직임센서불량",
    ]


@pytest.mark.asyncio
async def test_lost_response_does_not_duplicate(book):
    book.lost = True
    result = await flow.run(BODY)
    assert (
        result["status"] == "failed"
        and result["receipts"]["fault"]["status"] == "unknown"
    )
    assert (await flow.run(BODY))["status"] == "completed"
    assert len(book.applied) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        {"message": "고장확인/9999/통신"},
        {"manager": "미등록"},
        {"received_date": "2026-02-31"},
        {"received_date": "2099-01-01"},
        {"fault_version": "0"},
    ],
)
async def test_invalid_or_missing_does_not_write(book, change):
    result = await flow.run({**BODY, **change})
    assert result["status"] == "blocked" and not book.applied


@pytest.mark.asyncio
async def test_concurrent_writer_cannot_claim_same_row(book):
    with flow.register_lock():
        assert (await flow.run(BODY))["status"] == "blocked"
    assert not book.applied


@pytest.mark.parametrize(
    "message,reason,category",
    [
        ("[삼] [오후 1:30] 고장확인/2208/통신", "통신", "통신불량"),
        (
            "고장확인\nS/N: 2208\n고장 영역: 움직임\n사유: 움직임센서고장",
            "움직임센서고장",
            "움직임센서불량",
        ),
        ("고장 확인/2208/조도", "조도", "조도센서불량"),
        ("고장확인/2208/온도", "온도", "온습도센서불량"),
        ("고장확인/2208/습도", "습도", "온습도센서불량"),
    ],
)
def test_category_and_ocr(message, reason, category):
    assert flow.parse_fault(message) == ("2208", reason, category)


@pytest.mark.parametrize(
    "message",
    [
        "기기회수/2208/통신",
        "고장확인/2208/취소/통신",
        "고장확인/2208/전원",
        "고장확인/2208/통신/조도",
        "고장확인/22O8/통신",
        "고장확인/2208/통신\n고장확인/2209/통신",
    ],
)
def test_unknown_conflicting_or_ambiguous_input(message):
    with pytest.raises(ValueError):
        flow.parse_fault(message)


@pytest.mark.asyncio
async def test_existing_report_with_damaged_copy_requires_review(book):
    assert (await flow.run(BODY))["status"] == "completed"
    book.target.rows[4][7] = "다른 가입자"
    retry = await flow.run(BODY)
    assert retry["status"] == "blocked" and not retry["receipts"]["fault"]["verified"]
    assert len(book.applied) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "signal,seconds,expected",
    [
        ("confirmed", 15, "completed"),
        ("unverified", 160, "blocked"),
        ("disconnected", 179, "blocked"),
        ("disconnected", 180, "completed"),
    ],
)
async def test_kakao_fault_signal_and_verified_register(
    book, monkeypatch, signal, seconds, expected
):
    imei = book.sources["울진"].rows[5][3] = "123456789012345"

    async def observe(device_imei, serial, *, fault):
        assert (device_imei, serial, fault) == (imei, "00002208", True)
        assert not book.applied
        return {
            "signal_status": signal,
            "signal_checks": 13,
            "signal_window_seconds": seconds,
        }

    monkeypatch.setattr(flow, "observe_signal", observe)
    result = await flow.graph.ainvoke(
        {
            **BODY,
            "message": "고장확인/2208",
            "source": "kakao",
            "kakao_version": "1",
        }
    )
    assert (result["status"], result["serial"], result["subscriber_name"]) == (
        expected,
        "00002208",
        "가입자",
    )
    rec = result["receipts"]["fault"]
    if expected == "completed" and signal == "disconnected":
        assert rec["verified"] and rec["status"] == "updated" and rec["rows"] == [4]
        assert book.target.rows[4][11:15] == [
            "3분 연속 통신 신호 미확인",
            "통신불량",
            "정춘삼",
            "정춘삼",
        ]
    else:
        assert not book.applied
        assert rec["verified"] is (signal == "confirmed")
