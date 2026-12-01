"""Collection roster columns and live installation-count policy from scenario H17."""

from dataclasses import dataclass
from math import isfinite

from ax_integrations.google_sheets import GoogleSheetsClient


@dataclass(frozen=True)
class RosterPolicy:
    status_gid: int
    count_cell: str
    installed: str
    collected: str
    received: str
    received_header: str


POLICIES = {
    "울진": RosterPolicy(1555522140, "L34", "AD", "AF", "AR", "회수(확인)날짜"),
    "영덕": RosterPolicy(1741143360, "L29", "AC", "AE", "AM", "회수날짜"),
}


async def installation_count(http, token, book, region):
    policy = POLICIES[region]
    client = GoogleSheetsClient(book, token, client=http)
    metadata = await client.metadata()
    tabs = [
        sheet["properties"]
        for sheet in metadata.get("sheets", [])
        if sheet.get("properties", {}).get("sheetId") == policy.status_gid
    ]
    if len(tabs) != 1 or tabs[0].get("title") != "실시간 설치 현황":
        raise ValueError("실시간 설치 현황 탭을 확인해 주세요.")
    result = await client._request(
        "GET",
        "/values:batchGet",
        params={
            "ranges": [f"'실시간 설치 현황'!{policy.count_cell}"],
            "valueRenderOption": "UNFORMATTED_VALUE",
        },
    )
    ranges = result.get("valueRanges", [])
    values = ranges[0].get("values", []) if len(ranges) == 1 else []
    value = values[0][0] if len(values) == 1 and len(values[0]) == 1 else None
    if (
        type(value) not in (int, float)
        or not isfinite(value)
        or value < 0
        or int(value) != value
    ):
        raise ValueError(
            f"실시간 설치 현황 {policy.count_cell}의 설치 수를 확인해 주세요."
        )
    return int(value)
