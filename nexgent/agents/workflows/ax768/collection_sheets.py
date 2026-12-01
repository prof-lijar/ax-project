"""Device collection targets pinned to the workbooks in the scenario sheet."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from functools import partial

from ax_integrations.address_correction import correct_roster_address
from ax_integrations.address_review import address_facts
from ax_integrations.google_sheets import GoogleSheetsClient

from workflows.ax768.city_search import ULJIN_ROSTER
from workflows.ax768.collection_command import REASONS, road_location
from workflows.ax768.collection_roster import POLICIES, installation_count
from workflows.ax768.information_sheets import AS_LAYOUT, Table, same_name
from workflows.ax768.member_address import reviewed_address_matches

INVENTORY = "1RqzzEENhXhw9KsrzcfS25ING7c3PDZt10YMhBMwHzsk"
AS_BOOK = "1Y0Mbd109lbaQfefjZIn3EOJlg5PG4cFlGsN_T-DXw8Y"
FORMULA_RECHECK_DELAYS = (0.5, 1.0, 2.0)


@dataclass(frozen=True)
class Headers:
    headers: dict[str, str]


@dataclass(frozen=True)
class Region:
    book: str
    roster_gid: int
    start: int
    name: str
    address: str
    serial: str
    imei: str
    headers: dict[str, str]
    inventory_gid: int
    holder: str
    checked: str


REGIONS = {
    "울진": Region(
        ULJIN_ROSTER.spreadsheet_id,
        ULJIN_ROSTER.sheet_id,
        6,
        "C",
        "H",
        "Z",
        "AA",
        {
            "AA4": "단말 IMEI(실데이터)",
            "C3": "성명",
            "H3": "도로명 주소",
            "Z4": "단말정보 S/N(시리얼넘버)",
            "AP4": "수신확인",
            "AS4": "비고",
        },
        1258042007,
        "N",
        "P",
    ),
    "영덕": Region(
        "1D9Ya4A86UEDyvKC4PozAAI_HyTGfF78otqkAu-Ja9qk",
        2024273886,
        6,
        "C",
        "H",
        "Y",
        "Z",
        {
            "Z4": "단말 IMEI(실데이터)",
            "C3": "성명",
            "H3": "도로명 주소",
            "Y4": "단말정보 S/N(시리얼넘버)",
            "AK4": "대시보드",
            "AN4": "비고",
        },
        834182076,
        "O",
        "P",
    ),
    "광명": Region(
        "1jHgf86aiSqytxSfdQVkQNnIPqFGJhCEGBiJkcNgC6z4",
        376256673,
        4,
        "D",
        "G",
        "V",
        "W",
        {
            "W3": "단말 IMEI (실데이터)",
            "D3": "성명",
            "G3": "도로명주소",
            "V3": "단말정보 S/N",
            "AB3": "회수필요",
            "AE3": "회수(확인)날짜",
            "AF3": "회수 담당자",
        },
        106135212,
        "N",
        "O",
    ),
}


def history(old, line):
    if line in str(old).splitlines():
        return old
    return f"{line}\n{old}" if old else line


@dataclass
class SheetPlan:
    table: Table
    before: dict
    identity: dict
    changes: list
    rows: list
    labels: list
    address_correction: dict | None = None

    def expected_identity(self):
        expected = dict(self.identity)
        for row, column, value, _ in self.changes:
            key = f"{column}{row}"
            if key in expected:
                expected[key] = value
        return expected

    async def verify_identity(self):
        expected = self.expected_identity()
        actual = await self.table.cells(list(expected))
        mismatches = [key for key, value in expected.items() if actual[key] != value]
        if mismatches:
            raise ValueError(
                "저장 후 대상 행의 식별 정보가 일치하지 않습니다. "
                f"확인할 셀: {', '.join(mismatches)}."
            )

    async def recheck(self):
        await self.table.check_headers()
        if await self.table.cells(list(self.identity)) != self.identity or (
            self.before
            and await self.table.cells(list(self.before), "FORMULA") != self.before
        ):
            raise ValueError(
                "저장 직전에 대상 행이 변경되었습니다. 다시 확인해 주세요."
            )


@dataclass
class CollectionRosterPlan(SheetPlan):
    capacity_check: Callable[[], Awaitable[None]] | None = None
    device_formulas: dict = field(default_factory=dict)
    formula_values: dict = field(default_factory=dict)
    serial_cells: set = field(default_factory=set)
    active_device: tuple[str, str] = ("", "")

    def bind_device(self, serial, imei):
        """Allow populated lookups only for the independently selected inventory device."""
        for key, value in zip(self.active_device, (serial, imei)):
            if key in self.formula_values and str(value).strip():
                self.formula_values[key] = str(value).strip()

    async def check_formulas(self):
        if not self.device_formulas:
            return
        actual = await self.table.cells(list(self.device_formulas), "FORMULA")
        changed = [
            key
            for key, formula in self.device_formulas.items()
            if actual[key] != formula
        ]
        if changed:
            raise ValueError(
                f"가입자 명부의 기기 수식이 변경되었습니다. 확인할 셀: {', '.join(changed)}."
            )

    async def recheck(self):
        if self.capacity_check is not None:
            await self.capacity_check()
        await super().recheck()
        await self.check_formulas()

    async def verify_identity(self):
        if not self.device_formulas:
            return await super().verify_identity()
        expected = self.expected_identity()
        for delay in (0, *FORMULA_RECHECK_DELAYS):
            if delay:
                await asyncio.sleep(delay)
            await self.check_formulas()
            actual = await self.table.cells(list(expected))
            stable_changes = [
                key
                for key, value in expected.items()
                if key not in self.device_formulas and actual[key] != value
            ]
            if stable_changes:
                raise ValueError(
                    "저장 후 대상 행의 식별 정보가 일치하지 않습니다. "
                    f"확인할 셀: {', '.join(stable_changes)}."
                )
            mismatches = []
            for key, value in self.formula_values.items():
                current = str(actual[key]).strip()
                wanted = str(value).strip()
                original = str(expected[key]).strip()
                if current == original:
                    # Preserve already verified abbreviated S/Ns and the existing
                    # master fallback for a lookup that remains blank.
                    matches = True
                elif key in self.serial_cells and full_serial(wanted):
                    matches = bool(full_serial(current)) and full_serial(current) in {
                        full_serial(wanted),
                        full_serial(original),
                    }
                else:
                    matches = current == wanted
                if not matches:
                    mismatches.append(key)
            if not mismatches:
                return
        raise ValueError(
            "저장 후 가입자 명부의 기기 수식 결과를 확인하지 못했습니다. "
            f"확인할 셀: {', '.join(mismatches)}. "
            "명부의 S/N·IMEI를 회수 대상 기기와 대조해 주세요."
        )


async def plan_row(table, row, identity, desired, labels):
    before = await table.snapshot(row, desired)
    changes = []
    for col, value in desired.items():
        old = before[f"{col}{row}"]
        if isinstance(old, str) and old.startswith("="):
            raise ValueError("수정할 셀에 수식이 있습니다.")
        if callable(value):
            value = value(old)
        if value != old:
            changes.append((row, col, value, type(value) is int))
    return SheetPlan(table, before, identity, changes, [row], labels)


def table_for(http, token, book, gid, start, layout):
    return Table(GoogleSheetsClient(book, token, client=http), gid, start, layout)


@dataclass
class RosterMatch:
    region: str
    config: Region
    table: Table
    item: dict
    serial: str
    identity: dict


async def find_roster_matches(
    http,
    token,
    request,
    address_matches,
    name_matches=same_name,
    *,
    include_device=False,
    collection=False,
    regions=None,
):
    candidates = []
    named = []
    for region in REGIONS if regions is None else regions:
        cfg = REGIONS[region]
        columns = [cfg.name, cfg.address]
        if include_device:
            columns.extend([cfg.serial, cfg.imei])
        layout = Headers(
            {
                cell: heading
                for cell, heading in cfg.headers.items()
                if cell.rstrip("0123456789") in columns
            }
        )
        table = table_for(http, token, cfg.book, cfg.roster_gid, cfg.start, layout)
        await table.initialize()
        if collection and not request["name"]:
            query = road_location(request["address"])
            rows = await table.matching_rows(
                cfg.address,
                partial(collection_street_matches, query, region=region),
            )
        else:
            rows = await table.matching_rows(
                cfg.name, lambda value: name_matches(value, request["name"])
            )
        for offset in range(0, len(rows), 20):
            batch = rows[offset : offset + 20]
            details = await table.cells([f"{c}{r}" for r in batch for c in columns])
            for row in batch:
                identity = {f"{c}{row}": details[f"{c}{row}"] for c in columns}
                name, address = (
                    identity[f"{cfg.name}{row}"],
                    identity[f"{cfg.address}{row}"],
                )
                if request["name"] and not name_matches(name, request["name"]):
                    raise ValueError("조회 중 가입자 이름이 변경되었습니다.")
                if not name or not address:
                    if collection:
                        raise ValueError(
                            "회수 대상 명부 행의 이름과 주소가 모두 필요합니다."
                        )
                    continue
                item = {"row": row, "name": name, "address": address}
                serial = ""
                if include_device:
                    item["imei"] = str(identity[f"{cfg.imei}{row}"]).strip()
                    serial = str(identity[f"{cfg.serial}{row}"]).strip()
                match = RosterMatch(region, cfg, table, item, serial, identity)
                if request["name"]:
                    named.append(match)
                if (collection and not request["address"]) or await address_matches(
                    request["address"], address, region
                ):
                    candidates.append(match)
    # Complete every regional read before considering a typo. Ordinary matches
    # take priority; only actual same-name rows are eligible for model review.
    if not candidates and request["name"] and request["address"]:
        correction = await correct_roster_address(
            request["address"], [m.item["address"] for m in named], name=request["name"]
        )
        if correction:
            candidates = [
                m for m in named if m.item["address"] == correction["corrected"]
            ]
            for match in candidates:
                if await match.table.cells(list(match.identity)) != match.identity:
                    raise ValueError(
                        "주소 오타 검토 중 가입자 명부 행이 변경되었습니다."
                    )
                match.item["address_correction"] = correction
    return candidates


def collection_street_matches(query, stored, region):
    address = road_location(stored)
    if not query or not address or query["street"] != address["street"]:
        return False
    aliases = {"경기도": "경기", "경상북도": "경북", "서울특별시": "서울"}

    def areas(value):
        return {aliases.get(token, token) for token in (value or "").split()}

    actual = areas(address["area"])
    defaults = {
        "울진": {"경북", "울진군"},
        "영덕": {"경북", "영덕군"},
        "광명": {"경기", "광명시"},
    }
    # Short roster addresses commonly omit the region completely.
    if not actual:
        actual = defaults[region]
    elif actual <= defaults[region]:
        actual = actual | defaults[region]
    return areas(query["area"]) <= actual


async def collection_address_matches(reference, stored, region):
    query = road_location(reference)
    if query and not query["number"]:
        return collection_street_matches(query, stored, region)
    return await reviewed_address_matches(reference, stored, region)


async def resolve_collection_roster(
    http, token, request, *, resolve_missing_serial=None
):
    serial = request.get("serial")
    regions = None
    if serial:
        region, source, row, full_sn = await find_device(http, token, serial)
        device = await source.cells([f"C{row}", f"D{row}", f"H{row}"])
        owner, imei = str(device[f"H{row}"]).strip(), str(device[f"D{row}"]).strip()
        if (
            not owner
            or not re.fullmatch(r"[0-9]{15}", imei)
            or full_serial(device[f"C{row}"]) != full_sn
        ):
            raise ValueError("기기 시트의 설치 가입자, S/N과 IMEI를 확인해 주세요.")
        regions = [region]
        request = {**request, "name": owner}

    matches = await find_roster_matches(
        http,
        token,
        request,
        collection_address_matches,
        include_device=True,
        collection=True,
        regions=regions,
    )
    for match in matches:
        if match.region == "울진":
            row = match.item["row"]
            status = await match.table.cells([f"AH{row}"])
            match.identity.update(status)
            if status[f"AH{row}"] == "교체완료":
                match.table.layout.headers.update(
                    AH4="기기분실상태", AJ4="교체기기 S/N", AK4="교체기기 IMEI"
                )
                await match.table.check_headers()
                active = await match.table.cells([f"AJ{row}", f"AK{row}"])
                match.identity.update(active)
                match.serial = str(active[f"AJ{row}"]).strip()
                match.item["imei"] = str(active[f"AK{row}"]).strip()
                if not re.fullmatch(r"[0-9]{15}", match.item["imei"]) and (
                    match.serial or resolve_missing_serial is None
                ):
                    raise ValueError("교체 기기의 IMEI를 확인해 주세요.")
    if serial:
        matches = [
            m
            for m in matches
            if m.serial in (full_sn, full_sn[-4:]) and m.item["imei"] == imei
        ]
    if len(matches) != 1:
        raise ValueError(
            "회수 대상이 여러 명입니다. 가입자명과 상세 주소 또는 전체 S/N을 확인해 주세요."
            if matches
            else "입력 정보와 일치하는 회수 대상 가입자를 찾지 못했습니다."
        )
    if not matches[0].serial and resolve_missing_serial is not None:
        matches[0].serial = await resolve_missing_serial(
            matches[0].region, matches[0].item
        )
    if not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", matches[0].serial
    ) or not re.search(r"\d", matches[0].serial):
        raise ValueError("가입자 명부의 단말 S/N을 확인해 주세요.")
    return matches[0]


async def resolve_device_roster(
    http, token, request, address_matches=reviewed_address_matches
):
    candidates = await find_roster_matches(
        http, token, request, address_matches, include_device=True
    )
    if len(candidates) != 1:
        raise ValueError("이름과 주소가 일치하는 가입자 명부 행이 하나여야 합니다.")
    match = candidates[0]
    sn = match.serial
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", sn) or not re.search(
        r"\d", sn
    ):
        raise ValueError("가입자 명부의 단말 S/N을 확인해 주세요.")
    return match


async def roster_plan(
    http, token, request, today, *, resolve_missing_serial=None, received_date=None
):
    match = await resolve_collection_roster(
        http, token, request, resolve_missing_serial=resolve_missing_serial
    )
    region, table, item = match.region, match.table, match.item
    table.layout.headers.update(match.config.headers)
    await table.check_headers()
    row = item["row"]
    note = f"{today:%y.%m.%d} {item['name']}님 기기회수"
    day = (today - date(1899, 12, 30)).days
    capacity_check = None
    if region == "광명":
        table.layout.headers.update(X3="설치자", AC3="설치취소", AG3="비고")
        await table.check_headers()
        installer = await table.cells([f"X{row}"])
        match.identity.update(installer)
        manager = installer[f"X{row}"]
        if not isinstance(manager, str) or not manager.strip():
            raise ValueError("가입자 명부 X열(설치자)의 성함을 확인해 주세요.")
        roster_note = f"{today:%y.%m.%d} [현지관리자 방문] {item['name']}님 기기회수"
        desired = {"AB": "회수완료", "AE": day, "AF": manager}
        if request.get("reason") in REASONS.values():
            desired["AC"] = request["reason"]
            roster_note += "/" + request["reason"]
        desired["AG"] = lambda old: history(old, roster_note)
    else:
        policy = POLICIES[region]
        table.layout.headers.update(
            {
                policy.installed + "4": "완료여부",
                policy.collected + "4": "회수필요",
                policy.received + "4": policy.received_header,
            }
        )
        await table.check_headers()
        installed_cell = f"{policy.installed}{row}"
        installed = await table.cells([installed_cell])
        match.identity.update(installed)
        over_capacity = (
            await installation_count(http, token, match.config.book, region) > 3000
        )

        async def capacity_check():
            current = await installation_count(http, token, match.config.book, region)
            if (current > 3000) != over_capacity:
                raise ValueError(
                    "설치 수가 3,000 기준을 넘어 변경되었습니다. 명부 반영 조건을 다시 확인해 주세요."
                )

        status, memo = ("AP", "AS") if region == "울진" else ("AK", "AN")
        visit = "" if region == "울진" and over_capacity else "[현지관리자 방문] "
        roster_note = f"{today:%y.%m.%d} {visit}{item['name']}님 기기회수"
        if request.get("reason") in REASONS.values():
            roster_note += "/" + request["reason"]
        desired = {
            policy.collected: "회수완료",
            policy.received: ((received_date or today) - date(1899, 12, 30)).days,
            memo: lambda old: history(old, roster_note),
        }
        if over_capacity:
            if installed[installed_cell] == "완료":
                desired[policy.installed] = ""
        else:
            desired[status] = "대시보드 삭제필요"
    plan = await plan_row(table, row, match.identity, desired, list(desired))
    # Collection status changes can recalculate device lookups. Pin the formula
    # text separately from its displayed value; only these device cells may settle.
    active_serial = f"{match.config.serial}{row}"
    active_imei = f"{match.config.imei}{row}"
    serial_cells, imei_cells = {active_serial}, {active_imei}
    if region == "울진" and match.identity.get(f"AH{row}") == "교체완료":
        active_serial, active_imei = f"AJ{row}", f"AK{row}"
        serial_cells.add(active_serial)
        imei_cells.add(active_imei)
    raw_device = await table.cells(sorted(serial_cells | imei_cells), "FORMULA")
    formulas = {
        key: value
        for key, value in raw_device.items()
        if isinstance(value, str) and value.startswith("=")
    }
    values = {key: match.identity[key] for key in formulas}
    # Blank formula results may have been resolved from the pinned master device.
    if active_serial in values:
        values[active_serial] = match.serial
    if active_imei in values:
        values[active_imei] = item["imei"]
    plan = CollectionRosterPlan(
        **vars(plan),
        capacity_check=capacity_check,
        device_formulas=formulas,
        formula_values=values,
        serial_cells=serial_cells,
        active_device=(active_serial, active_imei),
    )
    return region, item, match.serial, note, day, plan


async def inventory_table(http, token, region):
    cfg = REGIONS[region]
    installed = dict(
        zip(
            "EFGHIJK",
            (
                "설치자",
                "설치날짜",
                "설치확인",
                "가입자",
                "보호자",
                "관계",
                "보호자 연락처",
            ),
        )
    )
    headers = {
        "C1": "단말정보(시리얼 넘버)",
        "D1": "단말 IMEI값(실데이타)",
        "L1": "비고",
        f"{cfg.holder}1": "보유자",
        f"{cfg.checked}1": "확인일" if region == "울진" else "확인일자",
        **{f"{k}1": v for k, v in installed.items()},
    }
    table = table_for(
        http,
        token,
        INVENTORY,
        cfg.inventory_gid,
        2,
        Headers(headers),
    )
    await table.initialize()

    return table


def full_serial(value):
    s = str(value).strip()
    return s.zfill(8) if re.fullmatch(r"[0-9]{1,8}", s) else ""


async def find_device(http, token, serial):
    matches = []
    for region in REGIONS:
        table = await inventory_table(http, token, region)
        rows = await table.matching_rows(
            "C", lambda value: full_serial(value).endswith(serial)
        )
        for row in rows:
            actual = full_serial((await table.cells([f"C{row}"]))[f"C{row}"])
            if not actual.endswith(serial):
                raise ValueError("조회 중 기기의 S/N이 변경되었습니다.")
            matches.append((region, table, row, actual))
    if not matches:
        raise ValueError("세 지역 기기 시트에서 S/N을 찾지 못했습니다.")
    if len(matches) != 1:
        options = ", ".join(f"{region} {sn}" for region, _, _, sn in matches[:6])
        raise ValueError(
            f"S/N이 여러 행에 일치합니다 ({options}). 지역과 전체 S/N을 확인해 주세요."
        )
    return matches[0]


async def installed_device_row(table, item, sn):
    def matches_sn(value):
        return value == sn or (
            re.fullmatch(r"[0-9]{4}", sn)
            and re.fullmatch(r"[0-9]{8}", value)
            and value.endswith(sn)
        )

    matches = await table.matching_rows("C", matches_sn)
    if len(matches) != 1:
        raise ValueError("기기 시트에서 S/N이 일치하는 한 행을 확인해 주세요.")
    row = matches[0]
    identity = await table.cells([f"C{row}", f"D{row}", f"H{row}"])
    full_sn = str(identity[f"C{row}"])
    imei = str(identity[f"D{row}"]).strip()
    if full_sn != sn and (
        not re.fullmatch(r"[0-9]{15}", item["imei"]) or imei != item["imei"]
    ):
        raise ValueError("축약 S/N은 명부와 기기 시트의 전체 IMEI가 일치해야 합니다.")
    subscriber = identity[f"H{row}"]
    if (
        not matches_sn(full_sn)
        or (subscriber and not same_name(subscriber, item["name"]))
        or (re.fullmatch(r"[0-9]{15}", item["imei"]) and imei and item["imei"] != imei)
    ):
        raise ValueError("기기 시트의 S/N 또는 설치 가입자가 명부와 다릅니다.")
    return row, identity, full_sn


async def inventory_plan(http, token, region, item, sn, note, day):
    cfg = REGIONS[region]
    table = await inventory_table(http, token, region)
    row, identity, full_sn = await installed_device_row(table, item, sn)
    # The worksheet transfers the installed manager before clearing E–K.
    # Include E in identity so a concurrent change cannot copy a stale manager.
    installed = await table.cells([f"E{row}"])
    identity.update(installed)
    manager = installed[f"E{row}"]
    if not isinstance(manager, str) or not manager.strip():
        raise ValueError(
            "기기 시트 E열(설치자)의 기존 현지관리자 성함을 확인해 주세요."
        )
    desired = {col: "" for col in "EFGHIJK"}
    desired.update(
        {"L": lambda old: history(old, note), cfg.holder: manager, cfg.checked: day}
    )
    return full_sn, await plan_row(table, row, identity, desired, list(desired))


async def case_plan(
    http,
    token,
    region,
    item,
    day,
    *,
    issue="기기회수",
    outcome="정보확인완료",
    preserve_closed=False,
    address_matches=reviewed_address_matches,
):
    table = table_for(http, token, AS_BOOK, 2142794645, 7, AS_LAYOUT)
    await table.initialize()
    combined = SheetPlan(table, {}, {}, [], [], ["처리완료", outcome])
    matched_details = {}
    for row in await table.matching_rows(
        "I", lambda value: same_name(value, item["name"])
    ):
        identity = await table.cells([f"{col}{row}" for col in ("C", "E", "H", "I")])
        if identity[f"C{row}"] != issue:
            continue
        if not same_name(identity[f"I{row}"], item["name"]):
            raise ValueError("조회 중 AS 가입자가 변경되었습니다.")
        if not identity[f"E{row}"]:
            raise ValueError(f"동일 성함의 {issue} AS 건에서 지역을 확인해 주세요.")
        if identity[f"E{row}"] not in (
            region,
            region + ("시" if region == "광명" else "군"),
        ):
            continue
        if not str(identity[f"H{row}"]).strip():
            raise ValueError("동명이인 AS 건의 주소를 확인해 주세요.")
        if not await address_matches(identity[f"H{row}"], item["address"], region):
            continue
        facts = address_facts(identity[f"H{row}"])
        if any(matched_details[k] != facts[k] for k in matched_details.keys() & facts):
            raise ValueError(
                "일치하는 AS 주소가 서로 다릅니다. 상세 주소를 확인해 주세요."
            )
        matched_details.update(facts)
        plan = await plan_row(
            table, row, identity, {"S": "처리완료", "X": day, "Y": outcome}, []
        )
        if (
            preserve_closed
            and plan.before[f"S{row}"] == "처리완료"
            and (plan.before[f"X{row}"] != day or plan.before[f"Y{row}"] != outcome)
        ):
            continue
        combined.before.update(plan.before)
        combined.identity.update(identity)
        combined.changes.extend(plan.changes)
        combined.rows.append(row)
    if len(combined.rows) > 100:
        raise ValueError(f"{issue} AS 건수를 확인해 주세요.")
    return combined
