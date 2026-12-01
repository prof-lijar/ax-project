"""Slash commands from section 6 of the Kakao operations manual."""

import re
import unicodedata

REASONS = {
    s.replace(" ", ""): s
    for s in ("철회 요청", "사망", "장기입원", "장기 외출", "타지역 이사")
}
NAME = re.compile(r"[가-힣]{2,10}(?:_[가-힣]{2,10})?")
SERIAL = re.compile(r"(?:[0-9]{4}|[0-9]{8})")
ROAD = re.compile(
    r"(?:(?P<area>[가-힣0-9·. ]+) )?(?P<street>[가-힣a-zA-Z0-9·.]+(?:로|길))"
    r"(?:\s*(?P<number>[0-9]+(?:\s*-\s*[0-9]+)?)(?P<detail>(?:[ ,(].*)?))?"
)
AREA = re.compile(
    r"서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주|[가-힣0-9·.]+[시도군구읍면동리가]"
)
OTHER_ACTIONS = {
    "기기교체",
    "기기분실",
    "설치확인",
    "고장확인",
    "신규설치",
    "가입자신규설치",
    "정보수정",
    "정보변경",
    "정보확인&수정",
    "보호자추가",
    "보호자수정",
    "기기위치조정",
    "위치조정",
    "위치변경",
    "위치점검",
    "기기이동",
    "전원연결",
    "기기전원연결",
    "전원접속",
}
FORMAT = "회수 사유와 가입자명, 주소 또는 S/N을 확인해 주세요. 동명이인은 이름과 주소를 함께 입력해 주세요."
HOLD = re.compile(
    r"취소|보류|예시|예정|미회수|미완료|하지\s*마|아님|하지\s*않|안\s*(?:함|했|됨)|회수\s*(?:필요|요청|전\b)|[?？]"
)


def road_location(value):
    text = " ".join(unicodedata.normalize("NFKC", str(value)).split())
    text = re.sub(r"(?<=로) +(?=[0-9]+(?:번)?길)", "", text)
    match = ROAD.fullmatch(text)
    if match and all(AREA.fullmatch(token) for token in (match["area"] or "").split()):
        return match
    return None


def collection_command(message):
    text = unicodedata.normalize("NFKC", message).strip()
    fields = [field.strip() for field in text.split("/")]
    actions = [
        i for i, field in enumerate(fields) if "".join(field.split()) == "기기회수"
    ]
    if (
        len(actions) != 1
        or len(fields) not in (3, 4)
        or not all(0 < len(field) <= 500 for field in fields)
        or len(text.splitlines()) != 1
        or any("".join(field.split()) in OTHER_ACTIONS for field in fields)
        or HOLD.search(text)
    ):
        raise ValueError(FORMAT)
    fields.pop(actions[0])
    result = {"name": "", "address": "", "reason": ""}
    ambiguous = []
    for field in fields:
        reason = REASONS.get("".join(field.split()))
        if reason:
            key, value = "reason", reason
        elif SERIAL.fullmatch(field):
            key, value = "serial", field
        elif NAME.fullmatch(field) and road_location(field):
            ambiguous.append(field)
            continue
        elif road_location(field):
            key, value = "address", field
        elif NAME.fullmatch(field.removesuffix("님")):
            key, value = "name", field.removesuffix("님")
        else:
            raise ValueError(FORMAT)
        if result.get(key):
            raise ValueError(FORMAT)
        result[key] = value
    if ambiguous:
        missing = [key for key in ("name", "address") if not result[key]]
        if len(ambiguous) != 1 or len(missing) != 1:
            raise ValueError(
                "가입자명에는 님을, 도로명에는 지역 또는 건물번호를 함께 입력해 주세요."
            )
        result[missing[0]] = ambiguous[0]
    identity = {key for key in ("name", "address", "serial") if result.get(key)}
    if identity != {"name", "address"} and (not result["reason"] or len(identity) != 1):
        raise ValueError(FORMAT)
    return result
