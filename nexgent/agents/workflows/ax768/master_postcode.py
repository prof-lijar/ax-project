"""Resolve a consent parcel in the signed-in master subscriber address picker."""

import asyncio
import re
from dataclasses import replace
from urllib.parse import urlsplit

from playwright.async_api import Error as BrowserError
from playwright.async_api import async_playwright

from workflows.ax768.installation_consent import MUNICIPALITIES, ROAD_ADDRESS
from workflows.ax768.member_address import reviewed_address_matches

MEMBERS_URL = "https://admin.ansimk.com/members"
AMBIGUOUS = "마스터페이지 주소 검색에서 지번과 우편번호를 하나로 특정하지 못했습니다."


async def search_master_postcode(client, parcel):
    credentials = await client.credentials()
    try:
        async with asyncio.timeout(60), async_playwright() as playwright:
            browser = await playwright.chromium.launch()
            try:
                context = await browser.new_context(service_workers="block")

                async def read_only(route):
                    req = route.request
                    if req.method in {"GET", "HEAD", "OPTIONS"} or (
                        req.method == "POST"
                        and req.url == "https://api.ansimk.com/token/"
                    ):
                        await route.continue_()
                    else:
                        await route.abort()

                await context.route("**/*", read_only)
                page = await context.new_page()
                page.set_default_timeout(12000)
                await page.goto(MEMBERS_URL, wait_until="domcontentloaded")
                password = page.locator("input[type=password]")
                await password.wait_for()
                if (
                    urlsplit(page.url).netloc != "admin.ansimk.com"
                    or urlsplit(page.url).scheme != "https"
                ):
                    raise ValueError("마스터페이지 로그인 주소를 확인해 주세요.")
                await page.locator(
                    "input:visible:not([type=password]):not([type=checkbox])"
                ).first.fill(credentials["username"])
                await password.fill(credentials["password"])
                await password.press("Enter")
                await page.wait_for_url(MEMBERS_URL)
                await page.get_by_role("button", name="+ 가입자 추가").click()
                await (
                    page.get_by_role("dialog")
                    .get_by_role("button", name="검색", exact=True)
                    .click()
                )
                async with page.expect_popup() as popup:
                    await page.get_by_role("button", name="주소 검색 열기").click()
                picker = await popup.value
                picker.set_default_timeout(12000)
                frame = picker.frame_locator("iframe")
                query = frame.locator("#region_name")
                await query.fill(parcel)
                await query.press("Enter")
                await frame.locator(
                    ".list_post_item, .paging_post, .no_result"
                ).first.wait_for()
                items = frame.locator(".list_post_item")
                if not await items.count() or not re.search(
                    r"\b1\s*/\s*1\b", await frame.locator(".paging_post").inner_text()
                ):
                    raise ValueError(AMBIGUOUS)
                return await items.evaluate_all("""items => items.map(item => ({
                    postcode: item.dataset.zonecode,
                    parcels: [...item.querySelectorAll('.txt_address[data-addr_type="J"]')].map(el => el.dataset.addr),
                    roads: [...item.querySelectorAll('.txt_address[data-addr_type="R"]')].map(el => el.dataset.addr),
                    incomplete: !!item.querySelector('[data-is_more="true"], [data-is_main_more="true"]'),
                    conflictingCode: [...item.querySelectorAll('[data-diff_zonecode]')].some(el =>
                        el.dataset.diff_zonecode && el.dataset.diff_zonecode !== item.dataset.zonecode)
                }))""")
            finally:
                await browser.close()
    except (BrowserError, TimeoutError):
        raise ValueError(
            "마스터페이지 로그인 또는 지번 주소 검색 결과를 확인하지 못했습니다."
        ) from None


async def resolve_parcel(client, form):
    (parcel,) = form.parcels
    municipality = MUNICIPALITIES[form.region]
    province = r"(?:경기|경기도)" if form.region == "광명" else r"(?:경북|경상북도)"
    prefix = rf"{province}\s+{municipality}\s+"
    parcels, roads = set(), set()
    for row in await search_master_postcode(client, parcel):
        if row["incomplete"]:
            raise ValueError(AMBIGUOUS)
        for full in row["parcels"]:
            if not re.match(prefix, full):
                continue
            # A consent can omit the town between the county and legal village.
            short = re.sub(rf"^({prefix})\S+[읍면]\s+(?=\S+리\s)", r"\1", full)
            if not (
                await reviewed_address_matches(parcel, short, form.region)
                or await reviewed_address_matches(parcel, full, form.region)
            ):
                continue
            if row["conflictingCode"] or not re.fullmatch(
                r"[0-9]{5}", row["postcode"] or ""
            ):
                raise ValueError(AMBIGUOUS)
            parcels.add((full, row["postcode"]))
            candidates = row["roads"] if len(row["parcels"]) == 1 else []
            roads.update(
                road
                for road in candidates
                if re.match(prefix, road) and ROAD_ADDRESS.fullmatch(road)
            )
            if not candidates:
                roads.add("")
    if len(parcels) != 1:
        raise ValueError(AMBIGUOUS)
    full, _ = parcels.pop()
    return replace(
        form, road=roads.pop() if len(roads) == 1 else "", parcels=(parcel, full)
    )
