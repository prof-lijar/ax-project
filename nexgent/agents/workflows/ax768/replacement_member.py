"""Replace a subscriber's installed device and preserve their service relationships."""

from dataclasses import dataclass

from workflows.ax768.collection_member import positive_id
from workflows.ax768.collection_sheets import history
from workflows.ax768.member_identity import matching_members
from workflows.ax768.member_note import identity, notes_of


@dataclass
class Swap:
    identity: dict
    old_id: int
    new_id: int
    old_sn: str
    new_sn: str
    new_imei: str
    place: str
    guardian_ids: tuple[int, ...]
    notes: str
    desired_notes: str
    identity_review: dict | None = None


def guardians(row):
    links = row.get("guardians")
    if not isinstance(links, list):
        raise TypeError("가입자의 보호자 연결 정보를 확인해 주세요.")
    return tuple(sorted(positive_id(g) for g in links))


async def matching_device(client, serial, imei=None):
    rows = [
        r for r in await client.search_devices(serial) if str(r.get("sn", "")) == serial
    ]
    if not rows:
        if imei is not None:
            matches = [
                row
                for row in await client.search_devices(imei)
                if str(row.get("imei", "")) == imei
            ]
            if len(matches) > 1:
                raise ValueError(
                    "지역 재고 IMEI와 일치하는 마스터 기기가 여러 대입니다."
                )
            if matches and "sn" in matches[0] and matches[0]["sn"] in (None, ""):
                raise ValueError(
                    f"재고 IMEI와 일치하는 기기의 S/N이 비어 있습니다. 기기의 S/N {serial}을 확인해 주세요."
                )
        raise ValueError(f"전체 S/N {serial}과 일치하는 기기를 찾지 못했습니다.")
    if len(rows) != 1:
        raise ValueError(f"S/N {serial}과 일치하는 기기가 여러 대입니다.")
    if imei is not None and str(rows[0].get("imei", "")) != imei:
        raise ValueError(f"S/N {serial}의 마스터 IMEI와 지역 재고 IMEI가 다릅니다.")
    if "ward" not in rows[0]:
        raise ValueError("기기의 가입자 배정 정보를 확인할 수 없습니다.")
    return rows[0]


async def available_device(client, serial, imei):
    device = await matching_device(client, serial, imei)
    if device["ward"] is not None:
        raise ValueError("마스터페이지에서 새 기기의 미설치 상태를 확인해 주세요.")
    return positive_id(device)


async def prepare_swap(client, region, item, old_full, new_full, new_imei, line):
    rows = await matching_members(
        await client.search(item["name"]), item["name"], item["address"], region
    )
    if len(rows) != 1:
        raise ValueError("마스터페이지에서 일치하는 가입자 한 명을 확인해 주세요.")
    row = await client.detail(positive_id(rows[0]))
    if identity(row) != identity(rows[0]):
        raise ValueError("가입자 정보가 변경되었습니다.")
    devices = row.get("devices")
    if (
        not isinstance(devices, list)
        or len(devices) != 1
        or str(devices[0].get("sn")) != old_full
    ):
        raise ValueError("마스터페이지의 설치 기기와 기존 S/N이 다릅니다.")
    old = devices[0]
    new_id = await available_device(client, new_full, new_imei)
    if positive_id(old) == new_id:
        raise ValueError("교체 대상 기기의 ID가 같습니다.")
    notes = notes_of(row)
    desired = history(notes, line)
    place = old.get("place") or ""
    if len(desired) > 2000 or not isinstance(place, str):
        raise ValueError("일반 사항 또는 기존 기기의 설치 위치를 확인해 주세요.")
    return Swap(
        identity(row),
        old["id"],
        new_id,
        old_full,
        new_full,
        new_imei,
        place,
        guardians(row),
        notes,
        desired,
        rows[0].get("identity_review"),
    )


async def check_member(client, swap, expected_device, notes):
    row = await client.detail(swap.identity["member_id"])
    if (
        identity(row) != swap.identity
        or guardians(row) != swap.guardian_ids
        or notes_of(row) != notes
    ):
        raise ValueError("가입자·보호자 또는 일반 사항이 변경되었습니다.")
    devices = row.get("devices")
    if (
        not isinstance(devices, list)
        or [(positive_id(d), str(d.get("sn"))) for d in devices] != expected_device
    ):
        raise ValueError("마스터페이지의 기기 설치 상태를 확인해 주세요.")
    if devices and (devices[0].get("place") or "") != swap.place:
        raise ValueError("기기 설치 위치를 확인해 주세요.")


async def apply_swap(client, swap, progress, dispatch):
    member_id = swap.identity["member_id"]
    old = [(swap.old_id, swap.old_sn)]
    new = [(swap.new_id, swap.new_sn)]
    await check_member(client, swap, old, swap.notes)
    if await available_device(client, swap.new_sn, swap.new_imei) != swap.new_id:
        raise ValueError("새 기기의 ID가 변경되었습니다.")
    dispatch()
    await client.uninstall(swap.old_id)
    await check_member(client, swap, [], swap.notes)
    progress.append("기존 기기 설치 해제 확인")
    if await available_device(client, swap.new_sn, swap.new_imei) != swap.new_id:
        raise ValueError("교체 기기의 배정 상태를 확인해 주세요.")
    await client.install(swap.new_id, member_id, swap.place)
    await check_member(client, swap, new, swap.notes)
    progress.append("새 기기 설치 확인")
    if swap.desired_notes != swap.notes:
        await client.write_notes(member_id, swap.desired_notes)
    await check_member(client, swap, new, swap.desired_notes)
    progress.append("기기교체 일반 사항 확인")
