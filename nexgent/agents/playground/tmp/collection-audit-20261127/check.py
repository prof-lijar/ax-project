"""Read collection preflight data only; never invoke the mutation workflow."""
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import httpx
from dotenv import load_dotenv
from workflows.ax768 import device_collection as flow
from workflows.ax768 import collection_sheets as sheets
from workflows.ax768.collection_member import prepare_member
from workflows.ax768.member_identity import matching_members


async def main():
    load_dotenv(ROOT / '.env')
    message = '기기회수/철회요청/이은경/헌릉로8길58'
    request = flow.parse_collection(message, kakao=True)
    evidence = {'mode': 'read-only preflight; no business writes', 'parsed': request}
    async def guard(request):
        if request.method != 'GET' and not (
            request.method == 'POST' and request.url.host == 'api.ansimk.com'
            and request.url.path == '/token/'
        ):
            raise RuntimeError('Read-only audit rejected a non-read request')
    try:
        async with asyncio.timeout(120), httpx.AsyncClient(timeout=20, event_hooks={'request': [guard]}) as http:
            provider, key = flow.auth_settings()
            token = provider(os.environ[key])
            match = await sheets.resolve_collection_roster(http, token, request)
            region, item, sn = match.region, match.item, match.serial
            row = item['row']
            evidence['roster'] = {'region': region, **item, 'selected_serial': sn,
                'book': match.config.book, 'gid': match.config.roster_gid,
                'device_fields': await match.table.cells([f'{c}{row}' for c in ('Z', 'AA', 'AH', 'AJ', 'AK')])}
            print(json.dumps({'roster': evidence['roster']}, ensure_ascii=False), flush=True)
            table = await sheets.inventory_table(http, token, region)
            inv_row, identity, full_sn = await sheets.installed_device_row(table, item, sn)
            evidence['inventory'] = {'row': inv_row, 'serial': full_sn, 'identity': identity}
            client = flow.AnsimkMembersClient.from_env(http)
            await client.login()
            searched = await client.search(item['name'])
            evidence['master_search'] = [
                {'id': r['id'], 'name': r.get('full_name'), 'address': r.get('address')}
                for r in searched
            ]
            candidates = await matching_members(searched, item['name'], item['address'], region)
            evidence['identity_reviews'] = [r.get('identity_review') for r in candidates]
            evidence['master_candidates'] = []
            for candidate in candidates:
                detail = await client.detail(candidate['id'])
                evidence['master_candidates'].append({
                    'id': detail['id'], 'name': detail.get('full_name'),
                    'address': detail.get('address'),
                    'devices': [{k: d.get(k) for k in ('id', 'sn')} for d in detail.get('devices', [])],
                })
            try:
                await prepare_member(client, region, item, full_sn, flow.korea_today(), sn, reason=request['reason'])
                evidence['master_preflight'] = 'passed'
            except ValueError as exc:
                evidence['master_preflight'] = str(exc)
    except Exception as exc:
        evidence['error'] = {'type': type(exc).__name__, 'message': str(exc)}
    Path(__file__).with_name('result.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(evidence, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    asyncio.run(main())
