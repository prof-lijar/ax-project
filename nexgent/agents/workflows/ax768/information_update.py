"""Information update: one roster identity, all matching AS cases, member history."""

import asyncio
import re
from datetime import date
from functools import partial
from typing import Literal, NotRequired, TypedDict

import httpx
from ax_integrations.address_correction import correct_roster_address
from ax_integrations.address_review import AddressReviewError
from ax_integrations.ansimk_members import (
    AnsimkMembersClient,
    MembersError,
    MembersRejected,
)
from ax_integrations.chat import ModelRequestError
from ax_integrations.google_sheets import GoogleSheetsClient, SheetsError
from ax_integrations.subscriber_identity import SubscriberIdentityError
from langgraph.graph import END, START, StateGraph

from workflows.ax768.as_update import korea_today
from workflows.ax768.city_search import USER_SHEETS
from workflows.ax768.collection_sheets import inventory_table
from workflows.ax768.graph import person_sheets_client
from workflows.ax768.information_address import verify_new_address
from workflows.ax768.information_roster_review import (
    plausible_old_address,
    review_roster_identity,
)
from workflows.ax768.information_policy import (
    GuardianChange,
    InformationPlan,
    KakaoInformationPlan,
    analyzed_kakao_plan,
    map_sheet_edits,
    normalize_birthday,
    note_for,
    phone,
    prepare_plan,
    valid_phone,
)
from workflows.ax768.information_sheets import (
    AS_LAYOUT,
    LAYOUTS,
    Table,
    col_letter,
    describe_changes,
    matching_roster_rows,
    resolve_roster,
    roster_changes,
    same_name,
    select_as,
)
from workflows.ax768.installation_consent import Guardian, formatted_phone
from workflows.ax768.issue_summary import after_kakao_run, summarize_issue
from workflows.ax768.member_address import (
    roster_address_matches,
)
from workflows.ax768.member_identity import matching_members
from workflows.ax768.member_note import identity, notes_of
from workflows.ax768.new_installation_master import positive_id, register_guardian
from workflows.ax768.new_installation_sms import guardian_guide
from workflows.ax768.request_parser import REGISTERED_NAME, ROAD, kakao_request
from workflows.ax768.workflow_lock import workflow_lock

STAGES = ("roster", "inventory", "as_update", "member_note")


class Input(TypedDict):
    information_version: Literal["2"]
    kakao_version: NotRequired[Literal["1"]]
    source: NotRequired[Literal["kakao"]]
    message: str


class State(Input, total=False):
    identity_review: dict
    roster_identity_review: dict
    address_correction: dict
    new_address_review: dict
    issue_summary: str
    region: Literal["울진", "영덕", "광명"] | None
    status: str
    response: str
    plan: dict
    context: dict
    receipts: dict
    subscriber_name: str
    addressee: str
    guardian_name: str
    sms: dict


def receipt(
    status="skipped",
    reason="앞 단계가 완료되지 않았습니다.",
    rows=None,
    changes=None,
    verified=False,
):
    return {
        "status": status,
        "reason": reason,
        "rows": rows or [],
        "changes": changes or [],
        "verified": verified,
    }


def stopped(state, stage, reason, dispatched=False):
    receipts = dict(state["receipts"])
    receipts[stage] = {
        **receipts[stage],
        "status": "unknown" if dispatched else "blocked",
        "reason": reason,
        "verified": False,
    }
    if dispatched:
        receipts[stage]["reason"] += (
            " 저장되었을 수 있으므로 재실행 전에 해당 기록을 확인해 주세요."
        )
    return {
        "status": "failed" if dispatched else "blocked",
        "response": receipts[stage]["reason"],
        "region": state.get("region"),
        "receipts": receipts,
    }


def tables(http, region):
    as_client = person_sheets_client(http)
    target = next(s for s in USER_SHEETS if s.city.startswith(region))
    roster = Table(
        GoogleSheetsClient(
            target.spreadsheet_id, as_client.token_provider, client=http
        ),
        target.sheet_id,
        target.start_row,
        LAYOUTS[region],
    )
    cases = Table(
        as_client, as_client.search_sheet_id, as_client.search_start_row, AS_LAYOUT
    )
    return roster, cases


def stage_failure_reason(error, phase):
    if isinstance(error, TimeoutError):
        detail = "처리 시간이 초과되었습니다."
    elif (
        isinstance(
            error,
            (SheetsError, MembersError, AddressReviewError, SubscriberIdentityError),
        )
        or type(error) is ValueError
    ):
        # Adapter errors are locally defined, not raw response bodies.
        detail = str(error)[:500]
        detail = detail.replace(
            "Google response exceeded the data limit; narrow the range",
            "시트 조회 응답이 허용 크기를 초과했습니다.",
        )
    else:
        # ValidationError/KeyError/TypeError may include raw input or records.
        detail = "입력 또는 시트 응답 형식을 확인하지 못했습니다."
    return f"{phase}: {detail}"


def master_birthday(requested, roster_old, member_old):
    """Resolve a short year using the verified existing Master birth century."""
    if not isinstance(member_old, str):
        raise MembersError("마스터페이지의 기존 생년월일을 확인해 주세요.")
    try:
        old = date.fromisoformat(member_old)
    except ValueError:
        raise ValueError("마스터페이지의 기존 생년월일을 확인해 주세요.") from None
    old_digits = str(roster_old or "").replace("-", "").replace(".", "").replace(" ", "")
    requested_digits = requested.replace("-", "")
    if old_digits not in {
        old.strftime("%y%m%d"),
        old.strftime("%Y%m%d"),
        requested_digits,
    }:
        raise ValueError("명부와 마스터페이지의 기존 생년월일이 다릅니다.")
    digits = requested_digits
    year = int(digits[:4]) if len(digits) == 8 else old.year // 100 * 100 + int(digits[:2])
    try:
        return date(year, int(digits[-4:-2]), int(digits[-2:])).isoformat()
    except ValueError:
        raise ValueError("마스터페이지 생년월일의 연도를 확인해 주세요.") from None


def master_gender(requested, roster_old, member_old):
    """Verify the old gender or an already-corrected roster before updating Master."""
    values = {"남": "M", "여": "F"}
    if requested not in values or member_old not in values.values():
        raise ValueError("마스터페이지의 기존 성별을 확인해 주세요.")
    if roster_old not in values or values[roster_old] not in {
        member_old,
        values[requested],
    }:
        raise ValueError("명부와 마스터페이지의 기존 성별이 다릅니다.")
    return values[requested]


def master_phone(requested, roster_old, member_old):
    """Require consistent contact evidence before updating a Master mobile."""
    if not all(isinstance(v, str) and valid_phone(v) for v in (requested, roster_old, member_old)):
        raise ValueError("명부와 마스터페이지의 기존 가입자 연락처를 확인해 주세요.")
    if phone(roster_old) not in {phone(member_old), phone(requested)}:
        raise ValueError("명부와 마스터페이지의 기존 가입자 연락처가 다릅니다.")
    return formatted_phone(phone(requested))


async def guardian_master_target(http, selected, region, change, old_phone, old_relation):
    """Resolve the guardian through the one matched subscriber before roster writes."""
    client = AnsimkMembersClient.from_env(http)
    await client.login()
    member, _ = await resolve_information_member(
        await client.search(selected["name"]), selected, region
    )
    before = await client.detail(member["member_id"])
    if identity(before) != member:
        raise ValueError("가입자 정보가 변경되었습니다.")
    candidates = []
    for item in await client.search_guardians(change.name):
        if same_name(str(item.get("full_name") or ""), change.name):
            detail = await client.guardian(item["id"])
            links = [w for w in detail.get("wards", []) if positive_id(w) == member["member_id"]]
            if len(links) == 1:
                candidates.append((detail, links[0]))
    if len(candidates) != 1:
        raise ValueError("가입자와 연결된 보호자를 한 명으로 확인하지 못했습니다.")
    guardian, link = candidates[0]
    if change.mode == "contact":
        if phone(str(guardian.get("mobile") or "")) not in {
            phone(old_phone), phone(change.phone)
        }:
            raise ValueError("명부와 마스터페이지의 보호자 연락처가 다릅니다.")
    elif link.get("relation") not in {old_relation, change.relationship}:
        raise ValueError("명부와 마스터페이지의 보호자 관계가 다릅니다.")
    return {"member_id": member["member_id"], "guardian_id": guardian["id"],
            "old_phone": guardian.get("mobile"), "old_relation": link.get("relation")}


async def guardian_inventory_targets(http, region, selected, guardian_name, old_phone, new_phone):
    table = await inventory_table(http, person_sheets_client(http).token_provider, region)
    rows = await table.matching_rows("H", lambda value: same_name(value, selected["name"]))
    if len(rows) > 20:
        raise ValueError("가입자의 기기 설치 기록이 너무 많습니다.")
    targets = {}
    for row in rows:
        before = await table.cells([f"H{row}", f"I{row}", f"K{row}"], "FORMULA")
        if not same_name(str(before[f"I{row}"]), guardian_name):
            continue
        if phone(str(before[f"K{row}"])) not in {phone(old_phone), phone(new_phone)}:
            raise ValueError("기기 시트와 명부의 기존 보호자 연락처가 다릅니다.")
        targets[row] = before
    return targets


async def find_roster(http, plan):
    """Visit approved rosters sequentially; never treat an error/ambiguity as absence."""
    strict = isinstance(plan, KakaoInformationPlan)
    guardian_lookup = bool(strict and plan.guardian and plan.guardian.mode in {"contact", "relation"})
    hits = []
    named = []
    regional_tables = []
    for region in ("울진", "광명", "영덕"):
        roster, cases = tables(http, region)
        try:
            await roster.initialize()
            regional_tables.append((region, roster, cases))
            if guardian_lookup:
                layout = roster.layout
                candidate_rows = set()
                for name_col, _, _ in layout.guardians:
                    candidate_rows.update(await roster.matching_rows(
                        name_col, lambda value: same_name(value, plan.name)
                    ))
                for row_number in sorted(candidate_rows):
                    columns = [layout.name, layout.address, layout.phone] + [
                        col for slot in layout.guardians for col in slot
                    ]
                    values = await roster.snapshot(row_number, columns)
                    slots = [slot for slot in layout.guardians
                             if same_name(str(values[f"{slot[0]}{row_number}"]), plan.name)]
                    if len(slots) != 1:
                        raise ValueError("동일 행의 보호자 성명이 여러 칸에 있어 중단했습니다.")
                    address = str(values[f"{layout.address}{row_number}"])
                    if not await roster_address_matches(plan.address, address, region):
                        continue
                    hits.append((region, roster, cases, {
                        "row": row_number,
                        "name": str(values[f"{layout.name}{row_number}"]),
                        "address": address,
                        "phone": str(values[f"{layout.phone}{row_number}"]),
                        "guardian_slot": slots[0],
                        "guardian_name": plan.name,
                    }))
                if len(hits) > 1:
                    raise ValueError("주소와 보호자 성명이 일치하는 가입자가 여러 명입니다.")
                continue
            if strict:
                rows = await roster.find(plan.name, include_test_prefix=True)
                named.extend((region, roster, cases, row) for row in rows)
                hits.extend(
                    [
                        (region, roster, cases, row)
                        for row in rows
                        if not plan.address
                        or await roster_address_matches(
                            plan.address, row["address"], region
                        )
                    ]
                )
                if len(hits) > 1:
                    raise ValueError(
                        "동명 가입자가 여러 명입니다. 기존 주소와 성명을 확인해 주세요."
                    )
                continue
            rows = await roster.find(plan.name)
            named.extend(
                (region, roster, cases, row)
                for row in rows
                if not plan.current_phone
                or phone(plan.current_phone) == phone(row["phone"])
            )
        except SheetsError as exc:
            raise SheetsError(stage_failure_reason(exc, f"{region} 명부")) from None
        candidates = await matching_roster_rows(plan, rows)
        if not candidates:
            continue
        try:
            await cases.initialize()
            as_rows = await cases.find(plan.name, information_only=True)
        except SheetsError as exc:
            raise SheetsError(stage_failure_reason(exc, "AS 시트")) from None
        selected = await resolve_roster(plan, candidates, as_rows)
        return region, roster, cases, selected, as_rows
    if not hits and plan.address:
        correction = await correct_roster_address(
            plan.address, [row["address"] for _, _, _, row in named], name=plan.name
        )
        if correction:
            hits = [
                entry
                for entry in named
                if entry[3]["address"] == correction["corrected"]
            ]
            if len(hits) != 1:
                raise ValueError(
                    "주소 오타에 해당하는 명부 행이 여러 개입니다. 상세 주소를 확인해 주세요."
                )
            hits[0][3]["address_correction"] = correction
    if not hits and strict and not guardian_lookup and plan.address:
        candidates = []
        for region, roster, cases in regional_tables:
            row_numbers = await roster.matching_rows(
                roster.layout.address,
                lambda value: plausible_old_address(plan.address, value),
            )
            if len(candidates) + len(row_numbers) > 12:
                raise ValueError(
                    "가입자 명부의 이름·주소 후보가 많습니다. 상세 주소를 확인해 주세요."
                )
            for row_number in row_numbers:
                columns = (roster.layout.name, roster.layout.address, roster.layout.phone)
                cells = await roster.cells([f"{col}{row_number}" for col in columns], "FORMATTED_VALUE")
                actual = {
                    "row": row_number,
                    "name": str(cells[f"{columns[0]}{row_number}"]),
                    "address": str(cells[f"{columns[1]}{row_number}"]),
                    "phone": str(cells[f"{columns[2]}{row_number}"]),
                }
                if not plausible_old_address(plan.address, actual["address"]):
                    raise SheetsError("검색 중 가입자 주소가 변경되어 중단했습니다.")
                candidates.append({
                    "id": len(candidates) + 1,
                    "region": region,
                    "roster": roster,
                    "cases": cases,
                    **actual,
                })
        reviewed = await review_roster_identity(plan.name, plan.address, candidates)
        if reviewed:
            candidate, reason = reviewed
            selected = {
                key: candidate[key]
                for key in ("row", "name", "address", "phone")
            }
            selected["roster_identity_review"] = {
                "reference_name": plan.name,
                "stored_name": selected["name"],
                "reference_address": plan.address,
                "stored_address": selected["address"],
                "reason": reason,
                "row": selected["row"],
                "region": candidate["region"],
            }
            if not await roster_address_matches(
                plan.address, selected["address"], candidate["region"]
            ):
                selected["address_correction"] = {
                    "original": plan.address,
                    "corrected": selected["address"],
                    "reason": reason,
                }
            hits = [(candidate["region"], candidate["roster"],
                     candidate["cases"], selected)]
    if hits:
        region, roster, cases, selected = hits[0]
        await cases.initialize()
        return (
            region,
            roster,
            cases,
            selected,
            await cases.find(selected["name"], information_only=True),
        )
    raise ValueError("세 지역 가입자 명부에서 일치하는 대상자를 찾지 못했습니다.")


async def roster_header_columns(roster):
    """Read actual group/detail headers; model output is limited to these columns."""
    width = getattr(roster, "width", 47)
    if not 1 <= width <= 47:
        raise ValueError("명부 컬럼 범위를 확인해 주세요.")
    (rows,) = await roster.read([f"A3:{col_letter(width)}4"])
    if not rows:
        raise ValueError("명부 컬럼 헤더를 확인해 주세요.")
    detail_row = rows[1] if len(rows) > 1 else []
    group = ""
    headers = {}
    for index in range(width):
        col = col_letter(index + 1)
        top = str(rows[0][index]) if index < len(rows[0]) else ""
        sub = str(detail_row[index]) if index < len(detail_row) else ""
        if top.strip():
            group = top.strip()
        if top.strip() or sub.strip():
            headers[col] = " ".join(
                part for part in (top.strip() or group if sub.strip() else top.strip(), sub.strip()) if part
            )
    return headers


async def plan_step(state):
    base = {
        "status": "running",
        "response": "",
        "receipts": {s: receipt() for s in STAGES},
        "context": {},
        "region": None,
    }
    if state.get("source") == "kakao":
        base.update(
            sms={"should_send": False, "recipients": [], "title": "", "text": ""},
            subscriber_name="",
            addressee="",
        )
    try:
        if state.get("information_version") != "2":
            raise ValueError("정보확인 워크플로 버전을 확인해 주세요.")
        async with asyncio.timeout(95):
            message = state.get("message", "")
            plan = (
                await analyzed_kakao_plan(
                    message,
                    sorted(
                        {value for layout in LAYOUTS.values() for value in layout.headers.values()}
                        | {"성별"}
                    ),
                )
                if kakao_request(state)
                else await prepare_plan(message)
            )
        return {**base, "plan": plan.model_dump()}
    except (ValueError, ModelRequestError, TimeoutError):
        return {
            **base,
            "status": "blocked",
            "response": "수정 요청을 확인하지 못했습니다. 한 가입자의 이름·기존 주소/번호와 수정할 정보를 구분해 입력해 주세요.",
        }


async def roster_step(state):
    dispatched = False
    phase = "가입자 조회"
    try:
        plan_type = KakaoInformationPlan if kakao_request(state) else InformationPlan
        plan = plan_type.model_validate(state["plan"])
        async with (
            asyncio.timeout(240),
            httpx.AsyncClient(timeout=25, follow_redirects=False) as http,
        ):
            region, roster, cases, selected, as_rows = await find_roster(http, plan)
            state = {**state, "region": region}
            phase = "AS 대상 확인"
            matches = await select_as(as_rows, selected)
            if len(matches) > 100:
                raise ValueError("동일 가입자의 AS가 100행을 초과해 중단했습니다.")
            layout, row = roster.layout, selected["row"]
            dynamic_headers = {}
            generic_edits = []
            if isinstance(plan, KakaoInformationPlan) and plan.sheet_edits:
                phase = "시트 컬럼 분석"
                dynamic_headers = await roster_header_columns(roster)
                columns = await map_sheet_edits(plan.sheet_edits, dynamic_headers)
                typed = {}
                typed_columns = {
                    layout.name: "new_name",
                    layout.address: "new_address",
                    layout.phone: "new_phone",
                    layout.birthday: "birthday",
                    "F": "new_gender",
                }
                for edit, col in zip(plan.sheet_edits, columns, strict=True):
                    key = typed_columns.get(col)
                    if key is None:
                        generic_edits.append((col, edit.label, edit.value))
                        continue
                    if getattr(plan, key):
                        raise ValueError("같은 수정 항목이 여러 번 입력되었습니다.")
                    value = edit.value
                    if key == "new_name" and not re.fullmatch(REGISTERED_NAME, value):
                        raise ValueError("새 가입자 이름을 확인해 주세요.")
                    if key == "new_address" and not ROAD.search(value):
                        raise ValueError("새 가입자 주소를 확인해 주세요.")
                    if key == "new_phone" and not valid_phone(value):
                        raise ValueError("새 가입자 연락처를 확인해 주세요.")
                    if key == "birthday":
                        value = normalize_birthday(value)
                    if key == "new_gender":
                        if value not in {"남", "여", "남성", "여성"}:
                            raise ValueError("새 가입자 성별을 확인해 주세요.")
                        value = value[0]
                    typed[key] = value
                plan = KakaoInformationPlan.model_validate({**plan.model_dump(), **typed})
            new_address_review = None
            if isinstance(plan, KakaoInformationPlan) and plan.new_address:
                phase = "새 주소 확인"
                verified_address, new_address_review = await verify_new_address(
                    plan.new_address
                )
                plan = plan.model_copy(update={"new_address": verified_address})
            cols = [layout.name, layout.address, layout.phone, layout.birthday] + [
                c for slot in layout.guardians for c in slot
            ]
            cols.extend(col for col, _, _ in generic_edits)
            gender_edit = isinstance(plan, KakaoInformationPlan) and bool(
                plan.new_gender
            )
            home_edit = bool(plan.new_phone and not phone(plan.new_phone).startswith("010"))
            if gender_edit:
                if await roster.cells(["F3"], "FORMATTED_VALUE") != {"F3": "성별"}:
                    raise ValueError("성별 컬럼을 확인해 주세요.")
                cols.append("F")
            if home_edit:
                home_col = "I" if layout.phone == "H" else "P"
                if await roster.cells([f"{home_col}3"], "FORMATTED_VALUE") != {
                    f"{home_col}3": "집전화"
                }:
                    raise ValueError("집전화 컬럼을 확인해 주세요.")
                cols.append(home_col)
            phase = "가입자 행 재확인"
            before = await roster.snapshot(row, cols)
            if gender_edit:
                before["F3"] = "성별"
            if home_edit:
                before[f"{home_col}3"] = "집전화"
            if any(
                str(before[f"{c}{row}"]) != selected[k]
                for c, k in (
                    (layout.name, "name"),
                    (layout.address, "address"),
                    (layout.phone, "phone"),
                )
            ):
                raise ValueError("검색 후 가입자 행이 변경되었습니다.")
            guardian_edits = [
                (col, value, slot, "contact" if col == slot[1] else "relation")
                for col, _, value in generic_edits
                for slot in layout.guardians
                if col in slot[1:]
            ]
            if guardian_edits:
                if len(guardian_edits) != 1 or plan.guardian:
                    raise ValueError("보호자 연락처·관계는 한 항목씩 수정해 주세요.")
                col, value, slot, mode = guardian_edits[0]
                guardian_name = str(before[f"{slot[0]}{row}"]).strip()
                if not guardian_name:
                    raise ValueError("수정할 보호자 성명을 확인해 주세요.")
                if mode == "contact" and not valid_phone(value):
                    raise ValueError("새 보호자 연락처를 확인해 주세요.")
                if mode == "relation" and not re.fullmatch(r"[가-힣]{1,12}", value):
                    raise ValueError("새 보호자 관계를 확인해 주세요.")
                plan = plan.model_copy(update={"guardian": GuardianChange(
                    mode=mode, current_phone="", name=guardian_name,
                    relationship=value if mode == "relation" else "",
                    phone=value if mode == "contact" else "",
                )})
                selected["guardian_slot"] = slot
                selected["guardian_name"] = guardian_name
                generic_edits = [edit for edit in generic_edits if edit[0] != col]
            phase = "수정 정보 확인"
            guardian_change = (
                plan.guardian if isinstance(plan, KakaoInformationPlan) else None
            )
            guardian_slot = selected.get("guardian_slot")
            changes = roster_changes(plan, layout, row, before, guardian_slot)
            guardian_target = None
            inventory_before = {}
            if guardian_change and guardian_change.mode in {"contact", "relation"}:
                phase = "보호자 마스터페이지 대상 확인"
                guardian_target = await guardian_master_target(
                    http, selected, region, guardian_change,
                    before[f"{guardian_slot[1]}{row}"],
                    before[f"{guardian_slot[2]}{row}"],
                )
                if guardian_change.mode == "contact":
                    phase = "보호자 기기 시트 대상 확인"
                    inventory_before = await guardian_inventory_targets(
                        http, region, selected, guardian_change.name,
                        before[f"{guardian_slot[1]}{row}"], guardian_change.phone,
                    )
            for col, _, value in generic_edits:
                current = before[f"{col}{row}"]
                if isinstance(current, str) and current.startswith("="):
                    raise ValueError("수정 대상 셀에 수식이 있어 중단했습니다.")
                if type(current) in (int, float):
                    if not re.fullmatch(r"-?\d+(?:\.\d+)?", value):
                        raise ValueError("숫자 컬럼의 새 값을 확인해 주세요.")
                    value = float(value) if "." in value else int(value)
                if current != value:
                    changes.append((row, col, value, False))
            adding = (
                isinstance(plan, KakaoInformationPlan)
                and plan.guardian
                and plan.guardian.mode == "add"
            )
            if adding and not valid_phone(selected["phone"]):
                raise ValueError(
                    "보호자 안내문에 필요한 가입자 연락처를 확인해 주세요."
                )
            snapshots = {}
            phase = "AS 행 재확인"
            for match in matches:
                n = match["row"]
                snapshot = await cases.snapshot(
                    n, ["C", "E", "H", "I", "K", "S", "X", "Y"]
                )
                if snapshot[f"C{n}"] != "정보확인" or any(
                    str(snapshot[f"{c}{n}"]) != match[k]
                    for c, k in (("H", "address"), ("I", "name"), ("K", "phone"))
                ):
                    raise ValueError("검색 후 AS 대상 행이 변경되었습니다.")
                snapshots.update(snapshot)
            today = korea_today().isoformat()
            note = note_for(plan, today)
            if generic_edits:
                note += ", " + ", ".join(
                    f"{label} {value}로 수정" for _, label, value in generic_edits
                )
            if len(note) > 500:
                raise ValueError(
                    "마스터페이지에 기록할 내용은 500자 이내로 입력해 주세요."
                )
            phase = "가입자 명부 저장 전 확인"
            await roster.check_headers()
            if dynamic_headers and await roster_header_columns(roster) != dynamic_headers:
                raise ValueError("저장 직전에 명부 컬럼 헤더가 변경되었습니다.")
            if await roster.cells(list(before), "FORMULA") != before:
                raise ValueError("저장 직전에 가입자 정보가 변경되었습니다.")
            state = {
                **state,
                "receipts": {
                    **state["receipts"],
                    "roster": receipt(
                        rows=[row], changes=describe_changes(layout, changes)
                    ),
                },
            }
            if changes:
                phase = "가입자 명부 저장 확인"
                dispatched = True
                await roster.write(before, changes)
                if dynamic_headers and await roster_header_columns(roster) != dynamic_headers:
                    raise SheetsError("저장 후 명부 컬럼 헤더가 변경되었습니다.")
            expected = dict(before)
            expected.update({f"{c}{r}": v for r, c, v, _ in changes})
            return {
                "region": region,
                "plan": plan.model_dump(),
                **(
                    {"address_correction": selected["address_correction"]}
                    if selected.get("address_correction")
                    else {}
                ),
                **(
                    {"roster_identity_review": selected["roster_identity_review"]}
                    if selected.get("roster_identity_review")
                    else {}
                ),
                **({"new_address_review": new_address_review} if new_address_review else {}),
                "receipts": {
                    **state["receipts"],
                    "roster": receipt(
                        "updated" if changes else "skipped",
                        "가입자 명부 저장 확인 완료."
                        if changes
                        else "이미 동일한 정보입니다.",
                        [row] if changes else [],
                        describe_changes(layout, changes),
                        True,
                    ),
                },
                "context": {
                    "selected": selected,
                    "guardian_added_to_roster": bool(adding and changes),
                    "guardian_target": guardian_target,
                    "inventory_before": inventory_before,
                    "as_rows": [m["row"] for m in matches],
                    "as_before": snapshots,
                    "roster_after": expected,
                    "today": today,
                    "note": note,
                    "roster_old_birthday": before[f"{layout.birthday}{row}"],
                    "roster_old_phone": before[f"{layout.phone}{row}"],
                    **({"roster_old_gender": before[f"F{row}"]} if gender_edit else {}),
                },
            }
    except (SheetsError, MembersError, ValueError, KeyError, TypeError, TimeoutError) as exc:
        return stopped(state, "roster", stage_failure_reason(exc, phase), dispatched)


async def inventory_step(state):
    plan = (KakaoInformationPlan.model_validate(state["plan"])
            if kakao_request(state) else None)
    if not plan or not plan.guardian or plan.guardian.mode != "contact":
        return {"receipts": {**state["receipts"], "inventory": receipt(
            "skipped", "기기 시트 보호자 연락처 수정 대상이 아닙니다.", verified=True)}}
    targets = state["context"].get("inventory_before", {})
    if not targets:
        return {"receipts": {**state["receipts"], "inventory": receipt(
            "skipped", "일치하는 기기 설치 보호자 행이 없습니다.", verified=True)}}
    dispatched = False
    phase = "기기 시트 보호자 행 재확인"
    try:
        async with (asyncio.timeout(90),
                    httpx.AsyncClient(timeout=25, follow_redirects=False) as http):
            table = await inventory_table(
                http, person_sheets_client(http).token_provider, state["region"]
            )
            before = {cell: value for row in targets.values() for cell, value in row.items()}
            if await table.cells(list(before), "FORMULA") != before:
                raise ValueError("기기 시트 보호자 정보가 변경되었습니다.")
            changes = [(row, "K", plan.guardian.phone, False) for row, data in targets.items()
                       if data[f"K{row}"] != plan.guardian.phone]
            state = {**state, "receipts": {**state["receipts"], "inventory": receipt(
                rows=list(targets), changes=["보호자 연락처 수정"])}}
            if changes:
                phase = "기기 시트 보호자 연락처 저장 확인"
                dispatched = True
                await table.write(before, changes)
            return {"receipts": {**state["receipts"], "inventory": receipt(
                "updated" if changes else "skipped",
                "기기 시트 보호자 연락처를 확인했습니다.",
                list(targets) if changes else [],
                ["보호자 연락처 수정"] if changes else [], True)}}
    except (SheetsError, ValueError, KeyError, TypeError, TimeoutError) as exc:
        return stopped(state, "inventory", stage_failure_reason(exc, phase), dispatched)


async def as_step(state):
    dispatched = False
    ctx = state["context"]
    rows, before = ctx["as_rows"], ctx["as_before"]
    try:
        async with (
            asyncio.timeout(70),
            httpx.AsyncClient(timeout=25, follow_redirects=False) as http,
        ):
            roster, cases = tables(http, state["region"])
            await asyncio.gather(roster.initialize(), cases.initialize())
            if (
                await roster.cells(list(ctx["roster_after"]), "FORMULA")
                != ctx["roster_after"]
            ):
                raise ValueError("AS 처리 전에 명부가 변경되었습니다.")
            # Recheck the complete matching set, including confirmed absence.
            matches = await select_as(
                await cases.find(ctx["selected"]["name"], information_only=True),
                ctx["selected"],
            )
            if [m["row"] for m in matches] != rows:
                raise ValueError("AS 대상 행 목록이 변경되었습니다.")
            if not rows:
                return {
                    "receipts": {
                        **state["receipts"],
                        "as_update": receipt(
                            "skipped",
                            "해당 가입자의 정보확인 AS가 없어 건너뛰었습니다.",
                            verified=True,
                        ),
                    }
                }
            if await cases.cells(list(before), "FORMULA") != before:
                raise ValueError("저장 직전에 AS 정보가 변경되었습니다.")
            serial = (date.fromisoformat(ctx["today"]) - date(1899, 12, 30)).days
            changes = [
                (r, c, v, d)
                for r in rows
                for c, v, d in [
                    ("Y", "정보확인완료", False),
                    ("X", serial, True),
                    ("S", "처리완료", False),
                ]
                if before.get(f"{c}{r}") != v
            ]
            state = {
                **state,
                "receipts": {
                    **state["receipts"],
                    "as_update": receipt(
                        rows=rows,
                        changes=[
                            "처리결과: 정보확인완료",
                            f"처리완료일: {ctx['today']}",
                            "진행상태: 처리완료",
                        ],
                    ),
                },
            }
            if changes:
                dispatched = True
                await cases.write(before, changes)
            return {
                "receipts": {
                    **state["receipts"],
                    "as_update": receipt(
                        "updated",
                        "일치하는 정보확인 AS 행을 모두 처리했습니다.",
                        rows,
                        [
                            "처리결과: 정보확인완료",
                            f"처리완료일: {ctx['today']}",
                            "진행상태: 처리완료",
                        ],
                        True,
                    ),
                }
            }
    except (SheetsError, ValueError, KeyError, TypeError, TimeoutError):
        return stopped(
            state,
            "as_update",
            "명부 반영 후 AS 처리 결과를 확인하지 못했습니다. AS 행을 확인해 주세요.",
            dispatched,
        )


async def resolve_information_member(rows, selected, region):
    named = [r for r in rows if same_name(r.get("full_name", ""), selected["name"])]
    matches = await matching_members(
        rows, selected["name"], selected["address"], region
    )
    if len(matches) == 1:
        return identity(matches[0]), matches[0].get("identity_review")
    if len(matches) > 1:
        raise ValueError(
            f"이름·주소가 일치하는 가입자가 {len(matches)}명이라 한 명으로 확인하지 못했습니다."
        )
    if not named:
        raise ValueError("마스터페이지에서 동일 성함의 가입자를 찾지 못했습니다.")
    if len(named) == 1:
        candidate = identity(named[0])

        def label(value):
            return re.sub(r"\s+", " ", value).strip()[:140] or "주소 없음"

        raise ValueError(
            f"동일 성함 가입자(ID {candidate['member_id']})의 주소가 명부와 다릅니다. "
            f"명부: {label(selected['address'])} / 마스터: {label(candidate['address'])}. "
            "대상자 연결을 확인하기 전에는 일반사항을 기록하지 않습니다."
        )
    raise ValueError(
        f"동일 성함 가입자 {len(named)}명 중 명부 주소와 일치하는 가입자가 없습니다."
    )


async def member_step(state):
    dispatched = False
    phase = "마스터페이지 로그인"
    ctx = state["context"]
    try:
        async with (
            asyncio.timeout(120),
            httpx.AsyncClient(timeout=20, follow_redirects=False) as http,
        ):
            client = AnsimkMembersClient.from_env(http)
            await client.login()
            phase = "마스터페이지 대상자 확인"
            selected = ctx["selected"]
            if not selected["address"].strip():
                raise ValueError("마스터페이지 대상자 주소가 없습니다.")
            member, review = await resolve_information_member(
                await client.search(selected["name"]), selected, state.get("region")
            )
            phase = "마스터페이지 가입자 재확인"
            before = await client.detail(member["member_id"])
            if identity(before) != member:
                raise ValueError("가입자 정보가 변경되었습니다.")
            phase = "기존 일반사항 확인"
            old = notes_of(before)
            plan = (
                KakaoInformationPlan if kakao_request(state) else InformationPlan
            ).model_validate(state["plan"])
            birth_date = (
                master_birthday(
                    plan.birthday, ctx["roster_old_birthday"], before.get("birth_date")
                )
                if plan.birthday
                else None
            )
            gender = (
                master_gender(
                    plan.new_gender, ctx["roster_old_gender"], before.get("gender")
                )
                if isinstance(plan, KakaoInformationPlan) and plan.new_gender
                else None
            )
            mobile = (
                master_phone(
                    plan.new_phone, ctx["roster_old_phone"], before.get("mobile")
                )
                if plan.new_phone
                else None
            )
            desired = (
                old
                if ctx["note"] in old.splitlines()
                else old.rstrip() + ("\n" if old.strip() else "") + ctx["note"]
            )
            if len(desired) > 2000:
                raise ValueError(
                    "기존 일반사항을 보존하면 2,000자를 초과합니다. 기록을 정리한 후 다시 확인해 주세요."
                )
            state = {
                **state,
                "receipts": {
                    **state["receipts"],
                    "member_note": receipt(
                        rows=[member["member_id"]], changes=[ctx["note"]]
                    ),
                },
            }
            sms = {}
            verified_changes = [ctx["note"]]
            if kakao_request(state):
                change = state["plan"].get("guardian")
                if change and change["mode"] == "add":
                    phase = "마스터페이지 보호자 연결 확인"
                    if phone(str(before.get("mobile") or "")) != phone(
                        selected["phone"]
                    ):
                        raise ValueError(
                            "가입자 명부와 마스터페이지의 가입자 번호가 다릅니다."
                        )
                    guardian = Guardian(
                        change["name"], phone(change["phone"]), change["relationship"]
                    )
                    guide = guardian_guide(
                        selected["name"], phone(selected["phone"]), state["region"]
                    )

                    def dispatch():
                        nonlocal dispatched
                        dispatched = True

                    linked_now = await register_guardian(
                        client, guardian, member["member_id"], dispatch
                    )
                    verified_changes.append("보호자 성명·번호 및 가입자와의 관계 확인")
                    if linked_now or ctx["guardian_added_to_roster"]:
                        sms = {
                            "sms": {
                                "should_send": True,
                                "recipients": [guardian.mobile],
                                "title": "안심지키미 기기 설치 안내",
                                "text": guide,
                            }
                        }
                elif change and change["mode"] in {"contact", "relation"}:
                    phase = "마스터페이지 보호자 재확인"
                    target = ctx.get("guardian_target")
                    if not target or target["member_id"] != member["member_id"]:
                        raise ValueError("보호자와 가입자 연결이 변경되었습니다.")
                    guardian = await client.guardian(target["guardian_id"])
                    links = [w for w in guardian.get("wards", [])
                             if positive_id(w) == member["member_id"]]
                    if len(links) != 1 or not same_name(
                        str(guardian.get("full_name") or ""), change["name"]
                    ):
                        raise ValueError("보호자와 가입자 연결을 확인하지 못했습니다.")
                    if change["mode"] == "contact":
                        desired_phone = formatted_phone(phone(change["phone"]))
                        if phone(str(guardian.get("mobile") or "")) not in {
                            phone(str(target["old_phone"] or "")), phone(desired_phone)
                        }:
                            raise ValueError("보호자 연락처가 변경되었습니다.")
                        if phone(str(guardian.get("mobile") or "")) != phone(desired_phone):
                            phase = "마스터페이지 보호자 연락처 저장"
                            dispatched = True
                            try:
                                await client.update_guardian_mobile(target["guardian_id"], desired_phone)
                            except MembersRejected:
                                dispatched = False
                                raise
                        phase = "마스터페이지 보호자 연락처 저장 확인"
                        verified = await client.guardian(target["guardian_id"])
                        if (phone(str(verified.get("mobile") or "")) != phone(desired_phone)
                            or [w for w in verified.get("wards", [])
                                if positive_id(w) == member["member_id"]] != links):
                            raise MembersError("보호자 연락처 저장 결과가 일치하지 않습니다.")
                        verified_changes.append("보호자 연락처 확인")
                        if phone(str(target["old_phone"] or "")) != phone(desired_phone):
                            sms = {"sms": {"should_send": True,
                                           "recipients": [phone(desired_phone)],
                                           "title": "안심지키미 기기 설치 안내",
                                           "text": guardian_guide(selected["name"],
                                                                  phone(selected["phone"]),
                                                                  state["region"])}}
                    else:
                        if links[0].get("relation") not in {
                            target["old_relation"], change["relationship"]
                        }:
                            raise ValueError("보호자 관계가 변경되었습니다.")
                        if links[0].get("relation") != change["relationship"]:
                            phase = "마스터페이지 보호자 관계 저장"
                            dispatched = True
                            try:
                                await client.link_guardian(target["guardian_id"],
                                                           member["member_id"], change["relationship"])
                            except MembersRejected:
                                dispatched = False
                                raise
                        phase = "마스터페이지 보호자 관계 저장 확인"
                        verified = await client.guardian(target["guardian_id"])
                        after_links = [w for w in verified.get("wards", [])
                                       if positive_id(w) == member["member_id"]]
                        other_before = [w for w in guardian.get("wards", [])
                                        if positive_id(w) != member["member_id"]]
                        other_after = [w for w in verified.get("wards", [])
                                       if positive_id(w) != member["member_id"]]
                        if (len(after_links) != 1 or
                            after_links[0].get("relation") != change["relationship"] or
                            other_after != other_before):
                            raise MembersError("보호자 관계 저장 결과가 일치하지 않습니다.")
                        verified_changes.append("보호자 관계 확인")
            profile_changes = {}
            if birth_date and birth_date != before.get("birth_date"):
                profile_changes["birth_date"] = birth_date
                verified_changes.append(f"생년월일: {birth_date}")
            if gender and gender != before.get("gender"):
                profile_changes["gender"] = gender
                verified_changes.append(f"성별: {plan.new_gender}")
            if mobile and phone(mobile) != phone(str(before.get("mobile") or "")):
                profile_changes["mobile"] = mobile
                verified_changes.append("가입자 연락처 확인")
            expected_identity = dict(member)
            if isinstance(plan, KakaoInformationPlan) and plan.new_name:
                updated_name = ctx["roster_after"][f"{LAYOUTS[state['region']].name}{selected['row']}"]
                if updated_name != before.get("full_name"):
                    profile_changes["full_name"] = updated_name
                    expected_identity["name"] = updated_name
                    verified_changes.append("가입자 이름 확인")
            if (
                isinstance(plan, KakaoInformationPlan)
                and plan.new_address
                and plan.new_address != before.get("address")
            ):
                profile_changes["address"] = plan.new_address
                expected_identity["address"] = plan.new_address
                verified_changes.append("가입자 주소 확인")
            if desired != old or profile_changes:
                phase = "일반사항 저장 전 확인"
                fresh = await client.detail(member["member_id"])
                if (
                    identity(fresh) != member
                    or notes_of(fresh) != old
                    or (birth_date and fresh.get("birth_date") != before.get("birth_date"))
                    or (gender and fresh.get("gender") != before.get("gender"))
                    or (mobile and fresh.get("mobile") != before.get("mobile"))
                ):
                    raise ValueError("저장 직전에 가입자 정보가 변경되었습니다.")
                phase = "마스터페이지 정보 저장"
                previous_dispatch = dispatched
                dispatched = True
                try:
                    if profile_changes:
                        await client.update_member_fields(
                            member["member_id"],
                            {**profile_changes, "general_notes": desired},
                        )
                    else:
                        await client.write_notes(member["member_id"], desired)
                except MembersRejected:
                    dispatched = previous_dispatch
                    raise
                phase = "마스터페이지 저장 결과 확인"
                after = await client.detail(member["member_id"])
                if (
                    identity(after) != expected_identity
                    or notes_of(after) != desired
                    or (birth_date and after.get("birth_date") != birth_date)
                    or (gender and after.get("gender") != gender)
                    or (mobile and phone(str(after.get("mobile") or "")) != phone(mobile))
                ):
                    raise MembersError("저장 결과가 일치하지 않습니다.")
            return {
                **({"identity_review": review} if review else {}),
                "receipts": {
                    **state["receipts"],
                    "member_note": receipt(
                        "updated",
                        "기존 기록을 보존하고 일반사항을 기재했습니다.",
                        [member["member_id"]],
                        verified_changes,
                        True,
                    ),
                },
                **sms,
                "subscriber_name": selected["name"],
                "addressee": selected["name"],
                **({"guardian_name": plan.guardian.name}
                   if isinstance(plan, KakaoInformationPlan) and plan.guardian
                   and plan.guardian.mode in {"contact", "relation"} else {}),
                "status": "completed",
                "response": "가입자 명부, 기기 시트, AS 및 마스터페이지 확인을 완료했습니다.",
            }
    except (
        MembersError,
        ValueError,
        KeyError,
        TypeError,
        OSError,
        httpx.HTTPError,
    ) as exc:
        return stopped(
            state, "member_note", stage_failure_reason(exc, phase), dispatched
        )


def next_stage(next_name):
    return lambda state: next_name if state.get("status") == "running" else END


async def kakao_stages(state):
    # Keep one slash command's read/check/write sequence together across workers.
    # The installation workflow uses this lock around its guardian and roster writes.
    try:
        async with workflow_lock(
            "new-installation.lock",
            "다른 가입자 정보 처리 중입니다. 잠시 후 다시 실행해 주세요.",
        ):
            updates = {}
            for step in (roster_step, inventory_step, as_step, member_step):
                updates.update(await step({**state, **updates}))
                if updates.get("status", "running") != "running":
                    break
            return updates
    except (ValueError, OSError):
        return stopped(
            state,
            "roster",
            "다른 가입자 정보 처리 중이거나 잠금을 열 수 없습니다. 잠시 후 다시 실행해 주세요.",
        )


def after_prepare(state):
    if state.get("status") != "running":
        return after_kakao_run(state)
    return "kakao_stages" if state.get("source") == "kakao" else "roster"


builder = StateGraph(State, input_schema=Input)
builder.add_node("prepare", plan_step)
builder.add_node("roster", roster_step)
builder.add_node("inventory", inventory_step)
builder.add_node("as_update", as_step)
builder.add_node("member_note", member_step)
builder.add_edge(START, "prepare")
builder.add_node("kakao_stages", kakao_stages)
builder.add_conditional_edges("prepare", after_prepare)
builder.add_node("summarize_issue", partial(summarize_issue, workflow="정보수정"))
builder.add_conditional_edges("kakao_stages", after_kakao_run, ["summarize_issue", END])
builder.add_edge("summarize_issue", END)
builder.add_conditional_edges("roster", next_stage("inventory"))
builder.add_conditional_edges("inventory", next_stage("as_update"))
builder.add_conditional_edges("as_update", next_stage("member_note"))
builder.add_edge("member_note", END)
graph = builder.compile()
