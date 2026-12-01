"""Address-grounded master identity selection shared by AX768 workflows."""

from ax_integrations.subscriber_identity import matching_subscriber_names

from workflows.ax768.member_address import reviewed_address_matches


async def matching_members(rows, name, address, region=None):
    eligible = [
        row
        for row in rows
        if await reviewed_address_matches(address, row.get("address") or "", region)
    ]
    return await matching_subscriber_names(name, address, eligible)
