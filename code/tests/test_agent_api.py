"""Real LangGraph/SQLite/API, mocked business reads and writes; no infrastructure required."""
import sqlite3
import uuid
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.sqlite import SqliteSaver
from agent import app as api
from agent import workflow
from agent.audit import AuditStore
from tests.test_course_diagnosis import sample as course_order
from tests.test_workflow import sample


@pytest.fixture
def client(tmp_path, monkeypatch):
    connection = sqlite3.connect(tmp_path / 'checkpoints.sqlite', check_same_thread=False)
    monkeypatch.setattr(api, 'connection', connection)
    monkeypatch.setattr(api, 'graph', workflow.build_graph(SqliteSaver(connection)))
    monkeypatch.setattr(api, 'audit', AuditStore(tmp_path / 'audit.sqlite'))
    keys = {'AI_READER_KEY': 'read-token', 'AI_OPERATOR_KEY': 'operator-token'}
    monkeypatch.setattr(api, 'secret', lambda key: keys.get(key, ''))
    async def collect(*args):
        return sample(failure=True)
    monkeypatch.setattr(workflow, 'collect_mcp', collect)
    with TestClient(api.app) as test_client:
        yield test_client


def headers(operator=False):
    return {'Authorization': 'Bearer ' + ('operator-token' if operator else 'read-token')}


def create(client):
    response = client.post('/incidents', headers=headers(), json={'order_id': '123456789000000001'})
    assert response.status_code == 200, response.text
    return response.json()['incident_id']


def test_approval_cannot_be_skipped_and_decline_is_audited(client, monkeypatch):
    key = create(client)
    pending = client.get(f'/incidents/{key}', headers=headers()).json()
    assert pending['task_status'] == 'WAITING_APPROVAL'
    assert pending['resumable'] is False
    send = Mock()
    monkeypatch.setattr(workflow.httpx.Client, 'post', send)
    assert client.post(f'/incidents/{key}/resume', headers=headers()).status_code == 409
    assert client.post(f'/incidents/{key}/approval', headers=headers(), json={'approved': True}).status_code == 403
    response = client.post(f'/incidents/{key}/approval', headers=headers(True), json={'approved': False})
    assert response.status_code == 200, response.text
    assert response.json()['state']['recovery']['status'] == 'DECLINED'
    send.assert_not_called()
    log = client.get(f'/incidents/{key}/audit', headers=headers()).json()['items']
    assert [row['action'] for row in log] == ['CREATE', 'CREATE', 'DECLINE', 'DECLINE']
    assert log[-1]['actor'] == 'operator'


def test_reader_can_view_audit_but_unauthenticated_cannot(client):
    key = create(client)
    assert client.get(f'/incidents/{key}/audit').status_code == 403
    assert client.get(f'/incidents/{key}/audit', headers={'Authorization': 'Bearer '}).status_code == 403
    assert client.get(f'/incidents/{key}/audit?limit=201', headers=headers()).status_code == 422
    assert client.get('/incidents/not-a-uuid', headers=headers()).status_code == 422


def test_approval_failure_retains_checkpoint_and_resumes_without_reapproval(client, monkeypatch):
    key = create(client)
    # A process/runtime exception before a result is checkpointed must remain recoverable.
    monkeypatch.setattr(workflow.httpx.Client, 'post', Mock(side_effect=RuntimeError('simulated crash')))
    response = client.post(f'/incidents/{key}/approval', headers=headers(True), json={'approved': True})
    assert response.status_code == 503
    assert response.json()['detail']['incident_id'] == key
    state = client.get(f'/incidents/{key}', headers=headers()).json()
    assert state['state']['approved'] is True and 'recover' in state['next']
    # Reopen SQLite and rebuild the graph to simulate the service restarting.
    api.graph = workflow.build_graph(SqliteSaver(api.connection))
    import httpx
    monkeypatch.setattr(workflow.httpx.Client, 'post', Mock(return_value=httpx.Response(200, json={'status': 'ALREADY_APPLIED'})))
    resumed = client.post(f'/incidents/{key}/resume', headers=headers())
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()['state']['recovery']['status'] == 'ALREADY_APPLIED'
    assert resumed.json()['next'] == []
    log = client.get(f'/incidents/{key}/audit', headers=headers()).json()['items']
    assert any(row['action'] == 'APPROVE' and row['outcome'] == 'FAILED' for row in log)


def test_failed_course_collection_resumes_after_reopening_storage(client, monkeypatch, tmp_path):
    async def unavailable(*args):
        raise RuntimeError('business evidence unavailable')

    monkeypatch.setattr(workflow, 'collect_mcp', unavailable)
    response = client.post('/incidents', headers=headers(), json={'order_id': '123456789000000001'})
    assert response.status_code == 503
    key = response.json()['detail']['incident_id']

    api.connection.close()
    api.audit.close()
    connection = sqlite3.connect(tmp_path / 'checkpoints.sqlite', check_same_thread=False)
    monkeypatch.setattr(api, 'connection', connection)
    monkeypatch.setattr(api, 'graph', workflow.build_graph(SqliteSaver(connection)))
    monkeypatch.setattr(api, 'audit', AuditStore(tmp_path / 'audit.sqlite'))

    response = client.get(f'/incidents/{key}', headers=headers())
    assert response.status_code == 200
    pending = response.json()
    assert pending['state']['order_id'] == '123456789000000001'
    assert pending['task_status'] == 'INCOMPLETE'
    assert pending['resumable'] is True
    assert 'collect' in pending['next']

    async def available(*args):
        return course_order()

    monkeypatch.setattr(workflow, 'collect_mcp', available)
    response = client.post(f'/incidents/{key}/resume', headers=headers())
    assert response.status_code == 200
    completed = response.json()
    assert completed['incident_id'] == key
    assert completed['task_status'] == 'COMPLETED'
    assert completed['resumable'] is False
    assert completed['requires_review'] is False
    assert completed['state']['verification']['consistent'] is True
    assert client.post(f'/incidents/{key}/resume', headers=headers()).status_code == 409
    log = client.get(f'/incidents/{key}/audit', headers=headers()).json()['items']
    assert any(row['action'] == 'CREATE' and row['outcome'] == 'FAILED' for row in log)
    assert log[-1]['action'] == 'RESUME'
    assert log[-1]['outcome'] == 'COMPLETED'


def test_course_model_unavailable_completes_with_review_required(client, monkeypatch):
    async def collect(*args):
        return course_order()

    monkeypatch.setattr(workflow, 'collect_mcp', collect)
    monkeypatch.setattr(workflow, 'model_diagnosis', Mock(side_effect=ValueError('invalid model JSON')))
    response = client.post('/incidents', headers=headers(),
                           json={'order_id': '123456789000000001', 'mode': 'model'})
    assert response.status_code == 200
    result = response.json()
    assert result['task_status'] == 'COMPLETED'
    assert result['requires_review'] is True
    assert result['resumable'] is False
    assert result['state']['diagnosis']['root_cause'] == 'UNDETERMINED'
    assert result['state']['model_status']['status'] == 'UNAVAILABLE'
    assert result['state']['verification']['consistent'] is True
    assert result['state']['proposed_action'] == 'NONE'


def test_unsupported_course_model_evidence_is_retained_and_audited(client, monkeypatch):
    async def collect(*args):
        return course_order()

    monkeypatch.setattr(workflow, 'collect_mcp', collect)
    candidate = workflow.Diagnosis(root_cause='HEALTHY', evidence_ids=['course:states:missing'],
                                    explanation='unsupported model statement')
    monkeypatch.setattr(workflow, 'model_diagnosis', Mock(return_value=candidate))
    response = client.post('/incidents', headers=headers(),
                           json={'order_id': '123456789000000001', 'mode': 'model'})
    assert response.status_code == 200
    result = response.json()
    assert result['requires_review'] is True
    assert result['state']['diagnosis']['root_cause'] == 'UNDETERMINED'
    assert result['state']['model_output']['explanation'] == candidate.explanation
    assert result['state']['grounding']['identifiers_exist'] is False
    assert result['state']['proposed_action'] == 'NONE'
    log = client.get(f"/incidents/{result['incident_id']}/audit", headers=headers()).json()['items']
    assert log[-1]['details']['requires_review'] is True
    assert log[-1]['details']['grounding']['identifiers_exist'] is False


def test_course_recheck_explains_changed_business_evidence(client, monkeypatch):
    reads = []

    async def collect(*args):
        evidence = course_order()
        if reads:
            evidence['course']['states'][0]['state'] = 'DISPATCHING'
        reads.append(evidence)
        return evidence

    monkeypatch.setattr(workflow, 'collect_mcp', collect)
    response = client.post('/incidents', headers=headers(), json={'order_id': '123456789000000001'})
    assert response.status_code == 200
    result = response.json()
    assert result['task_status'] == 'COMPLETED'
    assert result['requires_review'] is True
    assert result['state']['diagnosis']['root_cause'] == 'HEALTHY'
    verification = result['state']['verification']
    assert verification['consistent'] is False
    assert verification['root_cause'] == 'STATE_NOT_ADVANCED'
    assert '不一致' in verification['explanation']
    assert set(verification['evidence_ids']) <= workflow.evidence_ids(reads[-1])
    assert verification['recovered'] is False
