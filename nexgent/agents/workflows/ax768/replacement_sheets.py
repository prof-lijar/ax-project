"""Prepare the regional roster and a single atomic two-row inventory transfer."""

import re
from datetime import date

from workflows.ax768.collection_sheets import (
    REGIONS,
    SheetPlan,
    history,
    inventory_table,
    plan_row,
    resolve_device_roster,
)
from workflows.ax768.information_policy import phone
from workflows.ax768.information_sheets import LAYOUTS, same_name
from workflows.ax768.member_address import roster_address_matches as replacement_address


def guardian_headers(region):
    slots = LAYOUTS[region].guardians
    if region == "광명":
        return {
            f"{col}3": f"보호자{i} {label}"
            for i, cols in enumerate(slots, 1)
            for col, label in zip(cols, ("성명", "연락처", "관계"))
        }
    return {
        f"{col}4": label
        for cols in slots
        for col, label in zip(cols, ("성명", "연락처", "관계"))
    }


async def resolve_roster(http, token, request):
    match = await resolve_device_roster(http, token, request, replacement_address)
    region, table, item = match.region, match.table, match.item
    headers = guardian_headers(region)
    if region == "울진":
        headers.update(
            {
                "AH4": "기기분실상태",
                "AJ4": "교체기기 S/N",
                "AK4": "교체기기 IMEI",
                "AS4": "비고",
            }
        )
    elif region == "광명":
        headers.update({"AJ3": "교체 상태", "AK3": "교체일"})
    table.layout.headers.update(headers)
    await table.check_headers()
    row = item["row"]
    slots = LAYOUTS[region].guardians
    columns = [col for slot in slots for col in slot]
    if region == "울진":
        columns += ["AH", "AJ", "AK"]
    extra = await table.cells([f"{c}{row}" for c in columns])
    match.identity.update(extra)
    if region == "울진" and extra[f"AH{row}"] == "교체완료":
        match.serial = str(extra[f"AJ{row}"]).strip()
        item["imei"] = str(extra[f"AK{row}"]).strip()
        if not match.serial or not re.fullmatch(r"\d{15}", item["imei"]):
            raise ValueError("기존 교체 이력의 S/N 및 IMEI를 확인해 주세요.")
    guardians = [
        tuple(str(extra[f"{col}{row}"]).strip() for col in slot) for slot in slots
    ]
    item["guardians"] = [g for g in guardians if any(g)]
    return match


async def device_row(table, serial):
    def matches(value):
        return value == serial or (
            len(serial) == 4
            and re.fullmatch(r"[0-9]{8}", value)
            and value.endswith(serial)
        )

    rows = await table.matching_rows("C", matches)
    if len(rows) != 1:
        raise ValueError("지역 기기 시트에서 S/N이 일치하는 행이 한 개여야 합니다.")
    row = rows[0]
    data = await table.cells([f"{c}{row}" for c in "CDEFGHIJK"])
    if not matches(str(data[f"C{row}"])) or not re.fullmatch(
        r"\d{15}", str(data[f"D{row}"])
    ):
        raise ValueError("기기의 S/N 및 전체 IMEI를 확인해 주세요.")
    return row, data


def inventory_guardian(guardians, old_mobile):
    if old_mobile:
        same = [g for g in guardians if g[1] and phone(g[1]) == phone(str(old_mobile))]
        if same:
            return same[0]
    # Roster order is authoritative when inventory contact details are stale.
    # Never copy the old inventory guardian into a new installation.
    return next(iter(guardians), ("", "", ""))


async def transfer_plan(
    http, token, region, item, old_sn, new_sn, date_text, day
):
    cfg = REGIONS[region]
    table = await inventory_table(http, token, region)
    old, a = await device_row(table, old_sn)
    new, b = await device_row(table, new_sn)
    old_full, old_imei = str(a[f"C{old}"]), str(a[f"D{old}"])
    new_full, new_imei = str(b[f"C{new}"]), str(b[f"D{new}"])
    if old == new or old_imei == new_imei:
        raise ValueError("기존 기기와 교체 기기가 같습니다.")
    # A unique S/N plus matching IMEI identifies the old device even when its
    # inventory subscriber name is stale. Keep the original H snapshot for rechecks.
    imei_matches = item["imei"] == old_imei
    if (
        (not same_name(a[f"H{old}"], item["name"]) and not imei_matches)
        or (item["imei"] and not imei_matches)
        or (old_sn != old_full and not imei_matches)
    ):
        raise ValueError("기존 기기와 명부의 가입자 또는 IMEI가 다릅니다.")
    if any(b[f"{c}{new}"] for c in "EFGHIJK"):
        raise ValueError("교체할 기기에 설치 정보가 남아 있습니다.")
    # Preserve the existing installer before clearing the old installation.
    manager = a[f"E{old}"]
    if not isinstance(manager, str) or not manager.strip():
        raise ValueError("기기 시트 E열(설치자)의 기존 현지관리자 성함을 확인해 주세요.")
    name, mobile, relation = inventory_guardian(item["guardians"], a[f"K{old}"])
    note = (
        f"{date_text} {item['name']}님 기기교체 기존 S/N {old_sn} > 교체 S/N {new_sn}"
    )
    old_values = dict.fromkeys("EFGHIJK", "")
    new_values = dict(
        zip("EFGHIJK", (manager, day, "완료", item["name"], name, relation, mobile))
    )
    old_values.update(
        {"L": lambda v: history(v, note), cfg.holder: manager, cfg.checked: day}
    )
    new_values.update(
        {"L": lambda v: history(v, note), cfg.holder: "가입자 설치중", cfg.checked: day}
    )
    old_plan = await plan_row(table, old, a, old_values, [])
    new_plan = await plan_row(table, new, b, new_values, [])
    # Dates have formatted display values; Table.write verifies their numeric readback.
    identities = {
        f"{c}{row}": data[f"{c}{row}"]
        for row, data in ((old, a), (new, b))
        for c in "CDEH"
    }
    combined = SheetPlan(
        table,
        {**old_plan.before, **new_plan.before},
        identities,
        old_plan.changes + new_plan.changes,
        [old, new],
        [f"기존 S/N {old_full}", f"교체 S/N {new_full}"],
    )
    # Match the installation snapshots used to plan the transfer, including
    # pre-existing guardian details, against the rows actually being cleared.
    if await table.cells(list(a)) != a or await table.cells(list(b)) != b:
        raise ValueError("기기 설치 정보가 변경되었습니다.")
    return old_full, new_full, new_imei, combined


async def replacement_roster_plan(resolved, new_sn, new_imei, today):
    region, cfg, table, item = (
        resolved.region,
        resolved.config,
        resolved.table,
        resolved.item,
    )
    if region == "울진":
        line = f"{today:%y.%m.%d} {item['name']}님 기기교체"
        desired = {
            "AH": "교체완료",
            "AJ": new_sn,
            "AK": new_imei,
            "AS": lambda v: history(v, line),
        }
    elif region == "영덕":
        desired = {cfg.serial: new_sn, cfg.imei: new_imei}
    else:
        desired = {
            "AJ": "교체완료",
            "AK": (today - date(1899, 12, 30)).days,
        }
    return await plan_row(table, item["row"], resolved.identity, desired, list(desired))
