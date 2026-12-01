"""Resolve linked master records before mutation and verify each change separately."""

import re
from dataclasses import dataclass

from workflows.ax768.collection_sheets import full_serial, history
from workflows.ax768.information_policy import phone, valid_phone
from workflows.ax768.member_identity import matching_members
from workflows.ax768.member_note import identity, notes_of


def positive_id(row):
    if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] <= 0:
        raise ValueError("연결된 기록의 ID를 확인해 주세요.")
    return row["id"]


def same_serial(reference, stored):
    """Ignore leading-zero padding on numeric serials, never a nonzero prefix."""
    if reference and str(stored or "") == reference:
        return True
    normalized = full_serial(reference)
    return bool(normalized) and normalized == full_serial(stored)


def only_link(row, key):
    items = row.get(key)
    if not isinstance(items, list) or len(items) != 1:
        raise ValueError("설치된 기기가 하나인지 확인해 주세요.")
    positive_id(items[0])
    return items[0]


@dataclass(frozen=True)
class GuardianLink:
    guardian_id: int
    mobile: str


def guardian_links(row):
    items = row.get("guardians")
    if not isinstance(items, list):
        # ValueError preserves this actionable reason in the workflow receipt.
        raise ValueError("등록된 보호자 연결 정보를 확인해 주세요.")  # noqa: TRY004
    links = []
    seen = set()
    for item in items:
        guardian_id = positive_id(item)
        if guardian_id in seen:
            raise ValueError("등록된 보호자 연결 정보가 중복되어 있습니다.")
        seen.add(guardian_id)
        mobile = item.get("mobile")
        if not isinstance(mobile, str) or not valid_phone(mobile):
            raise ValueError("등록된 보호자 연락처를 확인해 주세요.")
        links.append(GuardianLink(guardian_id, mobile))
    return tuple(links)


@dataclass
class MemberPlan:
    identity: dict
    desired_name: str
    notes: str
    desired_notes: str
    device_id: int
    sn: str
    guardians: tuple[GuardianLink, ...]
    identity_review: dict | None = None
    device_imei: str = ""

    @property
    def member_id(self):
        return self.identity["member_id"]


async def check_guardian(client, plan, link, linked):
    matches = [
        g
        for g in await client.search_guardians(link.mobile)
        if phone(str(g.get("mobile") or "")) == phone(link.mobile)
        and positive_id(g) == link.guardian_id
    ]
    if len(matches) != 1:
        raise ValueError("등록된 보호자의 ID와 연락처가 일치하는지 확인해 주세요.")
    guardian = await client.guardian(link.guardian_id)
    wards = guardian.get("wards")
    if (
        positive_id(guardian) != link.guardian_id
        or phone(str(guardian.get("mobile") or "")) != phone(link.mobile)
        or not isinstance(wards, list)
    ):
        raise ValueError("보호자 연락처 또는 연결 정보를 확인해 주세요.")
    ward_ids = [positive_id(w) for w in wards]
    if len(ward_ids) != len(set(ward_ids)):
        raise ValueError("보호자의 가입자 연결 정보가 중복되어 있습니다.")
    if (plan.member_id in ward_ids) != linked:
        raise ValueError("회수 대상 가입자와 보호자의 연결 상태가 변경되었습니다.")
    return set(ward_ids)


async def prepare_member(client, region, item, sn, today, note_sn, *, reason=""):
    candidates = await matching_members(
        await client.search(item["name"]), item["name"], item["address"], region
    )
    if len(candidates) != 1:
        raise ValueError(
            "마스터페이지에서 이름과 주소가 같은 가입자 한 명을 확인해 주세요."
        )
    selected = identity(candidates[0])
    desired_name = item["name"].strip() + "_회수완료"
    if len(desired_name) > 100:
        raise ValueError("회수완료로 저장할 가입자 이름을 확인해 주세요.")
    row = await client.detail(selected["member_id"])
    if identity(row) != selected:
        raise ValueError("가입자 정보가 변경되었습니다.")
    device = only_link(row, "devices")
    guardians = guardian_links(row)
    device_imei = ""
    if sn is None:
        # A missing roster S/N may be resolved from this uniquely matched member.
        sn = full_serial(device.get("sn"))
        if not sn:
            raise ValueError("마스터페이지 설치 기기의 S/N을 확인해 주세요.")
        note_sn = sn
        device_imei = str(device.get("imei") or "").strip()
        if device_imei and not re.fullmatch(r"[0-9]{15}", device_imei):
            raise ValueError("마스터페이지 설치 기기의 IMEI를 확인해 주세요.")
        if device_imei and item["imei"] and device_imei != item["imei"]:
            raise ValueError("마스터페이지 설치 기기와 명부 IMEI가 다릅니다.")
    if not same_serial(sn, device.get("sn")):
        raise ValueError("마스터페이지 설치 기기와 명부 S/N이 다릅니다.")
    notes = notes_of(row)
    visit = "/".join(filter(None, ("기기회수", reason, note_sn)))
    desired = history(notes, f"{today:%y.%m.%d} [현지관리자 방문] {visit}")
    if len(desired) > 2000:
        raise ValueError("일반 사항이 2,000자를 초과합니다.")
    plan = MemberPlan(
        selected,
        desired_name,
        notes,
        desired,
        device["id"],
        sn,
        guardians,
        candidates[0].get("identity_review"),
        device_imei,
    )
    for guardian in guardians:
        await check_guardian(client, plan, guardian, True)
    return plan


async def check_member(client, plan, *, installed, guardians, closed=False):
    row = await client.detail(plan.member_id)
    expected = dict(plan.identity)
    if closed:
        expected["name"] = plan.desired_name
    if identity(row) != expected or notes_of(row) != (
        plan.desired_notes if closed else plan.notes
    ):
        raise ValueError("마스터페이지 이름·주소·일반 사항을 확인해 주세요.")
    if installed:
        device = only_link(row, "devices")
        if device["id"] != plan.device_id or not same_serial(plan.sn, device.get("sn")):
            raise ValueError("설치 기기가 변경되었습니다.")
        if (
            plan.device_imei
            and str(device.get("imei") or "").strip() != plan.device_imei
        ):
            raise ValueError("설치 기기의 IMEI가 변경되었습니다.")
    elif row.get("devices") != []:
        raise ValueError("설치 해제를 확인하지 못했습니다.")
    actual = {link.guardian_id: phone(link.mobile) for link in guardian_links(row)}
    expected_guardians = {link.guardian_id: phone(link.mobile) for link in guardians}
    if actual != expected_guardians:
        raise ValueError("등록된 보호자 연결 또는 연락처가 변경되었습니다.")


async def apply_member(client, plan, progress, dispatch):
    # The API receipt accepts at most 20 changes. Keep multi-guardian progress
    # bounded while recording counts and the last verified ID for recovery.
    guardian_progress = {}

    def record(label, guardian):
        if len(plan.guardians) == 1:
            progress.append(label)
            return
        index, count = guardian_progress.get(label, (len(progress), 0))
        if count == 0:
            progress.append("")
        count += 1
        progress[index] = (
            f"{label} ({count}명, 마지막 보호자 ID {guardian.guardian_id})"
        )
        guardian_progress[label] = (index, count)

    remaining_guardians = list(plan.guardians)
    await check_member(client, plan, installed=True, guardians=remaining_guardians)
    for guardian in plan.guardians:
        await check_guardian(client, plan, guardian, True)
    dispatch()
    await client.uninstall(plan.device_id)
    await check_member(client, plan, installed=False, guardians=remaining_guardians)
    progress.append("기기 설치 해제 확인")
    for guardian in plan.guardians:
        await check_member(client, plan, installed=False, guardians=remaining_guardians)
        linked_wards = await check_guardian(client, plan, guardian, True)
        await client.unlink_guardian(plan.member_id, guardian.guardian_id)
        remaining_guardians.remove(guardian)
        await check_member(client, plan, installed=False, guardians=remaining_guardians)
        record("가입자에서 보호자 연결 해제 확인", guardian)
        remaining_wards = await check_guardian(client, plan, guardian, False)
        if not (linked_wards - {plan.member_id}) <= remaining_wards:
            raise ValueError("보호자와 다른 가입자의 연결 유지를 확인하지 못했습니다.")
        if remaining_wards:
            record("다른 가입자와 연결된 보호자 계정 유지 확인", guardian)
        else:
            await client.delete_guardian(guardian.guardian_id)
            if not await client.guardian_deleted(guardian.guardian_id):
                raise ValueError("보호자 ID 삭제를 확인하지 못했습니다.")
            remaining = await client.search_guardians(guardian.mobile)
            if any(positive_id(g) == guardian.guardian_id for g in remaining):
                raise ValueError("보호자 삭제를 확인하지 못했습니다.")
            record("보호자 삭제 확인", guardian)
    await check_member(client, plan, installed=False, guardians=())
    await client.close_member(plan.member_id, plan.desired_name, plan.desired_notes)
    await check_member(client, plan, installed=False, guardians=(), closed=True)
    progress.append("가입자명 및 일반 사항 저장 확인")
