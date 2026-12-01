"""Member-note writes replace the entire field and stop on identity/verification uncertainty."""

import importlib
import json

import httpx
import pytest
from ax_integrations.ansimk_members import AnsimkMembersClient, MembersError
from subscriber_identity_stub import install_identity_model

from workflows.ax768.member_note import parse_member_note, run_member_note

NOTE = "2026-10-28 [현지관리자 방문] 기기위치조정"
MESSAGE = f"이름: 이은경\n일반 사항: {NOTE}"


@pytest.mark.parametrize(
    "message",
    [
        "이은경",
        "이름: 이은경",
        MESSAGE + "\n이름: 다른사람",
        MESSAGE.replace("2026-10-28", "2026-02-30"),
        MESSAGE + "\n가입자 ID: -1",
        MESSAGE + "\n삭제: 모두",
        MESSAGE.replace(NOTE, "x" * 501),
    ],
)
def test_reject_invalid_input(message):
    with pytest.raises(ValueError):
        parse_member_note(message)


def test_keep_explicit_date_and_normalize_only_identity_spacing():
    result = parse_member_note(
        MESSAGE.replace("이은경", "넥스터_이 은경") + "\n가입자 ID: 12"
    )
    assert (
        result["name"] == "넥스터_이 은경"
        and result["note"] == NOTE
        and result["member_id"] == 12
    )


def service(
    monkeypatch,
    tmp_path,
    scenario,
    *,
    initial_notes=None,
    expected_notes=NOTE,
    initial_name=None,
    initial_address=None,
):
    credential = tmp_path / "credentials.json"
    credential.write_text(json.dumps({"username": "test", "password": "secret-test"}))
    credential.chmod(0o600)
    monkeypatch.setenv("AX768_MEMBERS_CREDENTIALS_FILE", str(credential))
    row = {
        "id": 12,
        "full_name": "넥스터_이은경"
        if scenario in {"partial", "multiple_partial"}
        else "이은경",
        "address": "테스트로 1",
        "general_notes": "기존 기록\n",
    }
    if scenario == "duplicate":
        row["general_notes"] = NOTE
    if scenario == "contains":
        row["general_notes"] += NOTE
    if scenario == "overflow":
        row["general_notes"] = "x" * 1999
    if initial_name is not None:
        row["full_name"] = initial_name
    if initial_address is not None:
        row["address"] = initial_address
    if initial_notes is not None:
        row["general_notes"] = initial_notes
    reads, writes = [], []

    def handle(request):
        assert request.url.host == "api.ansimk.com"
        if request.url.path == "/token/":
            assert request.method == "POST" and json.loads(request.content) == {
                "username": "test",
                "password": "secret-test",
            }
            return httpx.Response(200, json={"access": "fake-token"})
        assert request.headers["Authorization"] == "Bearer fake-token"
        if request.url.path == "/api/admin/wards/":
            assert request.method == "GET"
            items = [] if scenario == "missing" else [row.copy()]
            if scenario in {"multiple", "multiple_partial"}:
                items.append({**row, "id": 13, "address": "다른길 2"})
            if scenario == "exact_preferred":
                items.append({**row, "id": 13, "full_name": "넥스터_이은경"})
            return httpx.Response(
                200, json={"data": items, "totalItemCount": len(items), "totalPages": 1}
            )
        if request.method == "PUT":
            assert request.url.path == "/api/admin/wards/12/update/"
            body = json.loads(request.content)
            assert body == {"general_notes": expected_notes}
            writes.append(body)
            if scenario == "rejected":
                return httpx.Response(403, json={})
            row.update(body)
            if scenario == "timeout":
                raise httpx.ReadTimeout("sensitive internal detail")
            return httpx.Response(200, json={"data": row})
        assert request.method == "GET" and request.url.path == "/api/admin/wards/12/"
        reads.append(True)
        result = row.copy()
        if scenario == "changed" and len(reads) == 2:
            result["general_notes"] += "다른 편집"
        if scenario == "identity":
            result["full_name"] = "다른사람"
        if scenario == "mismatch" and writes:
            result["general_notes"] = "unexpected"
        if scenario == "readback_error" and writes:
            return httpx.Response(500, json={})
        return httpx.Response(200, json={"data": result})

    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(handle), **kwargs),
    )
    return reads, writes


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario,status,writes_expected",
    [
        ("saved", "saved", 1),
        ("duplicate", "already_present", 0),
        ("missing", "not_found", 0),
        ("partial", "saved", 1),
        ("multiple_partial", "needs_confirmation", 0),
        ("exact_preferred", "saved", 1),
        ("contains", "saved", 1),
        ("multiple", "needs_confirmation", 0),
        ("changed", "failed", 0),
        ("identity", "failed", 0),
        ("overflow", "saved", 1),
        ("rejected", "failed", 1),
        ("timeout", "unknown", 1),
        ("mismatch", "unknown", 1),
        ("readback_error", "unknown", 1),
    ],
)
async def test_replacement_boundaries(
    monkeypatch, tmp_path, scenario, status, writes_expected
):
    reads, writes = service(monkeypatch, tmp_path, scenario)
    result = await run_member_note(MESSAGE)
    receipt = result["observations"][0]["result"]
    assert receipt["status"] == status and len(writes) == writes_expected
    assert receipt["verified"] == (status in {"saved", "already_present"})
    assert (
        "secret-test" not in str(result)
        and "fake-token" not in str(result)
        and "기존 기록" not in str(result)
    )
    if status == "saved":
        assert len(reads) == 3
    if status == "unknown":
        assert "재실행 전에" in result["response"]


@pytest.mark.asyncio
async def test_repeat_is_idempotent_and_explicit_id_disambiguates(
    monkeypatch, tmp_path
):
    _, writes = service(monkeypatch, tmp_path, "multiple")
    for _ in range(2):
        result = await run_member_note(MESSAGE + "\n가입자 ID: 12")
        assert result["status"] == "completed"
    assert len(writes) == 1


@pytest.mark.asyncio
async def test_graph_routes_without_google_or_model_and_requires_capability(
    monkeypatch, tmp_path
):
    service(monkeypatch, tmp_path, "saved")
    graph = importlib.import_module("workflows.ax768.graph")

    def forbidden(*args, **kwargs):
        pytest.fail("Member case must not use Google or model")

    monkeypatch.setattr(graph, "auth_settings", forbidden)
    result = await graph.graph.ainvoke({"case_id": "member_note", "message": MESSAGE})
    assert result["status"] == "blocked"
    result = await graph.graph.ainvoke(
        {"case_id": "member_note", "member_note_case_version": "2", "message": MESSAGE}
    )
    assert result["status"] == "completed"


@pytest.mark.asyncio
async def test_private_credentials_required(tmp_path):
    p = tmp_path / "credentials.json"
    p.write_text('{"username":"test","password":"test"}')
    p.chmod(0o644)
    async with httpx.AsyncClient() as http:
        with pytest.raises(MembersError, match="600"):
            await AnsimkMembersClient(http, p).login()


@pytest.mark.asyncio
async def test_search_reads_all_pages_and_rejects_incomplete_results():
    calls = []

    def handle(request):
        page = int(request.url.params["page"])
        calls.append(page)
        rows = [{"id": i} for i in (range(1, 51) if page == 1 else [51])]
        return httpx.Response(200, json={"data": rows, "totalItemCount": 51})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        rows = await AnsimkMembersClient(http, "unused").search("이은경")
    assert len(rows) == 51 and calls == [1, 2]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "conditions,expected",
    [
        ("\n주소: 테스트로 1", "saved"),
        ("\n가입자 ID: 12", "saved"),
        ("\n주소: 다른길 2", "not_found"),
        ("\n가입자 ID: 13", "not_found"),
    ],
)
async def test_unique_partial_respects_explicit_conditions(
    monkeypatch, tmp_path, conditions, expected
):
    install_identity_model(monkeypatch)
    _, writes = service(monkeypatch, tmp_path, "partial")
    result = await run_member_note(MESSAGE + conditions)
    assert result["observations"][0]["result"]["status"] == expected
    assert len(writes) == (expected == "saved")


@pytest.mark.asyncio
async def test_old_append_capability_cannot_dispatch_replacement(monkeypatch, tmp_path):
    _, writes = service(monkeypatch, tmp_path, "saved")
    graph = importlib.import_module("workflows.ax768.graph")
    result = await graph.graph.ainvoke(
        {"case_id": "member_note", "member_note_case_version": "1", "message": MESSAGE}
    )
    assert result["status"] == "blocked"
    assert not writes


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "old",
    [
        "",
        "기존 기록",
        "기존 기록\n둘째 줄",
        "기존 기록\n",
        "기존 기록\r\n둘째 줄\r\n",
        "기존 기록  \n\n",
    ],
)
async def test_append_preserves_history_and_repeat_skips_write(
    monkeypatch, tmp_path, old
):
    expected = old + ("" if not old or old.endswith(("\n", "\r")) else "\n") + NOTE
    reads, writes = service(
        monkeypatch, tmp_path, "saved", initial_notes=old, expected_notes=expected
    )
    result = await run_member_note(MESSAGE + "\n주소: 테스트로 1", placement="append")
    assert result["observations"][0]["result"]["status"] == "saved"
    assert "마지막 줄에" in result["response"]
    assert writes == [{"general_notes": expected}] and len(reads) == 3
    again = await run_member_note(MESSAGE + "\n주소: 테스트로 1", placement="append")
    assert again["observations"][0]["result"]["status"] == "already_present"
    assert len(writes) == 1


@pytest.mark.asyncio
async def test_append_duplicate_in_middle_preserves_following_lines(
    monkeypatch, tmp_path
):
    _, writes = service(
        monkeypatch,
        tmp_path,
        "saved",
        initial_notes="기존 기록\n" + NOTE + "\n나중 기록",
    )
    result = await run_member_note(MESSAGE + "\n주소: 테스트로 1", placement="append")
    assert result["observations"][0]["result"]["status"] == "already_present"
    assert not writes


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario,status",
    [
        ("changed", "failed"),
        ("identity", "failed"),
        ("overflow", "failed"),
        ("timeout", "unknown"),
        ("mismatch", "unknown"),
        ("readback_error", "unknown"),
    ],
)
async def test_append_blocks_overflow_and_conflicts_and_verifies_full_history(
    monkeypatch, tmp_path, scenario, status
):
    _, writes = service(
        monkeypatch, tmp_path, scenario, expected_notes="기존 기록\n" + NOTE
    )
    result = await run_member_note(MESSAGE + "\n주소: 테스트로 1", placement="append")
    receipt = result["observations"][0]["result"]
    assert receipt["status"] == status and receipt["verified"] is False
    assert len(writes) == (status == "unknown")
    if scenario == "overflow":
        assert "2,000" in result["response"]


@pytest.mark.asyncio
async def test_append_requires_address_before_any_io():
    with pytest.raises(ValueError, match="이름과 주소"):
        await run_member_note(MESSAGE, placement="append")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,address,writes_expected",
    [
        ("이은경", "테스트로 1", 1),
        ("이은경", "다른 주소", 0),
        ("다른사람", "테스트로 1", 0),
    ],
)
async def test_append_matches_name_and_address_together(
    monkeypatch, tmp_path, name, address, writes_expected
):
    install_identity_model(monkeypatch).verdict = "different"

    async def different(reference, addresses, region):
        return ["different"] * len(addresses)

    monkeypatch.setattr("ax_integrations.address_review.classify_addresses", different)
    _, writes = service(
        monkeypatch, tmp_path, "multiple", expected_notes="기존 기록\n" + NOTE
    )
    result = await run_member_note(
        f"이름: {name}\n주소: {address}\n일반 사항: {NOTE}", placement="append"
    )
    assert len(writes) == writes_expected
    assert result["observations"][0]["result"]["status"] == (
        "saved" if writes_expected else "not_found"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "old",
    [
        "",
        "기존 첫 줄\n기존 마지막 줄",
        "기존 첫 줄\r\n기존 마지막 줄\r\n",
        "\n기존 기록  \n",
    ],
)
async def test_prepend_preserves_entire_old_text_and_deduplicates(
    monkeypatch, tmp_path, old
):
    expected = NOTE + (("\r\n" if "\r\n" in old else "\n") if old else "") + old
    _, writes = service(
        monkeypatch, tmp_path, "saved", initial_notes=old, expected_notes=expected
    )
    for _ in range(2):
        result = await run_member_note(
            MESSAGE + "\n주소: 테스트로 1", placement="prepend"
        )
        assert result["observations"][0]["result"]["verified"] is True
    assert writes == [{"general_notes": expected}]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "master_address,expected",
    [
        ("울진군 금강송면 왕피길 83-15", True),
        ("경상북도 울진군 금강송면 왕피길 83-15", True),
        ("영덕군 금강송면 왕피길 83-15", False),
        ("울진군 금강송면 왕피길 83-16", False),
        ("울진군 북면 왕피길 83-15", False),
    ],
)
async def test_reported_wangpi_address_prefix_matches_only_same_house(
    monkeypatch, tmp_path, master_address, expected
):
    _, writes = service(
        monkeypatch,
        tmp_path,
        "saved",
        initial_name="정영자",
        initial_address=master_address,
        expected_notes=NOTE + "\n기존 기록\n",
    )
    result = await run_member_note(
        f"이름: 정영자\n주소: 금강송면 왕피길 83-15\n일반 사항: {NOTE}",
        placement="prepend",
        region="울진",
    )
    assert len(writes) == int(expected)
    assert result["observations"][0]["result"]["status"] == (
        "saved" if expected else "not_found"
    )
