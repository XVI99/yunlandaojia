import pytest
from agent.workflow import diagnose
from model.diagnostic_challenges import cases


@pytest.mark.parametrize('case', cases(), ids=lambda case: case['name'])
def test_boundary_fixture_contract(case):
    output = diagnose({'mode': 'rules', 'observations': case['observations']})
    assert output['diagnosis']['root_cause'] == case['label']
    assert output['proposed_action'] == case['action']
