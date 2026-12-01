"""Kakao reply fields for the new subscriber installation workflow."""

import re
import unicodedata


def installation_addressee(consent: str) -> str:
    names = []
    for raw in unicodedata.normalize("NFKC", consent).splitlines():
        line = raw.strip()
        label, colon, value = line.partition(":")
        if colon:
            if re.sub(r"[\s/]", "", label) not in {"가입자", "가입자명", "가입자성명"}:
                continue
        else:
            match = re.fullmatch(r"가입자(?:\s*성명)?\s+([가-힣]{2,10}(?:_[가-힣]{2,10})?)", line)
            if not match:
                continue
            value = match[1]
        names.append(value.strip())
    name = "가입자"
    if len(names) == 1 and re.fullmatch(r"[가-힣]{2,10}(?:_[가-힣]{2,10})?", names[0]):
        name = names[0]

    return name


def new_installation_items(receipts, signal):
    labels = (("roster", "가입자 명부 시트 기재"), ("inventory", "디바이스 설치 시트 기재"),
              ("member", "마스터페이지 가입자 및 보호자 추가"))
    statuses = {"updated": "완료", "skipped": "미진행", "blocked": "보류", "unknown": "저장 여부 미확인"}
    return [{"stage": key, "label": label, "status": "홀딩" if signal == "disconnected" else statuses[receipts[key]["status"]]}
            for key, label in labels]
