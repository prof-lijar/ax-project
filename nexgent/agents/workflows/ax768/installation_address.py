"""Verify a road address in Kakao Maps before planning installation writes."""

import asyncio
import re
from dataclasses import replace

from ax_integrations.road_address import road_parts
from playwright.async_api import Error as BrowserError
from playwright.async_api import async_playwright

from workflows.ax768.installation_consent import MUNICIPALITIES

LOOKUP_ERROR = "카카오맵 검색 결과에서 설치 주소를 하나로 확인하지 못했습니다. 지역과 건물번호를 확인해 주세요."
ADDRESS_ITEMS = '[id="info.search.address.list"] > .AddressItem'
EXTRACT_ADDRESSES = """items => items.map(item => ({
    road: item.querySelector('[data-id="name"]')?.textContent?.trim() || '',
    parcels: [...item.querySelectorAll('[data-address]')].map(el => el.dataset.address)
}))"""


async def search_kakao_address(road):
    """Read the address section only, in a fresh browser with a bounded lifetime."""
    try:
        async with asyncio.timeout(45), async_playwright() as playwright:
            browser = await playwright.chromium.launch()
            try:
                context = await browser.new_context(service_workers="block")

                async def read_only(route):
                    # Kakao initializes anonymous search sessions with these POSTs.
                    if route.request.method in {"GET", "HEAD", "OPTIONS"} or (
                        route.request.method == "POST"
                        and route.request.url
                        in {
                            "https://map.kakao.com/api/v1/settings/web/gate-token/challenge",
                            "https://map.kakao.com/api/v1/settings/web/gate-token",
                        }
                    ):
                        await route.continue_()
                    else:
                        await route.abort()

                await context.route("**/*", read_only)
                # Kakao can briefly show "no results" while a submitted search
                # is settling. Confirm that state in fresh pages before failing.
                for attempt in range(3):
                    page = await context.new_page()
                    page.set_default_timeout(15000)
                    await page.goto(
                        "https://map.kakao.com/",
                        # The textbox exists before Kakao attaches its submit handler.
                        wait_until="load",
                    )
                    search = page.locator('[id="search.keyword.query"]')
                    await search.fill(road)
                    await search.press("Enter")
                    items = page.locator(ADDRESS_ITEMS)
                    # Kakao keeps a hidden no-results heading ahead of real results.
                    # Only visible outcomes may win the combined wait.
                    no_results = page.get_by_text(
                        re.compile(r"검색\s+결과가\s+없어요")
                    ).filter(visible=True)
                    await (
                        items.filter(visible=True)
                        .first.or_(no_results)
                        .first.wait_for(state="visible")
                    )
                    if await no_results.is_visible():
                        if attempt < 2:
                            continue
                        raise ValueError(
                            "카카오맵에서 입력 주소의 검색 결과가 없습니다. 도로명과 건물번호를 확인해 주세요."
                        )
                    count = await page.locator(
                        '[id="info.search.address.cnt"]'
                    ).inner_text()
                    rows = await items.evaluate_all(EXTRACT_ADDRESSES)
                    if (
                        not re.fullmatch(r"[0-9,]+", count)
                        or int(count.replace(",", "")) != len(rows)
                        or not 0 < len(rows) <= 20
                        or await page.locator(
                            '[id="info.search.address.more"]'
                        ).is_visible()
                    ):
                        raise ValueError(LOOKUP_ERROR)
                    return rows
            finally:
                await browser.close()
    except (BrowserError, TimeoutError):
        raise ValueError(
            "카카오맵 주소 검색에 실패했습니다. 다시 시도해 주세요."
        ) from None


def local_area(area, region):
    """Remove only this region's province/municipality, retaining local conflicts."""
    tokens = area.split()
    provinces = ("경기", "경기도") if region == "광명" else ("경북", "경상북도")
    if tokens and tokens[0] in provinces:
        tokens.pop(0)
    if tokens and tokens[0] == MUNICIPALITIES[region]:
        tokens.pop(0)
    return tokens


def verified_road_matches(reference, stored, region):
    """Allow omitted locality, but never change an explicit locality, street or unit."""
    first, second = road_parts(reference), road_parts(stored)
    if not first or not second or first[1] != second[1]:
        return False
    left, right = local_area(first[0], region), local_area(second[0], region)
    return not left or not right or left == right


def select_address(form, rows):
    submitted = road_parts(form.road)
    if not submitted:
        raise ValueError(LOOKUP_ERROR)
    candidates = set()
    for row in rows:
        road = " ".join(str(row.get("road") or "").split())
        parsed = road_parts(road)
        if (
            not parsed
            or parsed[1][1:] != submitted[1][1:]
            or re.findall(r"\d+", submitted[1][0]) != re.findall(r"\d+", parsed[1][0])
        ):
            continue
        area = parsed[0].split()
        if len(area) < 2:
            continue
        region = next(
            (
                r
                for r, municipality in MUNICIPALITIES.items()
                if area[1] == municipality
            ),
            None,
        )
        if region is None and not form.region:
            raise ValueError(LOOKUP_ERROR)
        if region is None or (form.region and form.region != region):
            continue
        provinces = ("경기", "경기도") if region == "광명" else ("경북", "경상북도")
        if area[0] not in provinces:
            continue
        locality = area[2:]
        if region == "광명" and not locality:
            # Kakao puts the legal dong in the paired parcel, not the road label.
            dongs = set()
            for parcel in row.get("parcels", []):
                match = re.fullmatch(
                    r"(?:(?:경기|경기도) 광명시 )?([가-힣0-9]+동) (?:산\s*)?\d+(?:-\d+)?",
                    parcel,
                )
                if match:
                    dongs.add(match[1])
            if len(dongs) != 1:
                raise ValueError(LOOKUP_ERROR)
            locality = [dongs.pop()]
        suffix = "동" if region == "광명" else "[읍면]"
        if len(locality) != 1 or not re.fullmatch(rf"[가-힣0-9]+{suffix}", locality[0]):
            raise ValueError(LOOKUP_ERROR)
        road = " ".join([*area[:2], *locality, *parsed[1][:2]])
        explicit = local_area(submitted[0], region)
        if not explicit or explicit == locality:
            candidates.add(road)
    if len(candidates) != 1:
        raise ValueError(LOOKUP_ERROR)
    return candidates.pop()


async def resolve_installation_address(form):
    # Parcel-only results keep the existing verified master-postcode policy.
    if not form.road:
        return form
    road = select_address(form, await search_kakao_address(form.road))
    municipality = road_parts(road)[0].split()[1]
    region = next(r for r, value in MUNICIPALITIES.items() if value == municipality)
    return replace(form, region=region, road=road, verified_address=True)
