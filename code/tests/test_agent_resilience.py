import asyncio
from unittest.mock import patch

import httpx
import pytest
from agent import workflow
from agent.audit import AuditStore
from tests.test_workflow import sample


@pytest.mark.parametrize('error', [httpx.ReadTimeout('timeout'), ValueError('invalid JSON'), KeyError('choices')])
def test_model_failure_never_proposes_recovery(error):
    with patch.object(workflow, 'model_diagnosis', side_effect=error):
        result = workflow.diagnose({'mode': 'model', 'observations': sample(failure=True)})
    assert result['diagnosis']['root_cause'] == 'UNDETERMINED'
    assert result['proposed_action'] == 'NONE'
    assert result['model_status'] == {'status': 'UNAVAILABLE', 'error_type': type(error).__name__}


def test_missing_age_does_not_imply_timeout_and_model_view_preserves_age():
    data = sample(sent=True)
    assert workflow.rule_diagnosis(workflow.model_view(data)[0]).root_cause == 'CONSUMER_FAILURE'
    del data['events'][0]['sent_age_seconds']
    assert workflow.rule_diagnosis(data).root_cause == 'UNDETERMINED'


@pytest.mark.parametrize('missing', ['consumed', 'fulfillment'])
def test_partial_commit_evidence_never_proposes_replay(missing):
    data = sample(sent=True, consumed=True, fulfilled=True)
    data[missing] = []
    result = workflow.diagnose({'mode': 'rules', 'observations': data})
    assert result['diagnosis']['root_cause'] == 'UNDETERMINED'
    assert result['proposed_action'] == 'NONE'


def test_readonly_subprocess_environment(monkeypatch):
    monkeypatch.setenv('FULFILLMENT_ADMIN_KEY', 'do-not-inherit')
    monkeypatch.setenv('AI_OPERATOR_KEY', 'do-not-inherit')
    monkeypatch.setenv('FULFILLMENT_DIAGNOSTIC_KEY', 'readonly')
    env = workflow.tool_environment()
    assert 'FULFILLMENT_ADMIN_KEY' not in env and 'AI_OPERATOR_KEY' not in env
    assert env['FULFILLMENT_DIAGNOSTIC_KEY'] == 'readonly'
    assert env['YUNLAN_CONFIG_FILE'] == ''


def test_collection_deadline_cancels_hung_session(monkeypatch):
    stopped = []
    async def hung(*args):
        try:
            await asyncio.sleep(10)
        finally:
            stopped.append(True)
    monkeypatch.setenv('MCP_COLLECTION_TIMEOUT_SECONDS', '0.02')
    monkeypatch.setattr(workflow, '_collect_mcp', hung)
    with pytest.raises(RuntimeError, match='deadline'):
        asyncio.run(workflow.collect_mcp('o1'))
    assert stopped == [True]


def test_write_timeout_is_unknown_and_not_retried():
    with patch.object(workflow.httpx.Client, 'post', side_effect=httpx.ReadTimeout('ambiguous')) as send:
        result = workflow.recover({'approved': True, 'approved_by': 'operator:9', 'operation_id': 'operation-1',
                                  'order_id': 'o1', 'proposed_action': 'REPLAY', 'observations': sample(failure=True), 'proposed_event_id': 'e1'})
    assert send.call_count == 1
    assert result['recovery']['status'] == 'UNKNOWN'
    assert send.call_args.kwargs['headers']['X-Approved-By'] == 'operator:9'


def test_replay_selects_failed_event_instead_of_first_row():
    data = sample(failure=True)
    data['events'].insert(0, {'id': 'fresh', 'status': 'SENT', 'sent_age_seconds': 0, 'attempts': 0, 'last_error': None})
    result = workflow.diagnose({'mode': 'rules', 'observations': data})
    assert result['proposed_action'] == 'REPLAY'
    assert result['proposed_event_id'] == 'e1'


def test_audit_survives_restart_and_paginates(tmp_path):
    path = tmp_path / 'audit.sqlite'
    audit = AuditStore(path)
    audit.append('i1', 'operator:9', 'APPROVE', 'REQUESTED')
    audit.close()
    reopened = AuditStore(path)
    reopened.append('i1', 'operator:9', 'APPROVE', 'COMPLETED')
    assert len(reopened.list('i1', limit=1)) == 1
    assert reopened.list('i1', after=1)[0]['outcome'] == 'COMPLETED'
    assert reopened.list('another-task') == []
    reopened.close()
