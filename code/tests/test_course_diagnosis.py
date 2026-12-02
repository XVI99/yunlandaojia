"""Native course diagnosis: missing legacy evidence never proves a messaging failure."""
import copy
from unittest.mock import patch
import pytest
from agent import course, workflow
from agent.app import Incident
from pydantic import ValidationError


def sample(code=0, status='NO_PAY'):
    return {'schema':'course-v1', 'order':{'id':'123456789000000001','status':status,
            'status_code':code,'pay_status':2 if code==0 else 4,'refund_status':0,
            'payment_overdue':False,'appointment_elapsed':False},
            'course':{'states':[{'id':'7','biz_id':'123456789000000001','state':status}],
                      'services':[], 'seize':[], 'dispatch':[], 'refund_tasks':[]},
            'events':[], 'consumed':[], 'fulfillment':[]}


@pytest.mark.parametrize('code,status',[(0,'NO_PAY'),(600,'CANCELED'),(700,'CLOSED')])
def test_normal_course_order_has_no_legacy_write_suggestion(code,status):
    result=workflow.diagnose({'mode':'rules','observations':sample(code,status)})
    assert result['diagnosis']['root_cause']=='HEALTHY'
    assert result['proposed_action']=='NONE'


def test_missing_diversion_is_unknown_not_consumer_failure():
    result=workflow.rule_diagnosis(sample(100,'DISPATCHING'))
    assert result.root_cause=='UNDETERMINED'


def test_state_conflict_is_observed_but_never_directly_reconciled():
    data=sample(100,'DISPATCHING');data['course']['states'][0]['state']='NO_PAY'
    result=workflow.diagnose({'mode':'rules','observations':data})
    assert result['diagnosis']['root_cause']=='STATE_NOT_ADVANCED'
    assert result['proposed_action']=='NONE'
    assert set(result['diagnosis']['evidence_ids'])<=workflow.evidence_ids(data)


@pytest.mark.parametrize('status_code',[0,1])
def test_agency_pending_assignment_and_assigned_service_are_both_valid(status_code):
    data=sample(200,'NO_SERVE');data['course']['services']=[{'id':'88','orders_id':data['order']['id'],'serve_status':status_code}]
    assert workflow.rule_diagnosis(data).root_cause=='HEALTHY'


def test_partial_service_and_overdue_order_require_investigation():
    assert workflow.rule_diagnosis(sample(300,'SERVING')).root_cause=='UNDETERMINED'
    data=sample();data['order']['payment_overdue']=True
    assert workflow.rule_diagnosis(data).root_cause=='UNDETERMINED'


def test_course_aliases_hide_real_order_and_reference_real_evidence():
    data=sample();original=copy.deepcopy(data)
    view,mapping=workflow.model_view(data)
    assert view['order']['id']=='current'
    assert mapping['course:states:r0']=='course:states:7'
    assert '123456789000000001' not in str(workflow.prompt(view))
    assert data==original


def test_matching_model_output_cannot_authorize_course_recovery():
    data=sample(100,'DISPATCHING');data['course']['states'][0]['state']='NO_PAY'
    candidate=workflow.Diagnosis(**course.diagnosis(data))
    with patch.object(workflow,'model_diagnosis',return_value=candidate):
        assert workflow.diagnose({'mode':'model','observations':data})['proposed_action']=='NONE'
    with patch.object(workflow.httpx.Client,'post') as send:
        assert workflow.recover({'approved':True,'observations':data})['recovery']['status']=='BLOCKED'
        send.assert_not_called()


def test_verification_does_not_claim_an_unexecuted_recovery():
    result=course.verification(sample())
    assert result['consistent'] is True and result['recovered'] is False


@pytest.mark.parametrize('value',['not-an-id','123e4567-e89b-12d3-a456-426614174000','0','-1','9223372036854775808'])
def test_incident_rejects_noncourse_identifiers(value):
    with pytest.raises(ValidationError):Incident(order_id=value)
