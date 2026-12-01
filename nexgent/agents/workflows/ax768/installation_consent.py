"""Parse the operator-reviewed text of one new installation consent form."""

import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import date

from ax_integrations.road_address import road_parts

from workflows.ax768.member_address import (
    member_address_matches,
    reviewed_address_matches,
)
from workflows.ax768.request_parser import REGISTERED_NAME, manager_name

MUNICIPALITIES = {"울진": "울진군", "영덕": "영덕군", "광명": "광명시"}
ROAD_ADDRESS = re.compile(r"(.+?(?:로|길)\s*\d+(?:-\d+)?)(?:\s+(.+))?")
PARCEL_ADDRESS = re.compile(
    r"((?:(?:경상북도|경북|경기도|경기)\s+)?(?:울진군|영덕군|광명시)\s+"
    r"(?:[가-힣0-9]+[읍면]\s+)?[가-힣0-9]+[리동가]\s+(?:산\s*)?\d+(?:-\d+)?(?:번지)?)"
    r"(?:\s+(.+))?"
)


@dataclass(frozen=True)
class Guardian:
    name: str
    mobile: str
    relation: str


@dataclass(frozen=True)
class Consent:
    region: str
    serial: str
    name: str
    birth: date
    gender: str
    mobile: str
    road: str
    detail: str
    guardians: tuple[Guardian, ...]
    manager: str
    received: date
    parcels: tuple[str, ...] = ()
    verified_address: bool = False

    @property
    def base_address(self):
        return self.road or self.parcels[0]

    @property
    def address(self):
        return " ".join(filter(None, (self.base_address, self.detail)))

    @property
    def roster_address(self):
        base = self.base_address
        if self.verified_address and self.region in {"영덕", "울진"}:
            base = base.split(MUNICIPALITIES[self.region] + " ", 1)[1]
        return " ".join(filter(None, (base, self.detail)))

    async def matches_address(self, stored, *, include_detail=True):
        if self.verified_address and road_parts(stored):
            from workflows.ax768.installation_address import verified_road_matches

            reference = self.address if include_detail else self.base_address
            return verified_road_matches(reference, stored, self.region)
        addresses = [
            f"{base} {self.detail}" if include_detail and self.detail else base
            for base in (self.road, *self.parcels)
            if base
        ]
        if any(
            member_address_matches(value, stored, self.region) for value in addresses
        ):
            return True
        for value in addresses:
            if await reviewed_address_matches(value, stored, self.region):
                return True
        return False


def corrected_consent(form, correction):
    """Use the reviewed street spelling, retaining consent region and unit detail."""
    original = road_parts(form.road)
    corrected = road_parts(correction["corrected"])
    if not original or not corrected:
        raise ValueError("보정된 도로명 주소를 확인해 주세요.")
    area, (_, number, _), _ = original
    return replace(form, road=" ".join(filter(None, (area, corrected[1][0], number))))


def contact(value, guardian=False):
    if not re.fullmatch(r"0[0-9 ()-]+", value):
        raise ValueError("연락처를 확인해 주세요.")
    number = re.sub(r"[^0-9]", "", value)
    if (
        not re.fullmatch(r"0[0-9]{8,10}", number)
        or guardian
        and not re.fullmatch(r"01[016789][0-9]{7,8}", number)
    ):
        raise ValueError("가입자 및 보호자 연락처를 확인해 주세요.")
    return number


def formatted_phone(digits):
    """Format reviewed Korean contact numbers for subscriber records."""
    prefix_size = 2 if digits.startswith("02") else 3
    if digits.startswith("050") and len(digits) == 11:
        prefix_size = 4
    return f"{digits[:prefix_size]}-{digits[prefix_size:-4]}-{digits[-4:]}"


def parsed_birth(value, gender, received):
    match = re.fullmatch(r"(\d{6})(?:\s*-\s*([1-4]))?", value)
    sex = {
        "남": "M",
        "남성": "M",
        "남자": "M",
        "여": "F",
        "여성": "F",
        "여자": "F",
    }.get(gender)
    if gender and not sex:
        raise ValueError("성별을 확인해 주세요.")
    if match:
        digits, marker = match.groups()
        if marker:
            derived = "M" if marker in "13" else "F"
            if sex and derived != sex:
                raise ValueError("생년월일과 성별이 일치하지 않습니다.")
            sex = derived
            year = (1900 if marker in "12" else 2000) + int(digits[:2])
        elif 2000 + int(digits[:2]) > received.year:
            year = 1900 + int(digits[:2])
        else:
            raise ValueError(
                "생년월일의 네 자리 연도 또는 주민번호 성별 한 자리를 확인해 주세요."
            )
        birth = date(year, int(digits[2:4]), int(digits[4:]))
    else:
        if not re.fullmatch(r"[0-9]{4}[-.][0-9]{2}[-.][0-9]{2}|[0-9]{8}", value):
            raise ValueError("생년월일과 성별 한 자리만 확인해 주세요.")
        birth = date.fromisoformat(value.replace(".", "-"))
    if not sex or birth > received:
        raise ValueError("생년월일 및 성별을 확인해 주세요.")
    return birth, sex


def parse_consent(message, sender, received_date, today):
    received = date.fromisoformat(received_date)
    if received > today or received.isoformat() != received_date:
        raise ValueError("카톡 수신일을 확인해 주세요.")
    if not isinstance(message, str) or not 0 < len(message) <= 8000:
        raise ValueError("동의서 한 장의 정보를 입력해 주세요.")
    fields = {}
    aliases = {
        "SN": "sn",
        "시리얼번호": "sn",
        "가입자": "name",
        "가입자명": "name",
        "가입자성명": "name",
        "성별": "gender",
        "생년월일": "birth",
        "가입자생년월일": "birth",
        "가입자번호": "mobile",
        "가입자연락처": "mobile",
        "주소": "address",
        "도로명주소": "address",
        "지번주소": "address",
        "상세주소": "detail",
        "대상자와의관계": "g1relation",
        "관계": "g1relation",
    }
    for raw in unicodedata.normalize("NFKC", message).splitlines():
        line = raw.strip()
        if not line or re.fullmatch(
            r"(가입자\s*)?신규\s*설치|(?:개인정보\s*)?(?:수집[·ㆍ ]*이용\s*)?동의서",
            line,
        ):
            continue
        label, sep, value = line.partition(":")
        if not sep:
            labels = r"(?:S/?N|가입자(?:\s*(?:성명|번호|연락처|생년월일))?|성별|생년월일|상세\s*주소|주소|보호자\s*[12]?\s*(?:성명|이름|번호|연락처|관계)|대상자와의\s*관계)"
            parts = re.fullmatch(rf"({labels})\s+(.+)", line, re.IGNORECASE)
            if not parts:
                raise ValueError("동의서 텍스트의 항목명과 값을 확인해 주세요.")
            label, value = parts.groups()
        label = re.sub(r"[\s/]", "", label.upper())
        key = aliases.get(label)
        guardian = re.fullmatch(r"보호자([12]?)(성명|이름|번호|연락처|관계)", label)
        if guardian:
            key = (
                "g"
                + (guardian[1] or "1")
                + {
                    "성명": "name",
                    "이름": "name",
                    "번호": "mobile",
                    "연락처": "mobile",
                    "관계": "relation",
                }[guardian[2]]
            )
        if not key or key in fields or not value.strip():
            raise ValueError("동의서에 누락되거나 중복된 항목이 있습니다.")
        fields[key] = value.strip()
    required = {
        "sn",
        "name",
        "birth",
        "mobile",
        "address",
        "g1name",
        "g1mobile",
        "g1relation",
    }
    if not required <= fields.keys() or not re.fullmatch(r"[0-9]{1,8}", fields["sn"]):
        raise ValueError(
            "1~8자리 숫자 SN, 가입자 및 보호자의 필수 정보를 확인해 주세요."
        )
    if not re.fullmatch(REGISTERED_NAME, fields["name"]):
        raise ValueError("가입자 성명을 확인해 주세요.")
    birth, gender = parsed_birth(fields["birth"], fields.get("gender", ""), received)
    address = fields["address"]
    regions = [
        r
        for r, municipality in MUNICIPALITIES.items()
        if re.search(rf"(?:^|\s){r}(?:{municipality[-1]})?(?=\s)", address)
    ]
    address = re.sub(r"(?<=로)\s+(?=\d+번?길)", "", address)
    parcel = PARCEL_ADDRESS.fullmatch(address)
    matched = parcel or ROAD_ADDRESS.fullmatch(address)
    if len(regions) > 1 or not matched or len(address) > 350:
        raise ValueError(
            "울진·영덕·광명 중 한 지역과 도로명주소 또는 지번주소를 확인해 주세요."
        )
    if not regions:
        # Road-only input can acquire its municipality from a verified map result.
        # Explicit unsupported municipalities and parcel-only inputs stay strict.
        parsed = road_parts(matched[1]) if not parcel else None
        if not parsed or any(
            re.fullmatch(r"[가-힣0-9]+[시군구]", token) for token in parsed[0].split()
        ):
            raise ValueError(
                "울진·영덕·광명 지역의 도로명주소와 건물번호를 확인해 주세요."
            )
    detail = fields.get("detail", matched[2] or "")
    if "detail" in fields and matched[2] and matched[2] != detail:
        raise ValueError("상세 주소가 서로 다릅니다.")
    guardians = []
    for n in (1, 2):
        keys = [f"g{n}{k}" for k in ("name", "mobile", "relation")]
        if not any(k in fields for k in keys):
            continue
        if not all(k in fields for k in keys):
            raise ValueError("보호자 이름, 연락처 및 관계를 함께 입력해 주세요.")
        name, mobile, relation = (fields[k] for k in keys)
        if not re.fullmatch(REGISTERED_NAME, name) or not re.fullmatch(
            r"[가-힣 ]{1,20}", relation
        ):
            raise ValueError("보호자 성명과 관계를 확인해 주세요.")
        guardians.append(Guardian(name, contact(mobile, True), relation))
    if len({g.mobile for g in guardians}) != len(guardians):
        raise ValueError("보호자 연락처가 중복되었습니다.")
    return Consent(
        regions[0] if regions else "",
        fields["sn"].zfill(8),
        fields["name"],
        birth,
        gender,
        contact(fields["mobile"]),
        "" if parcel else matched[1],
        detail,
        tuple(guardians),
        manager_name(sender),
        received,
        (parcel[1].removesuffix("번지"),) if parcel else (),
    )
