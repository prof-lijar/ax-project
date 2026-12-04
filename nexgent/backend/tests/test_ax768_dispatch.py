import json
from itertools import permutations

import pytest

from app.ax768_dispatch import route_message
from conftest import authenticated_headers
from test_ax768_workflow import payload, setup

PATH = '/api/ax768/runs'


@pytest.mark.parametrize('fields', list(permutations(['위치조정', '김순옥', '울진북로 164'])))
def test_auto_dispatch_any_order_and_server_template(monkeypatch, fields):
    client, requests = setup(monkeypatch)
    response = client.post(PATH, json={'message': '/'.join(fields)}, headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['api_version'] == '1'
    assert response.json()['verified'] is True
    assert response.json()['workflow_id'] == 'device_adjustment_power'
    assert response.json()["kakao-reply"] == response.json()["response"]
    assert response.json()['response'] == '[자동 확인]\n김순옥님 기기신호 확인 완료입니다.\n\n■ 반영 영역\nAS 시트 기재 : 완료\n마스터페이지 일반사항 기재 : 완료\n\n감사합니다.'
    assert json.loads(requests[0].content)['input']['message'] == '울진북로 164 김순옥님 기기위치조정 신호확인요.'
    assert len(requests) == 1


def test_device_route_preserves_expanded_road_address():
    address = '서울 서초구 헌릉로 8길 58 (서초더샵포레)'
    assert route_message(f'위치조정/김가상/{address}') == (
        'device_adjustment_power', f'{address} 김가상님 기기위치조정 신호확인요.')


def test_disconnected_template(monkeypatch):
    result = payload()
    result.update(member_note=None, status='disconnected', as_lookup={'status':'skipped'}, as_update={'status':'skipped','verified':False})
    result['signal'].update(status='disconnected',connected=False,fresh=False)
    client, requests = setup(monkeypatch, result=result)
    response = client.post(PATH, json={'message':'위치조정/김순옥/울진북로 164'}, headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['response'] == '[자동 확인]\n김순옥님 기기신호 확인되지 않습니다. 전원 어댑터 연결을 재확인해주세요.\n\n■ 반영 영역\nAS 시트 기재 : 홀딩\n마스터페이지 일반사항 기재 : 홀딩'
    assert len(requests) == 1


@pytest.mark.parametrize('message', [
    '안녕하세요', '위치조정/김순옥', '김순옥/울진북로 164',
    '신규설치/김순옥/울진북로 164', '위치조정/전원연결/김순옥/울진북로 164',
    '위치조정 취소/김순옥/울진북로 164', '위치조정/김순옥/울진북로 164 취소',
    '예시: 위치조정/김순옥/울진북로 164',
    '기기분실/정보수정/가상로 58', '정보수정/기기분실/가상로 58',
])
def test_ambiguous_unsupported_or_nonrequest_does_not_execute(monkeypatch, message):
    client, requests = setup(monkeypatch)
    response = client.post(PATH, json={'message':message}, headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['sms'] == {'should_send': False, 'recipients': [], 'title': '', 'text': ''}
    assert response.json()['status'] == 'needs_confirmation'
    assert not requests


def test_user_example_and_aliases():
    assert route_message('이영희/광명시 OO동 OO로 56/위치 조정') == (
        'device_adjustment_power', '광명시 OO동 OO로 56 이영희님 기기위치조정 신호확인요.')
    assert route_message('전원연결/이영희/광명시 OO로56')[0] == 'device_adjustment_power'
    assert route_message('정보수정/이영희/전화번호 010-1234-5678로 변경')[0] == 'information_update'


def test_authorization_and_validation(monkeypatch):
    client, requests = setup(monkeypatch)
    body = {'message':'위치조정/김순옥/울진북로 164'}
    assert client.post(PATH,json=body).status_code == 401
    assert client.post(PATH,json=body,headers={'Cookie': authenticated_headers()['Cookie']}).status_code == 403
    for bad in [{**body,'workflow_id':'other'}, {**body,'confirmed_name':'김영호'}, {**body,'url':'https://other'}, {'message':' '}]:
        assert client.post(PATH,json=bad,headers=authenticated_headers()).status_code == 422
    assert not requests


def test_selected_web_workflow_keeps_receipts(monkeypatch):
    client, requests = setup(monkeypatch)
    response = client.post(PATH,json={'workflow_id':'device_adjustment_power','message':'울진북로 164 김순옥님 신호확인요.'},headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['member_note']['verified'] is True
    assert len(requests) == 1


def test_invalid_receipts_never_emit_success(monkeypatch):
    result=payload(); result['member_note']['verified']=False
    client, requests=setup(monkeypatch,result=result)
    assert client.post(PATH,json={'message':'위치조정/김순옥/울진북로 164'},headers=authenticated_headers()).json()["status"] == "failed"
    assert len(requests) == 1


@pytest.mark.parametrize("selection", ["auto", "information_update"])
def test_information_dispatch(monkeypatch, selection):
    from test_ax768_information import setup as information_setup
    client, requests = information_setup(monkeypatch)
    response = client.post(PATH, json={'workflow_id':selection,'message':'정보수정/김순옥/생년월일 380215로 수정'},headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['workflow_id'] == 'information_update'
    assert response.json()['response'].startswith('[자동 확인]\n')
    assert len(requests) == 2


@pytest.mark.parametrize('fields', list(permutations(['위치조정', '김순옥', '울진북로 164'])))
def test_selected_device_workflow_accepts_capture_field_order(monkeypatch, fields):
    client, requests = setup(monkeypatch)
    response = client.post(PATH, json={
        'workflow_id': 'device_adjustment_power', 'message': '/'.join(fields),
    }, headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['workflow_id'] == 'device_adjustment_power'
    assert response.json()['verified'] is True
    assert len(requests) == 1
    assert json.loads(requests[0].content)['input']['message'] == '울진북로 164 김순옥님 기기위치조정 신호확인요.'


@pytest.mark.parametrize('message', [
    '정보수정/김순옥/위치조정 관련 전화번호 변경',
    '위치조정/김순옥',
    '위치조정 취소/김순옥/울진북로 164',
    '위치조정/김순옥/울진북로 164 취소',
    '위치조정/정보수정/김순옥/울진북로 164',
])
def test_selected_device_never_dispatches_other_or_ambiguous_slash_workflow(monkeypatch, message):
    client, requests = setup(monkeypatch)
    response = client.post(PATH, json={
        'workflow_id': 'device_adjustment_power', 'message': message,
    }, headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['status'] == 'needs_confirmation'
    assert not requests


@pytest.mark.parametrize('fields', list(permutations(['전원연결', '박철수', '울진군 OO면 OO길 78'])))
@pytest.mark.parametrize('connected', [True, False])
def test_explicit_power_action_routes_and_returns_exact_template(monkeypatch, fields, connected):
    result = payload()
    for key in ('roster', 'parsed', 'member_note', 'as_lookup'):
        result[key].update(name='박철수', address='OO길 78')
    result['parsed']['lookup_name'] = '박철수'
    result['member_note']['note'] = '2026-11-04 [현지관리자 방문] 전원연결'
    if not connected:
        result.update(member_note=None, status='disconnected', as_lookup={'status':'skipped'}, as_update={'status':'skipped','verified':False})
        result['signal'].update(status='disconnected', connected=False, fresh=False)
    client, requests = setup(monkeypatch, result=result)
    response = client.post(PATH, json={
        'workflow_id': 'device_adjustment_power', 'action': '전원연결',
        'message': '/'.join(fields) + ' ', 'confirmed_name': None,
    }, headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['verified'] is connected
    assert response.json()['workflow_id'] == 'device_adjustment_power'
    expected = ('[자동 확인]\n박철수님 기기신호 확인 완료입니다.\n\n■ 반영 영역\nAS 시트 기재 : 완료\n마스터페이지 일반사항 기재 : 완료\n\n감사합니다.'
                if connected else '[자동 확인]\n박철수님 기기신호 확인되지 않습니다. 전원 어댑터 연결을 재확인해주세요.\n\n■ 반영 영역\nAS 시트 기재 : 홀딩\n마스터페이지 일반사항 기재 : 홀딩')
    assert response.json()['response'] == expected
    assert len(requests) == 1
    assert json.loads(requests[0].content)['input']['message'] == '울진군 OO면 OO길 78 박철수님 전원연결 신호확인요.'


@pytest.mark.parametrize('action,message', [
    ('기기위치조정', '위치조정/김순옥/울진북로 164'),
    ('전원연결', '울진북로 164 김순옥님 전원연결 신호확인요.'),
])
def test_specific_action_matches_source(monkeypatch, action, message):
    result = payload()
    result['member_note']['note'] = '2026-11-04 [현지관리자 방문] ' + action
    client, requests = setup(monkeypatch, result=result)
    response = client.post(PATH, json={
        'workflow_id': 'device_adjustment_power', 'action': action, 'message': message,
    }, headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['status'] == 'completed'
    assert len(requests) == 1


@pytest.mark.parametrize('action,message', [
    ('전원연결', '위치조정/김순옥/울진북로 164'),
    ('기기위치조정', '전원연결/김순옥/울진북로 164'),
    ('전원연결', '울진북로 164 김순옥님 신호확인요.'),
    ('전원연결', '울진북로 164 김순옥님 기기위치조정 및 전원연결 신호확인요.'),
    ('전원연결', '전원연결 취소/김순옥/울진북로 164'),
])
def test_specific_action_never_overrides_source(monkeypatch, action, message):
    client, requests = setup(monkeypatch)
    response = client.post(PATH, json={
        'workflow_id': 'device_adjustment_power', 'action': action, 'message': message,
    }, headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['status'] == 'needs_confirmation'
    assert not requests


def test_invalid_action_or_wrong_workflow_rejected(monkeypatch):
    client, requests = setup(monkeypatch)
    for body in [
        {'workflow_id':'device_adjustment_power', 'action':'신규설치', 'message':'전원연결/김순옥/울진북로 164'},
        {'workflow_id':'information_update', 'action':'전원연결', 'message':'정보수정/김순옥/전화번호 변경'},
    ]:
        assert client.post(PATH, json=body, headers=authenticated_headers()).status_code == 422
    assert not requests



def test_completed_receipt_must_match_explicit_action(monkeypatch):
    # The default fixture proves location adjustment, not power connection.
    client, requests = setup(monkeypatch)
    response = client.post(PATH, json={
        'workflow_id':'device_adjustment_power', 'action':'전원연결',
        'message':'전원연결/김순옥/울진북로 164',
    }, headers=authenticated_headers())
    assert response.json()["status"] == "failed"
    assert len(requests) == 1


@pytest.mark.parametrize('keyword,action', [('위치조정', '기기위치조정'), ('전원연결', '전원연결')])
@pytest.mark.parametrize('order', list(permutations(range(3))))
@pytest.mark.parametrize('selection', ['auto', 'device_adjustment_power'])
@pytest.mark.parametrize('structured', [False, True])
def test_registered_underscore_name_reaches_device_workflow(monkeypatch, keyword, action, order, selection, structured):
    fields = [keyword, '넥스터_이은경', '헌릉로8길58']
    message = '/'.join(fields[index] for index in order)
    result = payload()
    for key in ('roster', 'parsed', 'member_note', 'as_lookup'):
        result[key].update(name='넥스터_이은경', address='헌릉로8길58')
    result['parsed']['lookup_name'] = '넥스터_이은경'
    result['member_note']['note'] = '2026-11-04 [현지관리자 방문] ' + action
    client, requests = setup(monkeypatch, result=result)
    response = client.post(PATH, json={
        'workflow_id': selection, 'action': action, 'message': message,
        **({'name': '넥스터_이은경', 'address': '헌릉로8길58', 'action_text': keyword} if structured else {}),
    }, headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['status'] == 'completed'
    assert response.json()['verified'] is True
    assert response.json()['response'].startswith('[자동 확인]\n넥스터_이은경님 ')
    assert len(requests) == 1
    assert json.loads(requests[0].content)['input']['message'] == f'헌릉로8길58 넥스터_이은경님 {action} 신호확인요.'


@pytest.mark.parametrize('name', ['_이은경', '넥스터_', '넥스터__이은경', '넥스터_이은경;취소', '넥스터_이은경/김영희'])
def test_malformed_underscore_name_still_does_not_dispatch(name):
    assert route_message(f'위치조정/{name}/헌릉로8길58') is None


@pytest.mark.parametrize('change', [
    {'name': '이은경'},
    {'name': '김영희'},
    {'address': '헌릉로8길59'},
    {'action': '전원연결'},
    {'message': '위치조정/넥스터_이은경/헌릉로8길58 취소'},
    {'message': '위치조정 취소/넥스터_이은경/헌릉로8길58'},
])
def test_structured_fields_cannot_change_source_identity_or_omit_cancellation(monkeypatch, change):
    client, requests = setup(monkeypatch)
    body = {
        'workflow_id': 'device_adjustment_power', 'action': '기기위치조정',
        'name': '넥스터_이은경', 'address': '헌릉로8길58', 'action_text': '위치조정',
        'message': '위치조정/넥스터_이은경/헌릉로8길58',
    }
    response = client.post(PATH, json={**body, **change}, headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['status'] == 'needs_confirmation'
    assert not requests


@pytest.mark.parametrize('change', [
    {'name': None}, {'address': None}, {'action': None}, {'workflow_id': 'information_update'},
])
def test_partial_or_wrong_structured_contract_is_rejected(monkeypatch, change):
    client, requests = setup(monkeypatch)
    body = {
        'workflow_id': 'device_adjustment_power', 'action': '기기위치조정',
        'name': '넥스터_이은경', 'address': '헌릉로8길58', 'action_text': '위치조정',
        'message': '위치조정/넥스터_이은경/헌릉로8길58',
    }
    assert client.post(PATH, json={**body, **change}, headers=authenticated_headers()).status_code == 422
    assert not requests


@pytest.mark.parametrize('message,evidence,action', [
    ('헌릉로8길58 넥스터_이은경님 기기를 다른 곳으로 옮겼습니다', '기기를 다른 곳으로 옮겼습니다', '기기위치조정'),
    ('넥스터_이은경님 / 헌릉로8길58 / 전기를 다시 꽂았습니다', '전기를 다시 꽂았습니다', '전원연결'),
])
def test_semantic_structured_request_needs_no_exact_keyword_or_field_order(monkeypatch, message, evidence, action):
    result = payload()
    for key in ('roster', 'parsed', 'member_note', 'as_lookup'):
        result[key].update(name='넥스터_이은경', address='헌릉로8길58')
    result['parsed']['lookup_name'] = '넥스터_이은경'
    result['member_note']['note'] = '2026-11-04 [현지관리자 방문] ' + action
    client, requests = setup(monkeypatch, result=result)
    response = client.post(PATH, json={
        'workflow_id': 'device_adjustment_power', 'action': action, 'action_text': evidence,
        'name': '넥스터_이은경', 'address': '헌릉로8길58', 'message': message,
    }, headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['status'] == 'completed'
    assert len(requests) == 1
    assert json.loads(requests[0].content)['input']['message'] == f'헌릉로8길58 넥스터_이은경님 {action} 신호확인요.'


@pytest.mark.parametrize('action', ['기기위치조정', '전원연결'])
@pytest.mark.parametrize('name', ['김순옥', '넥스터_이은경'])
@pytest.mark.parametrize('structured', [False, True])
def test_missing_roster_returns_lookup_failure(monkeypatch, action, name, structured):
    result = payload()
    result.update(status='not_found', member_note=None,
                  response='울진 → 광명 → 영덕 명부에서 요청과 일치하는 행을 찾지 못했습니다.',
                  roster={'status':'not_found'}, signal={'status':'skipped'},
                  as_lookup={'status':'skipped'}, as_update={'status':'skipped','verified':False})
    result['parsed'].update(name=name, lookup_name=name)
    client, requests = setup(monkeypatch, result=result)
    body = {'message':f'{action}/{name}/울진북로 164'}
    if structured:
        body.update(workflow_id='device_adjustment_power', action=action,
                    action_text=action, name=name, address='울진북로 164')
    response = client.post(PATH, json=body, headers=authenticated_headers())
    assert response.status_code == 200
    data = response.json()
    assert data['response'] == '[자동 확인]\n' + result['response']
    assert data['status'] == 'not_found' and data['verified'] is False
    assert data['roster']['status'] == 'not_found'
    assert data['signal']['status'] == data['as_update']['status'] == 'skipped'
    assert data['member_note'] is None and len(requests) == 1


def test_missing_as_row_does_not_claim_signal_unconfirmed(monkeypatch):
    result = payload()
    result.update(status='not_found', member_note=None,
                  response='기기신호 확인 완료. AS 명부에서 일치하는 행을 찾지 못했습니다.',
                  as_lookup={'status':'not_found'}, as_update={'status':'skipped','verified':False})
    client, _ = setup(monkeypatch, result=result)
    response = client.post(PATH, json={'message':'위치조정/김순옥/울진북로 164'}, headers=authenticated_headers())
    assert response.status_code == 200
    assert response.json()['response'] == '[자동 확인]\n' + result['response']
    assert response.json()['signal']['connected'] is True


@pytest.mark.parametrize("workflow", ["device_collection","device_replacement"])
def test_device_service_workflows_require_explicit_versioned_requests(monkeypatch, workflow):
    from copy import deepcopy
    from uuid import UUID, uuid5

    import httpx

    from test_ax768_information import RECEIPT, setup as information_setup

    original_client = httpx.AsyncClient
    client, _ = information_setup(monkeypatch)
    requests = []
    graph = "ax768_" + workflow
    replacement = workflow == "device_replacement"
    version = "replacement_version" if replacement else "collection_version"
    receipts = {k: deepcopy(RECEIPT) for k in ("roster", "inventory", "as_update", "member")}
    if replacement:
        receipts["roster"] = {"status":"skipped","rows":[],"changes":[],"reason":"광명","verified":True}
        receipts["inventory"]["rows"] = [6, 8]
    async def upstream(request):
        requests.append(request)
        if request.method == "GET":
            assistant = uuid5(UUID("6ba7b821-9dad-11d1-80b4-00c04fd430c8"), graph)
            assert request.url.path == f"/assistants/{assistant}/schemas"
            return httpx.Response(200, json={"input_schema": {"properties": {version: {"const":"1"}}}})
        assert json.loads(request.content)["assistant_id"] == graph
        return httpx.Response(200, json={"status":"completed", "response":"완료", "region":"광명", "receipts":receipts})
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original_client(transport=httpx.MockTransport(upstream), **kw))
    body = {"workflow_id":workflow, "message":"기기교체/테스트로 10/김하늘/2197" if replacement else "기기회수/김하늘/테스트로 10", "manager":"삼"}
    if not replacement:
        body.pop("manager")
        body["message"] = "기기회수/사망/김천희/경기 광명시 광명로927번길"
    assert client.post(PATH, json=body).status_code == 401
    invalid = {**body, "message":""} if replacement else {**body, "faulty":"true"}
    assert client.post(PATH, json=invalid, headers=authenticated_headers()).status_code == 422
    assert not requests
    response = client.post(PATH, json=body, headers=authenticated_headers())
    assert response.status_code == 200 and response.json()["verified"]
    assert json.loads(requests[-1].content)["input"] == {
        version:"1", "message": body["message"]}
    if replacement:
        for metadata in ({}, {"manager": None}, {"manager": ""}):
            without_sender = {"workflow_id": workflow, "message": body["message"], **metadata}
            assert client.post(PATH, json=without_sender, headers=authenticated_headers()).json()["verified"]
            assert "manager" not in json.loads(requests[-1].content)["input"]
    if not replacement:
        legacy = {**body, "manager": "이은경", "faulty": True}
        assert client.post(PATH, json=legacy, headers=authenticated_headers()).json()["verified"]
        assert json.loads(requests[-1].content)["input"] == {
            version: "1", "message": body["message"]}
    if not replacement:
        dated = {**body, "received_date": "2026-11-20"}
        assert client.post(PATH, json=dated, headers=authenticated_headers()).json()["verified"]
        assert json.loads(requests[-1].content)["input"]["received_date"] == "2026-11-20"
    receipts["inventory"]["verified"] = False
    assert client.post(PATH, json=body, headers=authenticated_headers()).json()["status"] == "failed"


def test_installation_confirmation_dispatch(monkeypatch):
    import httpx
    from app.ax768_information import assistant_id_for
    from test_ax768_information import setup as information_setup

    graph = "ax768_installation_confirmation"
    version = "1"
    row = {"status": "found", "name": "김하늘", "address": "가상로 58", "city": "영덕",
           "spreadsheet_id": "fixture", "sheet_id": 12, "row": 8, "sheet_url": "untrusted"}
    result = {"status": "completed", "response": "일치", "roster": row}
    requests = []
    original = httpx.AsyncClient
    client, _ = information_setup(monkeypatch)

    async def upstream(request):
        requests.append(request)
        if request.method == "GET":
            assert request.url.path == f"/assistants/{assistant_id_for(graph)}/schemas"
            return httpx.Response(200, json={"input_schema": {"properties": {"confirmation_version": {"const": version}}}})
        assert request.url.path == "/runs/wait"
        payload = json.loads(request.content)
        assert payload["assistant_id"] == graph
        assert payload["input"] == {"message": body["message"], "confirmation_version": "1"}
        return httpx.Response(200, json=result)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(upstream), **kw))
    body = {"workflow_id": "installation_confirmation", "message": "설치확인/김하늘/가상로58"}

    def post():
        return client.post(PATH, json=body, headers=authenticated_headers())

    assert client.post(PATH, json=body).status_code == 401
    assert client.post(PATH, json=body, headers={"Cookie": authenticated_headers()["Cookie"]}).status_code == 403
    assert client.post(PATH, json={**body, "manager": "삼"}, headers=authenticated_headers()).status_code == 422
    assert not requests
    response = post()
    assert response.status_code == 200
    assert response.json()["verified"] is True
    assert response.json()["roster"]["sheet_url"] == "https://docs.google.com/spreadsheets/d/fixture/edit#gid=12&range=A8"
    for status in ("needs_confirmation", "not_found", "failed", "blocked"):
        result.update(status=status, roster=None)
        data = post().json()
        assert (data["status"], data["verified"], data["roster"]) == (status, False, None)
    result.update(status="completed")
    assert post().json()["status"] == "failed"
    result.update(status="not_found", roster=row)
    assert post().json()["status"] == "failed"
    version = "0"
    assert post().json()["status"] == "blocked"
    assert requests[-1].method == "GET"


def test_fault_confirmation_dispatch_and_verified_receipt(monkeypatch):
    import httpx
    from app.ax768_information import assistant_id_for
    from test_ax768_information import setup as information_setup

    graph = "ax768_fault_confirmation"
    body = {"workflow_id":"fault_confirmation", "manager":"삼", "received_date":"2026-11-01", "message":"고장확인/00002208/통신"}
    record = {"status":"updated", "rows":[14], "verified":True, "reason":"저장 확인", "changes":["통신불량"]}
    result = {"status":"completed", "region":"울진", "response":"고장 기기 14행", "receipts":{"fault":record}}
    requests = []
    original_client = httpx.AsyncClient
    client, _ = information_setup(monkeypatch)
    async def upstream(request):
        requests.append(request)
        if request.method == "GET":
            assert request.url.path == f"/assistants/{assistant_id_for(graph)}/schemas"
            return httpx.Response(200, json={"input_schema":{"properties":{"fault_version":{"const":"1"}}}})
        sent = json.loads(request.content)
        assert sent["assistant_id"] == graph
        assert sent["input"] == {"fault_version":"1", **{k:v for k,v in body.items() if k != "workflow_id"}}
        return httpx.Response(200,json=result)
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw:original_client(transport=httpx.MockTransport(upstream),**kw))
    assert client.post(PATH,json=body).status_code == 401
    assert client.post(PATH,json=body,headers={"Cookie":authenticated_headers()["Cookie"]}).status_code == 403
    for invalid in ({**body,"manager":""},{**body,"received_date":""},{**body,"faulty":True}):
        assert client.post(PATH,json=invalid,headers=authenticated_headers()).status_code == 422
    assert not requests
    def post():
        return client.post(PATH,json=body,headers=authenticated_headers())
    assert post().json()["verified"] is True
    record.update(rows=[14,15])
    assert post().json()["status"] == "failed"
    record.update(rows=[], status="blocked", verified=False)
    result.update(region=None, status="blocked")
    assert post().json()["verified"] is False
    result.update(status="completed")
    assert post().json()["status"] == "failed"

@pytest.mark.parametrize("selection", [{}, {"workflow_id":"auto"}, {"workflow_id":"new_installation"}, {"source":"kakao", "workflow_id":"new_installation"}])
def test_new_installation_returns_frontend_sms_after_verified_registration(monkeypatch, selection):
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            assert tz == ZoneInfo("Asia/Seoul")
            return datetime(2026, 11, 23, 16, 30, tzinfo=timezone.utc).astimezone(tz)
    monkeypatch.setattr("app.ax768_dispatch.datetime", Clock)
    import httpx
    from app.ax768_information import assistant_id_for
    from test_ax768_information import setup as information_setup

    graph = "ax768_new_installation"
    consent = ("신규설치\nSN : 00102746\n가입자: 김하늘\n성별: 여성\n생년월일:430303\n"
               "가입자 번호: 010-0000-1000\n주소: 영덕군 강구면 가상길 48-11\n"
               "보호자 성명: 김바다\n보호자 번호: 010-0000-2000\n대상자와의 관계: 사위")
    body = {**selection, "message":consent.replace("신규설치\n","신규설치\n관리자: 박오수\n")}
    stage = {"status":"updated","reason":"확인","rows":[6],"changes":["확인"],"verified":True}
    sms = {"should_send":True, "recipients":["01000002000"], "title":"설치 안내", "text":"보호자 앱 설치 안내"}
    result = {"signal_status":"confirmed","region":"광명","response":"완료","status":"completed","guardian_count":1,"sms":sms,"receipts":{"roster":stage,"inventory":stage,"member":stage}}
    version = "4"
    original = httpx.AsyncClient
    client, _ = information_setup(monkeypatch)
    async def upstream(request):
        if request.method == "GET":
            assert request.url.path == f"/assistants/{assistant_id_for(graph)}/schemas"
            return httpx.Response(200,json={"input_schema":{"properties":{"installation_version":{"const":version}}}})
        payload = json.loads(request.content)
        assert payload["assistant_id"] == graph
        assert payload["input"] == {"installation_version":"4","message":consent,"manager":"박오수","received_date":"2026-11-24"}
        return httpx.Response(200,json=result)
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw: original(transport=httpx.MockTransport(upstream),**kw))
    assert client.post(PATH,json=body).status_code == 401
    assert client.post(PATH,json=body,headers={"Cookie":authenticated_headers()["Cookie"]}).status_code == 403
    assert client.post(PATH,json={**body,"received_date":""},headers=authenticated_headers()).status_code == 422
    def post():
        return client.post(PATH,json=body,headers=authenticated_headers())
    completed_result = post().json()
    assert completed_result["sms"] == sms
    assert completed_result["response"] == completed_result["kakao-reply"]
    assert "김하늘님 신규설치 반영 완료" in completed_result["response"]
    expected = [
        {"stage":"roster", "label":"가입자 명부 시트 기재", "status":"완료"},
        {"stage":"inventory", "label":"디바이스 설치 시트 기재", "status":"완료"},
        {"stage":"member", "label":"마스터페이지 가입자 및 보호자 추가", "status":"완료"},
    ]
    assert completed_result["reply_items"] == expected
    assert completed_result["subscriber_name"] == "김하늘"
    assert completed_result["signal_status"] == "confirmed"
    for signal in ("disconnected", "unverified"):
        result["signal_status"] = signal
        assert post().json()["status"] == "failed"
    result["signal_status"] = "not_checked"
    assert post().json()["status"] == "failed"
    result["signal_status"] = "confirmed"
    assert post().json()["verified"] is True
    for invalid in (consent, body["message"]+"\n관리자: 다른이"):
        assert client.post(PATH,json={**selection,"message":invalid},headers=authenticated_headers()).status_code == 422
    if selection == {"workflow_id":"new_installation"}:
        legacy = {**selection, "message":consent, "manager":"박오수","received_date":"2020-01-01"}
        assert client.post(PATH,json=legacy,headers=authenticated_headers()).json()["verified"] is True
    version = "1"
    assert post().json()["status"] == "blocked"
    version = "4"
    result["guardian_count"] = 2
    assert post().json()["status"] == "failed"
    sms["recipients"].append("01000003000")
    assert post().json()["sms"]["recipients"] == ["01000002000", "01000003000"]
    sms["recipients"][1] = sms["recipients"][0]
    assert post().json()["status"] == "failed"
    result.update(status="failed", signal_status="confirmed", receipts={**result["receipts"], "member":{**stage, "status":"unknown", "verified":False}})
    result["sms"] = {"should_send":False, "recipients":[], "title":"", "text":""}
    for status, stage_status in (("failed", "unknown"), ("blocked", "blocked")):
        result["status"] = status
        reason = "가입자 정보 저장 응답 시간이 초과되었습니다." if status == "failed" else "같은 주소의 가입자가 여러 명입니다."
        result["receipts"]["member"].update(status=stage_status, reason=reason)
        heading = "실패 사유 · 마스터페이지 (저장 여부 미확인)" if status == "failed" else "보류 사유 · 마스터페이지"
        incomplete = post().json()
        assert incomplete["sms"] == result["sms"]
        assert incomplete["reply_items"] == [*expected[:2], {**expected[2], "status":"저장 여부 미확인" if status == "failed" else "보류"}]
        assert incomplete["issue_summary"] == f"[{heading}]\n{reason}"
    summary = "동의서 주소로는 가입자를 한 명으로 특정할 수 없습니다.\n등록된 상세 주소를 대조해 주세요."
    result["issue_summary"] = summary
    analyzed = post().json()
    assert analyzed["reply_items"] == incomplete["reply_items"]
    assert summary in analyzed["kakao-reply"]
    assert analyzed["issue_summary"] == f"[보류 사유 · 마스터페이지]\n{summary}"
    assert analyzed["response"] == analyzed["kakao-reply"] and not analyzed["verified"]
    assert analyzed["sms"] == result["sms"]
    for malformed in ({"summary": summary}, "x" * 1501, "  ", "잘못된\x00출력"):
        result["issue_summary"] = malformed
        assert post().json()["issue_summary"] == incomplete["issue_summary"]
    result["sms"]["recipients"].append("01000002000")
    assert post().json()["status"] == "failed"

    result.update(status="blocked", signal_status="disconnected", sms={"should_send":False, "recipients":[], "title":"", "text":""})
    result["receipts"] = {k: {**stage, "status":"blocked" if k == "inventory" else "skipped",
                              "verified":False, "rows":[], "changes":[]} for k in result["receipts"]}
    held = post().json()
    assert held["reply_items"] == [{**item, "status":"홀딩"} for item in expected]
    assert held["sms"]["should_send"] is False


@pytest.mark.parametrize("message,addressee", [
    ("가입자 성명 김하늘\n가입자 번호 010-0000-0000\n관리자: 김바다", "김하늘"),
    ("가입자명：테스트_김하늘", "테스트_김하늘"),
    ("관리자: 김바다\n보호자 성명: 김산들", "가입자"),
    ("가입자: 김하늘\n가입자: 김바다", "가입자"),
])
def test_new_installation_kakao_addressee(message, addressee):
    from app.ax768_new_installation_reply import installation_addressee

    assert installation_addressee(message) == addressee


@pytest.mark.parametrize("selection", [{}, {"workflow_id": "auto"}, {"workflow_id": "device_loss", "received_date": "2026-11-02"}])
def test_device_loss_reply_requires_verified_records(monkeypatch, selection):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    import httpx
    from app.ax768_information import assistant_id_for
    from test_ax768_information import setup as information_setup

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            assert tz == ZoneInfo("Asia/Seoul")
            return cls(2026, 11, 3, tzinfo=tz)

    monkeypatch.setattr("app.ax768_dispatch.datetime", Clock)
    original = httpx.AsyncClient
    client, _ = information_setup(monkeypatch)
    stage = {"status": "updated", "rows": [7], "reason": "확인", "verified": True, "changes": ["저장"]}
    result = {"status": "completed", "region": "울진", "addressee": "김하늘", "response": "기록 확인",
              "receipts": {k: dict(stage) for k in ("roster", "inventory", "as_update", "member")}}
    body = {**selection, "message": "기기분실/김하늘/가상로58"}
    graph = "ax768_device_loss"
    version = "1"
    sends = []

    async def upstream(request):
        if request.method == "GET":
            assert request.url.path == f"/assistants/{assistant_id_for(graph)}/schemas"
            return httpx.Response(200, json={"input_schema": {"properties": {"kakao_version": {"const": version}}}})
        sent = json.loads(request.content)
        sends.append(sent)
        assert sent["assistant_id"] == graph
        assert sent["input"] == {"message": body["message"], "loss_version": "1", "source":"kakao", "kakao_version":"1",
                                 "received_date": selection.get("received_date", "2026-11-03")}
        return httpx.Response(200, json=result)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(upstream), **kw))

    def post():
        return client.post(PATH, json=body, headers=authenticated_headers())

    assert client.post(PATH, json=body).status_code == 401
    assert client.post(PATH, json=body, headers={"Cookie": authenticated_headers()["Cookie"]}).status_code == 403
    assert not sends
    output = post().json()
    assert output["workflow_id"] == "device_loss" and output["verified"]
    assert output["sms"] == {"should_send": False, "recipients": [], "title": "", "text": ""}
    assert output["response"] == output["kakao-reply"] == "[자동 확인]\n김하늘님 기기분실 반영 완료입니다.\n\n■ 반영 영역\n가입자 명부 시트 수정 : 완료\n디바이스 설치 시트 수정 : 완료\n마스터페이지 반영 : 완료\nAS 시트 기재 : 완료\n\n감사합니다."
    result["receipts"]["member"].update(status="unknown", verified=False)
    assert post().json()["status"] == "failed"
    reason = "저장 후 가입자명이 일치하지 않습니다."
    result["receipts"]["member"]["reason"] = reason
    result.update(status="failed", response=reason)
    output = post().json()
    assert not output["verified"]
    assert output["response"] == output["kakao-reply"] == f"[자동 확인]\n마스터페이지 반영 (저장 여부 미확인) · {reason}"
    summary = "가입자명 변경을 확인할 수 없습니다.\n마스터페이지의 가입자명을 대조해 주세요.\n반영 확인: 가입자 명부, 기기 시트."
    result["issue_summary"] = summary
    analyzed = post().json()
    assert analyzed["kakao-reply"] == analyzed["response"] == f"[자동 확인]\n마스터페이지 반영 (저장 여부 미확인) · {summary}"
    assert not analyzed["verified"] and analyzed["receipts"]["member"]["status"] == "unknown"
    del result["issue_summary"]

    reason = "세 지역 가입자 명부에서 이름과 주소가 모두 일치하는 행을 찾지 못했습니다."
    result.update(status="blocked", region=None, response="성함 혹은 주소에서 오탈자가 없는지 확인해주세요. :)")
    for key, record in result["receipts"].items():
        record.update(status="blocked" if key == "roster" else "skipped", rows=[], changes=[], verified=False,
                      reason=reason if key == "roster" else "앞 단계가 완료되지 않았습니다.")
    output = post().json()
    assert output["response"] == output["kakao-reply"] == f"[자동 확인]\n가입자 명부 시트 수정 · {reason}"
    assert not output["verified"]
    version = "0"
    count = len(sends)
    assert post().json()["status"] == "blocked" and len(sends) == count

@pytest.mark.parametrize("action", ["위치조정", "전원연결"])
def test_kakao_source_device_template_for_verified_as_skip(monkeypatch, action):
    result = payload()
    result.update(as_lookup={"status":"not_found"}, as_update={"status":"skipped", "verified":False})
    if action == "전원연결":
        result["member_note"]["note"] = "2026-11-04 [현지관리자 방문] 전원연결"
    client, _ = setup(monkeypatch, result=result)
    body = {"source":"kakao", "message":f"{action}/김순옥/울진북로 164"}
    data = client.post(PATH, json=body, headers=authenticated_headers()).json()
    assert data["verified"] and data["kakao-reply"] == data["response"]
    assert data["response"] == ("[자동 확인]\n김순옥님 기기신호 확인 완료입니다.\n\n■ 반영 영역\n"
                                "AS 시트 기재 : 패스\n마스터페이지 일반사항 기재 : 완료\n\n감사합니다.")
