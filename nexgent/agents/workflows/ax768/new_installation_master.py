"""Register the subscriber, install the device at home and link the guardians."""

import os
import re

from ax_integrations.road_address import road_parts
from ax_integrations.subscriber_identity import matching_subscriber_names

from workflows.ax768.collection_member import positive_id, same_serial
from workflows.ax768.collection_sheets import full_serial
from workflows.ax768.information_policy import phone
from workflows.ax768.installation_consent import (
    formatted_phone,
)
from workflows.ax768.member_address import compact, reviewed_address_matches

INSTALL_PLACE = "집"


async def matching_device(client, serial):
    """Resolve one device across padded and unpadded master S/N storage."""
    expected = full_serial(serial)
    if not expected:
        raise ValueError("설치 기기의 숫자 S/N을 확인해 주세요.")
    matches = {}
    # The master search matches stored text, so normalization after a padded-only
    # search cannot find a record stored as e.g. 2208. Inspect both query forms.
    for query in dict.fromkeys((expected, expected.lstrip("0") or "0")):
        for row in await client.search_devices(query):
            if not same_serial(expected, row.get("sn")):
                continue
            pk = positive_id(row)
            if pk in matches and matches[pk] != row:
                raise ValueError("조회 중 마스터 기기의 정보가 변경되었습니다.")
            matches[pk] = row
    if not matches:
        raise ValueError(f"전체 S/N {expected}과 일치하는 기기를 찾지 못했습니다.")
    if len(matches) != 1:
        raise ValueError(f"S/N {expected}과 일치하는 기기가 여러 대입니다.")
    device = next(iter(matches.values()))
    if "ward" not in device:
        raise ValueError("기기의 가입자 배정 정보를 확인할 수 없습니다.")
    return device


def road_text(address):
    # Daum Postcode appends a parenthesized neighborhood/building label after
    # the street number. Keep apartment/unit identifiers for identity matching.
    if road_parts(address):
        return address.strip()
    address = re.sub(
        r"(?<=\d)\s*\((?![^)]*\d+\s*(?:동|호|층))[^()]+\)", "", str(address or "")
    )
    return re.sub(r"(?<=로)\s+(?=\d+번?길)", "", address).strip()


async def ward_address(form, row):
    base = road_text(row.get("address"))
    detail = str(row.get("detailed_address") or "").strip()
    if detail and not compact(base).endswith(compact(detail)):
        base += " " + detail
    return await form.matches_address(base)


async def find_member(client, form):
    eligible, missing_detail = [], set()
    for summary in await client.search(form.name):
        row = await client.detail(positive_id(summary))
        if row.get("full_name") != summary.get("full_name") or not row.get("address"):
            raise ValueError("등록된 가입자 이름과 주소를 확인해 주세요.")
        if await ward_address(form, row):
            eligible.append(row)
        elif not row.get("detailed_address") and await form.matches_address(
            road_text(row.get("address")), include_detail=False
        ):
            eligible.append(row)
            missing_detail.add(row["id"])
    hits = await matching_subscriber_names(form.name, form.address, eligible)
    for row in hits:
        if row["id"] in missing_detail:
            raise ValueError("기존 가입자의 상세 주소를 확인해 주세요.")
        if phone(str(row.get("mobile") or "")) != form.mobile:
            raise ValueError("같은 이름·주소의 가입자 연락처가 다릅니다.")
    if len(hits) > 1:
        raise ValueError("마스터페이지에 같은 이름·주소의 가입자가 여러 명입니다.")
    return hits[0] if hits else None


async def find_guardian(client, person):
    # Master records can have either spelling, and the search can be literal.
    candidates = set()
    for query in (formatted_phone(person.mobile), person.mobile):
        for row in await client.search_guardians(query):
            if phone(str(row.get("mobile") or "")) == person.mobile:
                candidates.add(positive_id(row))
    if len(candidates) > 1:
        raise ValueError("동일한 연락처의 보호자가 여러 명입니다.")
    if not candidates:
        return None
    row = await client.guardian(candidates.pop())
    if (
        row.get("full_name") != person.name
        or phone(str(row.get("mobile") or "")) != person.mobile
        or not isinstance(row.get("wards"), list)
    ):
        raise ValueError("마스터페이지 보호자 이름·연락처·연결 정보를 확인해 주세요.")
    return row


async def search_juso(http, key, keyword):
    response = await http.post(
        "https://business.juso.go.kr/addrlink/addrLinkApi.do",
        data={
            "confmKey": key,
            "currentPage": "1",
            "countPerPage": "10",
            "keyword": keyword,
            "resultType": "json",
        },
    )
    if response.status_code != 200:
        raise ValueError("도로명주소 검색 결과를 확인하지 못했습니다.")
    data = response.json()["results"]
    rows = data.get("juso") or []
    if (
        data["common"]["errorCode"] != "0"
        or not isinstance(rows, list)
        or int(data["common"]["totalCount"]) != len(rows)
        or len(rows) > 10
    ):
        raise ValueError("도로명주소 검색 결과를 특정하지 못했습니다.")
    return rows


async def resolve_road(http, form):
    key = os.getenv("AX768_JUSO_API_KEY", "").strip()
    if form.verified_address or not key or form.parcels:
        return form.base_address
    roads = {
        r["roadAddrPart1"]
        for r in await search_juso(http, key, form.road)
        if await reviewed_address_matches(form.road, r["roadAddrPart1"], form.region)
    }
    if len(roads) != 1:
        raise ValueError("동의서의 도로명주소와 일치하는 건물을 확인해 주세요.")
    return roads.pop()


def linked(guardian, member_id, relation):
    matches = [w for w in guardian["wards"] if positive_id(w) == member_id]
    if len(matches) > 1 or matches and matches[0].get("relation") != relation:
        raise ValueError("가입자와 보호자의 등록된 관계를 확인해 주세요.")
    return bool(matches)


def installed_at_home(member, device):
    devices = member.get("devices") if member else []
    owner = device["ward"]
    if devices == [] and owner is None:
        return False
    if isinstance(owner, dict):
        owner = positive_id(owner)
    if (
        member
        and type(owner) is int
        and owner == positive_id(member)
        and isinstance(devices, list)
        and len(devices) == 1
        and positive_id(devices[0]) == positive_id(device)
        and same_serial(devices[0].get("sn"), device.get("sn"))
        and devices[0].get("place") == INSTALL_PLACE
    ):
        return True
    raise ValueError(
        "마스터페이지에서 기기의 배정 가입자, S/N 및 설치장소를 확인해 주세요."
    )


async def preflight(client, http, form):
    member = await find_member(client, form)
    device = await matching_device(client, form.serial)
    installed_at_home(member, device)
    road = None if member else await resolve_road(http, form)
    for person in form.guardians:
        guardian = await find_guardian(client, person)
        if guardian and member:
            linked(guardian, positive_id(member), person.relation)
    return road, positive_id(device), member.get("identity_review") if member else None


async def register_master(client, form, road, device_id, dispatch):
    row = await find_member(client, form)
    if not row:
        if not road:
            raise ValueError("가입자 조회 결과가 변경되었습니다.")
        note = f"{form.received:%y.%m.%d} 신규설치"
        dispatch()
        await client.create_member(
            {
                "full_name": form.name,
                "birth_date": form.birth.isoformat(),
                "gender": form.gender,
                "address": road,
                "detailed_address": form.detail,
                "mobile": formatted_phone(form.mobile),
                "general_notes": note,
            }
        )
        row = await find_member(client, form)
        if (
            not row
            or row.get("birth_date") != form.birth.isoformat()
            or row.get("gender") != form.gender
            or row.get("general_notes") != note
        ):
            raise ValueError("신규 가입자의 등록 정보를 확인하지 못했습니다.")
    member_id = positive_id(row)
    device = await matching_device(client, form.serial)
    if positive_id(device) != device_id:
        raise ValueError("마스터페이지 기기의 ID가 변경되었습니다.")
    if not installed_at_home(row, device):
        dispatch()
        await client.install(device_id, member_id, INSTALL_PLACE)
        saved_member = await client.detail(member_id)
        saved_device = await matching_device(client, form.serial)
        if positive_id(saved_device) != device_id or not installed_at_home(
            saved_member, saved_device
        ):
            raise ValueError(
                "마스터페이지에 저장된 기기 설치 정보를 확인하지 못했습니다."
            )
    for person in form.guardians:
        await register_guardian(client, person, member_id, dispatch)
    return member_id


async def register_guardian(client, person, member_id, dispatch):
    """Verify the guardian, subscriber and relation after creating a new link."""
    guardian = await find_guardian(client, person)
    if not guardian:
        dispatch()
        await client.create_guardian(person.name, formatted_phone(person.mobile))
        guardian = await find_guardian(client, person)
    if not guardian:
        raise ValueError("보호자 등록을 확인하지 못했습니다.")
    if not linked(guardian, member_id, person.relation):
        dispatch()
        await client.link_guardian(positive_id(guardian), member_id, person.relation)
        verified = await find_guardian(client, person)
        if (
            not verified
            or positive_id(verified) != positive_id(guardian)
            or not linked(verified, member_id, person.relation)
        ):
            raise ValueError("보호자와 가입자의 연결을 확인하지 못했습니다.")
        return True
    return False
