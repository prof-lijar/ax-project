"""Collection processes every guardian and preserves each unrelated ward link."""

from copy import deepcopy

import pytest
from test_ax768_device_collection import ADDRESS, INPUT, NAME, SERIAL, TODAY, setup

from workflows.ax768 import collection_member
from workflows.ax768 import device_collection as flow
from workflows.ax768.information_policy import phone


def multiple_guardians(monkeypatch, *, count=2, shared=(), same_phone=False):
    roster, inventory, cases, member, writes = setup(monkeypatch, "울진")
    guardians = {
        7 + i: {
            "id": 7 + i,
            "mobile": "010-0000-0001" if same_phone else f"010-0000-{i + 1:04d}",
            "wards": [{"id": 5}] + ([{"id": 99}] if 7 + i in shared else []),
        }
        for i in range(count)
    }
    member.member["guardians"] = [
        {key: g[key] for key in ("id", "mobile")} for g in guardians.values()
    ]

    async def search(mobile):
        return [
            deepcopy(g)
            for g in guardians.values()
            if phone(g["mobile"]) == phone(mobile)
        ]

    async def detail(gid):
        return deepcopy(guardians[gid])

    async def unlink(member_id, gid):
        assert member_id == 5
        member.ops.append(("unlink", gid))
        member.member["guardians"] = [
            g for g in member.member["guardians"] if g["id"] != gid
        ]
        guardians[gid]["wards"] = [
            w for w in guardians[gid]["wards"] if w["id"] != member_id
        ]

    async def delete(gid):
        assert guardians[gid]["wards"] == []
        member.ops.append(("delete", gid))
        del guardians[gid]

    async def deleted(gid):
        return gid not in guardians

    for method, replacement in (
        ("search_guardians", search),
        ("guardian", detail),
        ("unlink_guardian", unlink),
        ("delete_guardian", delete),
        ("guardian_deleted", deleted),
    ):
        monkeypatch.setattr(member, method, replacement)
    return roster, inventory, cases, member, writes, guardians


@pytest.mark.asyncio
@pytest.mark.parametrize("shared", [(), (7,), (8,), (7, 8)])
@pytest.mark.parametrize("same_phone", [False, True])
async def test_all_guardians_processed_and_shared_accounts_preserved(
    monkeypatch, shared, same_phone
):
    _, _, _, member, writes, guardians = multiple_guardians(
        monkeypatch, shared=shared, same_phone=same_phone
    )
    result = await flow.run(INPUT)
    assert result["status"] == "completed", result
    assert all(r["verified"] for r in result["receipts"].values())
    assert writes and member.ops[0] == "uninstall" and member.ops[-1] == "close"
    assert member.member["guardians"] == member.member["devices"] == []
    assert member.member["full_name"] == NAME + "_회수완료"
    assert set(guardians) == set(shared)
    assert all(g["wards"] == [{"id": 99}] for g in guardians.values())
    for gid in (7, 8):
        assert member.ops.count(("unlink", gid)) == 1
        assert member.ops.count(("delete", gid)) == (0 if gid in shared else 1)
    assert (
        "가입자에서 보호자 연결 해제 확인 (2명, 마지막 보호자 ID 8)"
        in result["receipts"]["member"]["changes"]
    )


@pytest.mark.asyncio
async def test_reported_nam_geumja_collection_with_two_guardians(monkeypatch):
    roster, inventory, _, member, _, _ = multiple_guardians(monkeypatch)
    name, address = "남금자", "울진군 북면 고목1길 163-33"
    roster.update(C6=name, H6=address, Z6="2180", AA6="123456789012345")
    inventory.update(H2=name, C2="00002180", D2=roster["AA6"])
    member.member.update(full_name=name + "_기기회수예정", address=address)
    member.member["devices"][0]["sn"] = "2180"
    result = await flow.run(
        {
            "collection_version": "1",
            "source": "kakao",
            "kakao_version": "1",
            "message": f"기기회수/철회요청/{name}/{address}",
        }
    )
    assert result["status"] == "completed", result
    assert member.member["full_name"] == name + "_회수완료"
    assert "기기회수/철회 요청/2180" in member.member["general_notes"]
    assert member.member["guardians"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [3, 12])
async def test_many_guardians_keep_receipts_within_api_limits(monkeypatch, count):
    _, _, _, member, _, guardians = multiple_guardians(monkeypatch, count=count)
    result = await flow.run(INPUT)
    assert result["status"] == "completed"
    assert guardians == {} and member.member["guardians"] == []
    changes = result["receipts"]["member"]["changes"]
    assert len(changes) <= 20 and all(len(line) <= 600 for line in changes)
    assert f"보호자 삭제 확인 ({count}명, 마지막 보호자 ID {count + 6})" in changes


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "problem", ["duplicate_id", "missing_phone", "missing_target", "wrong_detail_id"]
)
async def test_invalid_second_guardian_stops_all_writes(monkeypatch, problem):
    _, _, _, member, writes, guardians = multiple_guardians(monkeypatch)
    if problem == "duplicate_id":
        member.member["guardians"][1] = deepcopy(member.member["guardians"][0])
    elif problem == "missing_phone":
        member.member["guardians"][1].pop("mobile")
    elif problem == "missing_target":
        guardians[8]["wards"] = [{"id": 99}]
    else:
        original = member.guardian

        async def wrong_id(gid):
            result = await original(gid)
            if gid == 8:
                result["id"] = 99
            return result

        monkeypatch.setattr(member, "guardian", wrong_id)
    assert (await flow.run(INPUT))["status"] == "blocked"
    assert member.ops == writes == []


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["added", "removed", "phone"])
async def test_changed_guardians_stop_before_master_writes(monkeypatch, change):
    _, _, _, member, _, _ = multiple_guardians(monkeypatch)
    plan = await collection_member.prepare_member(
        member, "울진", {"name": NAME, "address": ADDRESS}, SERIAL, TODAY, SERIAL
    )
    if change == "added":
        member.member["guardians"].append({"id": 9, "mobile": "010-0000-0003"})
    elif change == "removed":
        member.member["guardians"].pop()
    else:
        member.member["guardians"][1]["mobile"] = "010-0000-9999"
    with pytest.raises(ValueError):
        await collection_member.apply_member(member, plan, [], lambda: None)
    assert member.ops == []


@pytest.mark.asyncio
async def test_guardian_order_does_not_change_identity(monkeypatch):
    _, _, _, member, _, _ = multiple_guardians(monkeypatch)
    plan = await collection_member.prepare_member(
        member, "울진", {"name": NAME, "address": ADDRESS}, SERIAL, TODAY, SERIAL
    )
    member.member["guardians"].reverse()
    await collection_member.apply_member(member, plan, [], lambda: None)
    assert member.ops[-1] == "close"


@pytest.mark.asyncio
@pytest.mark.parametrize("problem", ["timeout", "unlinks_everyone", "other_ward_lost"])
async def test_partial_unlink_stops_remaining_operations(monkeypatch, problem):
    _, _, _, member, _, guardians = multiple_guardians(monkeypatch, shared=(7,))
    original = member.unlink_guardian

    async def fail(member_id, gid):
        if problem == "timeout" and gid == 8:
            member.ops.append(("unlink_timeout", gid))
            raise TimeoutError()
        await original(member_id, gid)
        if problem == "unlinks_everyone":
            member.member["guardians"] = []
        elif problem == "other_ward_lost":
            guardians[gid]["wards"] = []

    monkeypatch.setattr(member, "unlink_guardian", fail)
    result = await flow.run(INPUT)
    assert result["status"] == "failed"
    assert not result["receipts"]["member"]["verified"]
    assert "close" not in member.ops
    assert not any(isinstance(op, tuple) and op[0] == "delete" for op in member.ops)
    if problem == "timeout":
        assert any(
            "보호자 ID 7" in line for line in result["receipts"]["member"]["changes"]
        )
