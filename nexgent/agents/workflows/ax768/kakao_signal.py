"""Signal evidence for Kakao replacement and fault requests."""

import asyncio

import httpx
from ax_integrations.ansimk import AnsimkClient

from workflows.ax768.new_installation import check_signal

SIGNAL_INTERVAL = 15.0
FAULT_WINDOW = 180.0


async def observe_signal(imei, serial=None, *, fault=False):
    loop = asyncio.get_running_loop()
    checks = 0
    first_disconnect = None
    uncertain = False
    async with httpx.AsyncClient(timeout=35, follow_redirects=False) as http:
        client = AnsimkClient.from_env(http)
        while True:
            started = loop.time()
            status = await check_signal(client, imei, serial, started + 35)
            now = loop.time()
            checks += 1
            uncertain |= status == "unverified"
            if status == "confirmed" or (fault and uncertain):
                break
            if not fault and checks == 2:
                status = "unverified" if uncertain else "disconnected"
                break
            if first_disconnect is None:
                first_disconnect = now
            if fault and now - first_disconnect >= FAULT_WINDOW:
                break
            next_check = now + SIGNAL_INTERVAL
            if fault:
                next_check = min(next_check, first_disconnect + FAULT_WINDOW)
            await asyncio.sleep(max(0, next_check - now))
    return {
        "signal_status": status,
        "signal_checks": checks,
        "signal_window_seconds": int(now - first_disconnect)
        if first_disconnect is not None
        else 0,
    }
