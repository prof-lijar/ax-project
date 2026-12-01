"""Repeat address decisions over a verified snapshot without further Sheet reads."""

import asyncio
import json
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

from ax_integrations.address_correction import correct_roster_address
from ax_integrations.chat import OpenAICompatibleSettings
from workflows.ax768.member_address import roster_address_matches

ROOT = Path(__file__).resolve().parents[2]


async def main():
    load_dotenv(ROOT / ".env")

    endpoint = urlsplit(OpenAICompatibleSettings.from_env().base_url)
    if (endpoint.hostname, endpoint.port) != ("192.168.0.17", 8000):
        raise RuntimeError("Only the verified private LAN model is allowed")
    snapshot = json.loads(
        (ROOT / "playground/tmp/address-typo-live-result.json").read_text()
    )
    addresses = list(
        dict.fromkeys(
            match["address"] for result in snapshot for match in result["matches"]
        )
    )
    results = []
    async with asyncio.timeout(90):
        for attempt in range(3):
            for address in ("헌릉로8길58", "현릉로8길58"):
                matches = [
                    stored
                    for stored in addresses
                    if await roster_address_matches(address, stored, "울진")
                ]
                correction = None
                if not matches:
                    correction = await correct_roster_address(
                        address, addresses, name="이은경"
                    )
                    matches = [correction["corrected"]] if correction else []
                result = {
                    "attempt": attempt + 1,
                    "input_address": address,
                    "matches": matches,
                    "correction": correction,
                }
                results.append(result)
                print(json.dumps(result, ensure_ascii=False), flush=True)
    output = {
        "mode": "address decisions over live-read snapshot; no business writes or new Sheet reads",
        "roster_evidence": "playground/tmp/address-typo-live-result.json",
        "live_repeat_limitation": "Repeated full roster reads stopped at Google Sheets HTTP 429",
        "results": results,
    }
    (ROOT / "playground/tmp/loss-address-stability-result.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    asyncio.run(main())
