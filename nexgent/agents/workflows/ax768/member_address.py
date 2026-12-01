"""Compare subscriber addresses from messages, rosters and member records."""

import re
import unicodedata

from ax_integrations.address_review import address_matches
from ax_integrations.road_address import same_road_address


def compact(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))


def member_address_matches(roster_address, member_address, region):
    """Accept equivalent road addresses and the roster region’s standard prefixes."""
    prefixes = {
        "울진": (("경상북도", "경북"), ("울진군",)),
        "영덕": (("경상북도", "경북"), ("영덕군",)),
        "광명": (("경기도", "경기"), ("광명시",)),
    }
    if region not in prefixes or not all(
        isinstance(v, str) and v.strip() for v in (roster_address, member_address)
    ):
        return False

    def canonical(value):
        value = unicodedata.normalize("NFKC", value).strip()
        for choices in prefixes[region]:
            value = re.sub(
                r"^(?:" + "|".join(map(re.escape, choices)) + r")\s+",
                "",
                value,
                count=1,
            )
        return compact(value)

    return (
        bool(canonical(roster_address))
        and canonical(roster_address) == canonical(member_address)
    ) or same_road_address(roster_address, member_address, prefixes[region])


async def reviewed_address_matches(reference, stored, region=None):
    if member_address_matches(reference, stored, region):
        return True
    return await address_matches(reference, stored, region)


roster_address_matches = reviewed_address_matches
