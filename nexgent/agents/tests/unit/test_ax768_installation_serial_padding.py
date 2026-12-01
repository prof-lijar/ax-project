import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from workflows.ax768.new_installation import check_signal
from workflows.ax768.new_installation_master import installed_at_home, matching_device


def device(sn="2208", pk=17):
    return {"id": pk, "sn": sn, "ward": None}


@pytest.mark.asyncio
@pytest.mark.parametrize("stored", ["2208", "00002208", "02208"])
@pytest.mark.parametrize("requested", ["2208", "00002208"])
async def test_master_normalizes_both_sides_and_filters_nonzero_prefix(
    stored, requested
):
    rows = [device(stored), device("00102208", 18), device(None, 19)]

    async def search(query):
        return deepcopy([r for r in rows if query in str(r["sn"])])

    client = SimpleNamespace(search_devices=AsyncMock(side_effect=search))
    assert await matching_device(client, requested) == rows[0]
    assert [c.args[0] for c in client.search_devices.call_args_list] == [
        "00002208",
        "2208",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "results",
    [
        [[], [device("00102208")]],
        [[device("00002208")], [device("2208", 18)]],
        [[device("00002208")], [{**device("00002208"), "ward": 99}]],
        [[], [{"id": 17, "sn": "2208"}]],
    ],
)
async def test_conflicts_or_missing_assignment_still_block(results):
    client = SimpleNamespace(search_devices=AsyncMock(side_effect=results))
    with pytest.raises(ValueError):
        await matching_device(client, "00002208")


@pytest.mark.asyncio
@pytest.mark.parametrize("serial", [None, "", "x2208", "100002208"])
async def test_invalid_requested_serial_blocks_before_search(serial):
    client = SimpleNamespace(search_devices=AsyncMock())
    with pytest.raises(ValueError):
        await matching_device(client, serial)
    client.search_devices.assert_not_called()


def test_installed_device_links_ignore_padding_only():
    member = {"id": 5, "devices": [{"id": 17, "sn": "00002208", "place": "집"}]}
    row = {**device(), "ward": {"id": 5}}
    assert installed_at_home(member, row)
    row["sn"] = "00102208"
    with pytest.raises(ValueError):
        installed_at_home(member, row)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("requested", "changes", "expected"),
    [
        ("00002208", {}, "confirmed"),
        ("2208", {"sn": "00002208"}, "confirmed"),
        ("00002208", {"sn": "00102208"}, "unverified"),
        ("00002208", {"sn": None}, "unverified"),
        ("00002208", {"imei": "different"}, "unverified"),
        ("00002208", {"fresh": False}, "unverified"),
        ("00002208", {"connected": False}, "disconnected"),
    ],
)
async def test_signal_normalizes_serial_but_keeps_other_checks(
    requested, changes, expected
):
    ping = {"sn": "2208", "imei": "123456789012345", "connected": True, "fresh": True}
    client = SimpleNamespace(ping=AsyncMock(return_value={**ping, **changes}))
    assert (
        await check_signal(
            client, ping["imei"], requested, asyncio.get_running_loop().time() + 5
        )
        == expected
    )
