"""Read-only live roster resolution with the configured typo-review model."""
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import httpx
from dotenv import load_dotenv
from workflows.ax768 import device_loss
from workflows.ax768.collection_sheets import find_roster_matches
from workflows.ax768.installation_confirmation import confirmation_name


async def main():
    load_dotenv(ROOT / '.env')
    async def reads_only(request):
        if request.method != 'GET':
            raise RuntimeError('Business writes disabled')
    results = []
    async with asyncio.timeout(120), httpx.AsyncClient(timeout=20, event_hooks={'request': [reads_only]}) as http:
        provider, key = device_loss.auth_settings()
        token = provider(os.environ[key])
        for address in ('현릉로8길58', '헌릉로8길58'):
            message = f'기기분실/이은경/{address}'
            matches = await find_roster_matches(
                http, token, device_loss.parse_loss(message),
                device_loss.roster_address_matches, confirmation_name, include_device=True,
            )
            result = {'message': message, 'matches': [
                {'region': m.region, 'row': m.item['row'], 'address': m.item['address'],
                 'correction': m.item.get('address_correction')} for m in matches
            ]}
            results.append(result)
            print(json.dumps(result, ensure_ascii=False), flush=True)
    (ROOT / 'playground/tmp/address-typo-live-result.json').write_text(json.dumps(results, ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    asyncio.run(main())
