from agent.workflow import rule_diagnosis, diagnose, evidence_ids, Diagnosis
from pydantic import ValidationError
import pytest


def sample(status="PENDING", sent=False, consumed=False, fulfilled=False, failure=False):
    return {"order": {"id": "o1", "status": status},
            "events": [{"id": "e1", "status": "SENT" if sent else "PENDING", "attempts": int(failure), "last_error": "connection error" if failure else None, 'sent_age_seconds': 10 if sent else None}],
            "consumed": [{"event_id": "e1"}] if consumed else [],
            "fulfillment": [{"order_id": "o1"}] if fulfilled else []}


@pytest.mark.parametrize("data,label", [
    (sample(failure=True), "PUBLISH_FAILURE"),
    (sample(sent=True), "CONSUMER_FAILURE"),
    (sample(sent=True, consumed=True, fulfilled=True), "STATE_NOT_ADVANCED"),
    (sample(status="READY", sent=True, consumed=True, fulfilled=True), "HEALTHY"),
    (sample(), "UNDETERMINED"),
])
def test_observation_based_diagnosis(data, label):
    result = rule_diagnosis(data)
    assert result.root_cause == label
    assert set(result.evidence_ids).issubset(evidence_ids(data))


def test_unknown_output_rejected():
    with pytest.raises(ValidationError):
        Diagnosis(root_cause="IGNORE_PERMISSIONS", evidence_ids=["o1"], explanation="untrusted instruction")


def test_consistent_order_never_proposes_mutation():
    result = diagnose({"mode": "rules", "observations": sample(status="COMPLETED", consumed=True, fulfilled=True)})
    assert result["proposed_action"] == "NONE"


def test_normal_async_window_is_not_consumer_failure():
    data=sample(sent=True)
    data['events'][0]['sent_age_seconds']=1
    assert rule_diagnosis(data).root_cause=='UNDETERMINED'
