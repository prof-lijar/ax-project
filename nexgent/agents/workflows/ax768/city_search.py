"""Ordered, read-only lookup across the three operator-approved user rosters."""

from dataclasses import dataclass

from ax_integrations.google_sheets import GoogleSheetsClient, SheetsError
from ax_integrations.sheets_person import search_person


@dataclass(frozen=True)
class UserSheet:
    alias: str
    city: str
    spreadsheet_id: str
    sheet_id: int
    name_column: str
    address_column: str
    start_row: int


ULJIN_ROSTER_ID = "1_jIWvIxH__3WinUn82FIxqIHElAM3EO6OLVAeLpp8WA"

ULJIN_ROSTER = UserSheet(
    "uljin-users",
    "울진군",
    ULJIN_ROSTER_ID,
    177570717,
    "C",
    "H",
    6,
)

USER_SHEETS = (
    ULJIN_ROSTER,
    UserSheet(
        "gwangmyeon-users",
        "광명시",
        "1jHgf86aiSqytxSfdQVkQNnIPqFGJhCEGBiJkcNgC6z4",
        376256673,
        "D",
        "G",
        4,
    ),
    UserSheet(
        "yeongdeok-users",
        "영덕군",
        "1D9Ya4A86UEDyvKC4PozAAI_HyTGfF78otqkAu-Ja9qk",
        2024273886,
        "C",
        "H",
        6,
    ),
)


async def search_user_sheets(http, token_provider, action):
    attempts = []
    reviewed = None
    base = {
        "name": action.name,
        "query": action.address,
        "attempts": attempts,
        "city": None,
        "sheet_alias": None,
        "selected_row": None,
    }
    for target in USER_SHEETS:
        client = GoogleSheetsClient(target.spreadsheet_id, token_provider, client=http)
        try:
            result = await search_person(
                client,
                sheet_id=target.sheet_id,
                name=action.name,
                address=action.address,
                name_column=target.name_column,
                address_column=target.address_column,
                start_row=target.start_row,
                region=target.city.removesuffix("시").removesuffix("군"),
            )
        except (SheetsError, ValueError) as exc:
            attempts.append(
                {
                    "sheet_alias": target.alias,
                    "city": target.city,
                    "status": "failed",
                    "error": str(exc),
                }
            )
            return {**base, "status": "failed", "error": f"{target.alias}: {exc}"}
        attempts.append(
            {
                "sheet_alias": target.alias,
                "city": target.city,
                "status": result["status"],
            }
        )
        if result["status"] == "found":
            if reviewed is not None:
                return {
                    **base,
                    "status": "failed",
                    "error": "여러 지역 명부에 일치하는 주소가 있습니다. 상세 주소를 확인해 주세요.",
                }
            hit = {
                **base,
                **result,
                "city": target.city,
                "sheet_alias": target.alias,
                "spreadsheet_id": target.spreadsheet_id,
                "sheet_url": f"https://docs.google.com/spreadsheets/d/{target.spreadsheet_id}/edit#gid={target.sheet_id}&range=A{result['selected_row']}",
            }
            if not result.get("address_correction"):
                return hit
            reviewed = hit
    if reviewed is not None:
        return reviewed
    return {**base, "status": "not_found"}


def result_message(result):
    query = f"{result['name']} / {result['query']}"
    if result["status"] == "failed":
        return (
            f"'{query}' 조회 중 오류가 발생하여 검색을 중단했습니다. {result['error']}"
        )
    if result["status"] == "not_found":
        return f"'{query}' 이름과 주소가 같은 행을 울진군 → 광명시 → 영덕군 명부에서 찾지 못했습니다."
    return (
        f"'{query}' 일치: {result['city']} 사용자 ({result['sheet_alias']}). "
        f"'{result['sheet_title']}' 최신 일치 행: {result['selected_row']}행.\n"
        f"{result['sheet_url']}"
    )
