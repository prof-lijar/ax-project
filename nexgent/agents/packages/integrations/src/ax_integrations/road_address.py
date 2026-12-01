"""Match Korean road names and building numbers in full and abbreviated addresses."""

import re
import unicodedata

# Parentheses after a road address commonly contain a neighborhood/building label.
# Unit details can also appear there and must take part in the comparison.
ROAD = re.compile(
    r"(?:(?P<area>[가-힣0-9·. ]+) )?"
    r"(?P<street>[가-힣a-zA-Z0-9·.]+(?:로|길))\s*"
    r"(?P<number>[0-9]+(?:\s*-\s*[0-9]+)?)"
    r"(?:\s*\((?P<label>[^()]+)\))?(?: (?P<detail>[^()]+))?"
)
AREA = re.compile(
    r"서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주|[가-힣0-9·.]+[시도군구읍면동리가]"
)
UNIT = re.compile(r"[0-9A-Za-z]+\s*(?:동|호|층)|지하|[0-9]+\s*-\s*[0-9]+")


def road_parts(value):
    if not isinstance(value, str):
        return None
    text = " ".join(unicodedata.normalize("NFKC", value).split())
    text = re.sub(r"(?<=로)\s+(?=[0-9]+(?:번)?길)", "", text)
    match = ROAD.fullmatch(text)
    if not match:
        return None
    area = match["area"] or ""
    if any(not AREA.fullmatch(token) for token in area.split()):
        return None
    label = "".join((match["label"] or "").split())
    detail = "".join((match["detail"] or "").split())
    if UNIT.search(label):
        detail = label + detail
        label = ""
    return area, (match["street"], "".join(match["number"].split()), detail), label


def compatible_areas(left, right, prefixes):
    if not left or not right or left == right:
        return True
    if prefixes is None:
        # A shorter administrative address can omit leading province/city tokens.
        return left.endswith(" " + right) or right.endswith(" " + left)

    def local_area(area):
        tokens = area.split()
        for choices in prefixes:
            if tokens and tokens[0] in choices:
                tokens.pop(0)
        return tokens

    return local_area(left) == local_area(right)


def same_road_parts(first, second, prefixes=None):
    if not first or not second:
        return False
    area, building, label = first
    other_area, other_building, other_label = second
    return (
        building == other_building
        and compatible_areas(area, other_area, prefixes)
        and (not label or not other_label or label == other_label)
    )


def same_road_address(left, right, prefixes=None):
    return same_road_parts(road_parts(left), road_parts(right), prefixes)
