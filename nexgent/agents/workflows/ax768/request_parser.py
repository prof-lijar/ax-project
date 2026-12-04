"""Deterministic extraction for one Korean service request; never fixes a name."""

import re
import unicodedata

from ax_integrations.road_address import road_parts

REGISTERED_NAME = r"[가-힣]{2,10}(?:_[가-힣]{2,10})?"
MANAGER_ALIASES = {"삼": "정춘삼", "영덕꽃집": "이지헌"}


def manager_name(sender):
    sender = sender.strip()
    name = MANAGER_ALIASES.get(sender, sender)
    if not re.fullmatch(r"[가-힣]{2,10}", name):
        raise ValueError("카톡을 보낸 현지관리자의 성함을 입력해 주세요.")
    return name


ROAD = re.compile(
    r"[가-힣A-Za-z0-9·.]+(?:로\s+\d+(?:번)?길|로|길)\s*\d+(?:\s*-\s*\d+)?"
)


def compact_name(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(value)))


def parse_request(message):
    if not isinstance(message, str) or not 0 < len(message.strip()) <= 8000:
        raise ValueError("이름과 주소가 포함된 요청을 1~8,000자로 입력해 주세요.")
    text = unicodedata.normalize("NFKC", message).strip(" \t\r\n\"'“”‘’")
    text = re.sub(r"^\d+[.)]?\s+(?=[가-힣])", "", text)
    # Circled enumeration becomes a leading digit without a space under NFKC.
    if message.lstrip()[:1] in "①②③④⑤⑥⑦⑧⑨":
        text = re.sub(r"^\d+\s*", "", text)
    addresses = list(ROAD.finditer(text))
    if len(addresses) > 1:
        raise ValueError("한 번에 한 사람의 이름과 주소를 입력해 주세요.")
    # The unified dispatcher places the complete reviewed address before the name.
    command = re.fullmatch(
        rf"(.+) ({REGISTERED_NAME})님 (?:기기위치조정|전원연결) 신호확인요\.", text
    )
    if command and (
        road_parts(command[1]) or ("," in command[1] and ROAD.search(command[1]))
    ):
        return {
            "name": command[2],
            "address": re.sub(r"(?<=[로길])\s*(?=\d)", " ", command[1]),
            "mode": "name_address",
        }
    road = addresses[0] if addresses else None
    address = re.sub(r"\s*-\s*", "-", road.group()) if road else None
    if address:
        address = re.sub(r"(?<=[로길])\s*(?=\d)", " ", address)
    honorifics = list(re.finditer("님", text))
    if len(honorifics) > 1:
        raise ValueError("한 번에 한 사람의 요청만 입력해 주세요.")
    if honorifics:
        end = honorifics[0].start()
        name = text[road.end() : end] if road and road.end() <= end else text[:end]
    elif road:
        suffix = text[road.end() :].strip()
        name = suffix.split(",")[1] if suffix.startswith(",") else suffix.split(",")[0]
    else:
        # A standalone Korean name needs no honorific or request suffix.
        # Keep free-form instructions out of the name field: only the known
        # signal-check suffix is accepted when additional words are present.
        match = re.fullmatch(
            r"([가-힣]{2,5})(?:\s+신호\s*확인\s*(?:요|해주세요|해\s*주세요|부탁드립니다)?[.!?。~]*)?",
            text,
        )
        if not match:
            raise ValueError(
                "이름을 확인할 수 없습니다. 예: '김순옥' 또는 '울진북로 164 김순옥님 신호확인요.'"
            )
        name = match.group(1)
    name = compact_name(name.strip(" ,&"))
    # Keep registered prefixes such as 넥스터_ intact for exact name/address lookup.
    if not re.fullmatch(REGISTERED_NAME, name):
        raise ValueError("이름을 확인할 수 없습니다. 주소 뒤에 이름을 입력해 주세요.")
    if not address and "사진" in text:
        raise ValueError("사진에 있는 주소를 텍스트로 함께 입력해 주세요.")
    return {
        "name": name,
        "address": address,
        "mode": "name_address" if address else "name_only",
    }


def kakao_request(state):
    if "source" not in state and "kakao_version" not in state:
        return False
    if state.get("source") != "kakao" or state.get("kakao_version") != "1":
        raise ValueError("카카오 요청 버전을 확인해 주세요.")
    return True
