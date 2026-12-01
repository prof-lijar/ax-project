"""Resolve, fill and verify the subscriber roster and regional inventory."""

import asyncio
import re
from dataclasses import dataclass, field
from datetime import date

from ax_integrations.address_correction import correct_roster_address
from ax_integrations.google_sheets import SheetsError
from ax_integrations.sheets_lookup import normalize_person_name

from workflows.ax768.collection_sheets import (
    REGIONS,
    Headers,
    SheetPlan,
    full_serial,
    inventory_table,
    plan_row,
    table_for,
)
from workflows.ax768.information_sheets import LAYOUTS, same_name
from workflows.ax768.installation_consent import corrected_consent, formatted_phone
from workflows.ax768.replacement_sheets import device_row, guardian_headers

FORMULA_SETTLE_DELAYS = (1, 2, 4, 8, 15)
SHEETS_RESPONSE_LIMIT = "Google response exceeded the data limit"


async def template_rows(table, start, end):
    """Keep every column in the empty-row check while bounding large responses."""
    try:
        (rows,) = await table.read([f"{start}:{end}"], "FORMULA")
        return rows
    except SheetsError as exc:
        if SHEETS_RESPONSE_LIMIT not in str(exc) or start == end:
            raise
        middle = (start + end) // 2
        left = await template_rows(table, start, middle)
        right = await template_rows(table, middle + 1, end)
        return [*left, *([[]] * (middle - start + 1 - len(left))), *right]


def device_value_matches(actual, expected, *, serial):
    if serial:
        return bool(full_serial(actual)) and full_serial(actual) == full_serial(
            expected
        )
    return str(actual).strip() == str(expected).strip()


@dataclass
class InstallationRosterPlan(SheetPlan):
    device_formulas: dict = field(default_factory=dict)
    expected_devices: dict = field(default_factory=dict)
    serial_cell: str = ""

    async def recheck(self):
        await super().recheck()
        if not self.device_formulas:
            return
        values = await self.table.cells(list(self.device_formulas), "UNFORMATTED_VALUE")
        changed = [
            key
            for key, value in self.expected_devices.items()
            if values[key] != ""
            and not device_value_matches(
                values[key], value, serial=key == self.serial_cell
            )
        ]
        if changed:
            raise ValueError(
                "저장 직전에 가입자 명부의 기기 수식 결과가 변경되었습니다. "
                f"확인할 셀: {', '.join(changed)}."
            )

    async def verify_devices(self):
        """Inventory writes feed these lookups; verify them before master writes."""
        if not self.device_formulas:
            return
        expected = dict(self.before)
        expected.update({f"{col}{row}": value for row, col, value, _ in self.changes})
        for delay in (0, *FORMULA_SETTLE_DELAYS):
            if delay:
                await asyncio.sleep(delay)
            raw = await self.table.cells(list(expected), "FORMULA")
            changed = [key for key in expected if raw[key] != expected[key]]
            if changed:
                raise ValueError(
                    "가입자 명부의 저장 내용 또는 수식이 변경되었습니다. "
                    f"확인할 셀: {', '.join(changed)}."
                )
            values = await self.table.cells(
                list(self.device_formulas), "UNFORMATTED_VALUE"
            )
            mismatches = [
                key
                for key, value in self.expected_devices.items()
                if not device_value_matches(
                    values[key], value, serial=key == self.serial_cell
                )
            ]
            if not mismatches:
                return
        raise ValueError(
            "가입자 명부의 기기 수식 결과가 설치 기기의 S/N·IMEI와 일치하지 않습니다. "
            f"확인할 셀: {', '.join(mismatches)}. "
            "기기설치연동 시트의 반영 내용과 명부 수식을 확인해 주세요."
        )


def equivalent(old, new, *, person_name=False):
    if old == new:
        return True
    if not isinstance(new, str):
        return False
    if person_name:
        return normalize_person_name(old) == normalize_person_name(new)
    if re.fullmatch(r"0\d{1,3}-\d+-\d{4}", new):
        return re.sub(r"[\s()-]", "", str(old)) == new.replace("-", "")
    return str(old).strip() == new


async def roster_slot(table, cfg, form, *, inventory_assigned):
    names = await table.matching_rows(cfg.name, lambda v: same_name(v, form.name))
    candidates = []
    named = {}
    correction = None
    for row in names:
        values = await table.cells([f"{cfg.name}{row}", f"{cfg.address}{row}"])
        if not same_name(values[f"{cfg.name}{row}"], form.name):
            raise ValueError("조회 중 가입자 이름이 변경되었습니다.")
        addr = values[f"{cfg.address}{row}"]
        if not addr:
            raise ValueError(
                "동명 가입자의 주소가 비어 있습니다. 기존 행을 확인해 주세요."
            )
        if await form.matches_address(addr):
            candidates.append(row)
        named[row] = values
    if not candidates and form.road and not form.verified_address:
        correction = await correct_roster_address(
            form.address,
            [v[f"{cfg.address}{row}"] for row, v in named.items()],
            name=form.name,
            region=form.region,
        )
        if correction:
            candidates = [
                row
                for row, v in named.items()
                if v[f"{cfg.address}{row}"] == correction["corrected"]
            ]
            for row in candidates:
                if await table.cells(list(named[row])) != named[row]:
                    raise ValueError("주소 오타 검토 중 가입자 행이 변경되었습니다.")
    if len(candidates) > 1:
        raise ValueError("명부에 같은 이름과 주소의 가입자가 여러 명입니다.")
    if inventory_assigned:
        # A returned device can appear in several subscribers' roster histories.
        serials = await table.matching_rows(
            cfg.serial, lambda v: v.zfill(8) == form.serial
        )
        if serials and (not candidates or candidates[0] not in serials):
            raise ValueError(
                "설치된 기기의 가입자 이름과 주소를 명부에서 확인해 주세요."
            )
    if candidates:
        return candidates[0], correction
    # Keep prefilled sequence numbers and calculated columns in template rows.
    occupied = await table.matching_rows(cfg.name, bool)
    first = max(occupied, default=cfg.start - 1) + 1
    for start in [*range(first, table.end + 1, 40), *range(cfg.start, first, 40)]:
        end = min(start + 39, table.end)
        rows = await template_rows(table, start, end)
        for i in range(end - start + 1):
            values = rows[i][1:] if i < len(rows) else []
            if all(v == "" or isinstance(v, str) and v.startswith("=") for v in values):
                return start + i, None
    if table.end >= 20000:
        raise ValueError("가입자명부의 지원 행 수를 초과합니다.")
    return table.end + 1, None


async def plan_inventory(http, token, form):
    cfg = REGIONS[form.region]
    inventory = await inventory_table(http, token, form.region)
    device, data = await device_row(inventory, form.serial)
    serial = str(data[f"C{device}"])
    if not re.fullmatch(r"[0-9]{8}", serial):
        raise ValueError("지역 기기 시트의 전체 8자리 S/N을 확인해 주세요.")
    imei = data[f"D{device}"]
    stamp = (form.received - date(1899, 12, 30)).days
    first = form.guardians[0]
    installation = dict(
        zip(
            "EFGHIJK",
            (
                form.manager,
                stamp,
                "완료",
                form.name,
                first.name,
                first.relation,
                formatted_phone(first.mobile),
            ),
        )
    )
    installation.update({cfg.holder: "가입자 설치중", cfg.checked: stamp})
    inv = await inventory.snapshot(device, installation)
    subscriber = str(inv[f"H{device}"]).strip()
    if subscriber and subscriber != form.name:
        raise ValueError(
            f"{form.region} 기기 시트에서 이 S/N은 다른 가입자에게 배정되어 있습니다."
        )
    if inv[f"{cfg.holder}{device}"] in ("가입자 분실", "고장 / 파손"):
        raise ValueError("재고 기기의 설치 가능 상태를 확인해 주세요.")
    for col in "EFGHIJK":
        old = inv[f"{col}{device}"]
        if equivalent(old, installation[col], person_name=col == "I"):
            installation[col] = old
        elif subscriber and old != "":
            raise ValueError("기기 재고 행에 다른 설치 정보가 있습니다.")
    inventory_plan = await plan_row(
        inventory,
        device,
        {k: data[k] for k in (f"C{device}", f"D{device}")},
        installation,
        ["설치자·수신일·완료", "가입자·보호자·보유자"],
    )
    # Pin the exact inventory snapshot used to check occupancy.
    if inventory_plan.before != inv:
        raise ValueError("조회 중 재고 기기 정보가 변경되었습니다.")
    return inventory_plan, imei, bool(subscriber), serial


async def plan_roster(http, token, form, imei, *, inventory_assigned):
    cfg, layout = REGIONS[form.region], LAYOUTS[form.region]
    stamp = (form.received - date(1899, 12, 30)).days
    home = "I" if form.region == "광명" else "P"
    installer, day, status, consent = {
        "울진": ("AB", "AC", "AD", "AE"),
        "영덕": ("AA", "AB", "AC", "AD"),
        "광명": ("X", "Y", "Z", "AA"),
    }[form.region]
    header_row = "3" if form.region == "광명" else "4"
    headers = {
        **cfg.headers,
        **guardian_headers(form.region),
        f"{home}3": "집전화",
        f"{layout.phone}3": "휴대전화",
        "E3": "생년월일",
        "F3": "성별",
        installer + header_row: "설치자",
        day + header_row: "설치일자",
        status + header_row: "완료여부",
        consent + header_row: "동의서",
    }
    table = table_for(
        http, token, cfg.book, cfg.roster_gid, cfg.start, Headers(headers)
    )
    await table.initialize()
    row, correction = await roster_slot(
        table, cfg, form, inventory_assigned=inventory_assigned
    )
    if correction:
        form = corrected_consent(form, correction)
    desired = {
        cfg.name: form.name,
        "E": form.birth.strftime("%y%m%d"),
        "F": "남" if form.gender == "M" else "여",
        cfg.address: form.roster_address,
        layout.phone if form.mobile.startswith("010") else home: formatted_phone(
            form.mobile
        ),
        cfg.serial: form.serial,
        cfg.imei: str(imei),
        installer: form.manager,
        day: stamp,
        status: "완료",
        consent: form.manager,
    }
    guardian_fields = {}
    guardian_name_columns = {cols[0] for cols in layout.guardians}
    for slot, (cols, guardian) in enumerate(zip(layout.guardians, form.guardians), 1):
        values = (guardian.name, formatted_phone(guardian.mobile), guardian.relation)
        for col, label, value in zip(cols, ("성명", "연락처", "관계"), values):
            desired[col] = value
            guardian_fields[col] = f" (보호자{slot} {label})"
    labels = ["가입자·보호자", "기기 S/N·IMEI·설치·동의서"]
    if row > table.end:
        return InstallationRosterPlan(
            table,
            {f"{c}{row}": "" for c in desired},
            {f"{cfg.name}{row}": "", f"{cfg.address}{row}": ""},
            [(row, c, v, type(v) is int) for c, v in desired.items()],
            [row],
            labels,
        )
    before = await table.snapshot(row, desired)
    device_formulas = {
        f"{col}{row}": before[f"{col}{row}"]
        for col in (cfg.serial, cfg.imei)
        if isinstance(before[f"{col}{row}"], str)
        and before[f"{col}{row}"].startswith("=")
    }
    expected_devices = {
        f"{col}{row}": desired[col]
        for col in (cfg.serial, cfg.imei)
        if f"{col}{row}" in device_formulas
    }
    if device_formulas:
        labels = ["가입자·보호자", "기기 수식 보존·설치·동의서"]
        values = await table.cells(list(device_formulas), "UNFORMATTED_VALUE")
        for cell, value in expected_devices.items():
            if values[cell] != "" and not device_value_matches(
                values[cell], value, serial=cell == f"{cfg.serial}{row}"
            ):
                raise ValueError(
                    f"{form.region} 가입자명부 {cell} 수식 결과가 설치 기기와 다릅니다. "
                    "기기 S/N·IMEI와 명부의 계산 결과를 확인해 주세요."
                )
        # Keep the formulas intact: their source is the subsequent inventory write.
        for col in (cfg.serial, cfg.imei):
            if f"{col}{row}" in device_formulas:
                del desired[col]
    # Some rosters repeat the relationship in the guardian name cell.
    # Only replace it when the same slot independently confirms phone and relation.
    relationship_placeholders = set()
    for (name, phone, relation), guardian in zip(layout.guardians, form.guardians):
        if (
            equivalent(before[f"{name}{row}"], guardian.relation)
            and equivalent(before[f"{relation}{row}"], guardian.relation)
            and equivalent(before[f"{phone}{row}"], formatted_phone(guardian.mobile))
        ):
            relationship_placeholders.add(name)
    for col, value in list(desired.items()):
        old = before[f"{col}{row}"]
        if old == "" or col in relationship_placeholders:
            continue
        if (
            col == cfg.address
            and form.verified_address
            and await form.matches_address(old)
        ):
            # Upgrade an abbreviated existing address to the searched regional format.
            continue
        if (
            equivalent(old, value, person_name=col in guardian_name_columns)
            or col == cfg.address
            and await form.matches_address(old)
            or col == cfg.serial
            and str(old).zfill(8) == form.serial
        ):
            desired[col] = old
        else:
            cell = f"{form.region} 가입자명부 {col}{row}{guardian_fields.get(col, '')}"
            raise ValueError(
                f"{cell} 값이 동의서와 다릅니다. 해당 셀과 접수 내용을 확인해 주세요."
            )
    identity = await table.cells([f"{cfg.name}{row}", f"{cfg.address}{row}"])
    roster = await plan_row(table, row, identity, desired, labels)
    roster.before.update(device_formulas)
    roster = InstallationRosterPlan(
        **vars(roster),
        device_formulas=device_formulas,
        expected_devices=expected_devices,
        serial_cell=f"{cfg.serial}{row}",
    )
    roster.address_correction = correction
    if roster.before != before:
        raise ValueError("조회 중 가입자명부 행이 변경되었습니다.")
    return roster


async def apply_sheet(plan, dispatch):
    table = plan.table
    row = plan.rows[0]
    if row > table.end:
        await table.initialize()
        if row != table.end + 1:
            raise ValueError("명부 크기가 변경되었습니다. 다시 실행해 주세요.")
        dispatch()
        await table.client._request(
            "POST",
            ":batchUpdate",
            json={
                "requests": [
                    {
                        "appendDimension": {
                            "sheetId": table.gid,
                            "dimension": "ROWS",
                            "length": 1,
                        }
                    }
                ]
            },
        )
        table.end = row
    await plan.recheck()
    if plan.changes:
        dispatch()
        await table.write(plan.before, plan.changes)
    await plan.verify_identity()
