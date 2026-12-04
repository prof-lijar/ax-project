import pytest
from ax_integrations.google_sheets import SheetsError

from workflows.ax768.collection_sheets import REGIONS
from workflows.ax768.new_installation_sheets import roster_slot, template_rows


class LargeRoster:
    def __init__(self, *, oversized_single=False):
        self.start = REGIONS["광명"].start
        self.end = 45
        self.oversized_single = oversized_single
        self.ranges = []

    async def matching_rows(self, column, matches):
        if column == REGIONS["광명"].name:
            return [self.start]
        return []

    async def cells(self, addresses, render="FORMATTED_VALUE"):
        return {
            address: "김리자" if address == "D4" else "다른 주소"
            for address in addresses
        }

    async def read(self, ranges, render="FORMATTED_VALUE"):
        area = ranges[0]
        self.ranges.append(area)
        start, end = map(int, area.split(":"))
        if end - start >= 4 or self.oversized_single and start <= 5 <= end:
            raise SheetsError(
                "Google response exceeded the data limit; narrow the range"
            )
        return [[["" if row != 4 else "occupied"] for row in range(start, end + 1)]]


class Form:
    name = "김리자"
    road = ""
    serial = "00002208"
    verified_address = False

    async def matches_address(self, address):
        return False


@pytest.mark.asyncio
async def test_oversized_full_row_read_splits_and_preserves_slot_selection():
    table = LargeRoster()
    row, correction = await roster_slot(
        table, REGIONS["광명"], Form(), inventory_assigned=False
    )
    assert (row, correction) == (5, None)
    assert "5:44" in table.ranges
    assert any(
        end - start < 4 for start, end in (map(int, r.split(":")) for r in table.ranges)
    )


@pytest.mark.asyncio
async def test_individual_oversized_row_still_blocks():
    table = LargeRoster(oversized_single=True)
    with pytest.raises(SheetsError, match="data limit"):
        await template_rows(table, 5, 44)


@pytest.mark.asyncio
async def test_other_read_errors_are_not_retried():
    table = LargeRoster()

    async def fail(ranges, render):
        raise SheetsError("permission denied")

    table.read = fail
    with pytest.raises(SheetsError, match="permission denied"):
        await template_rows(table, 5, 44)
