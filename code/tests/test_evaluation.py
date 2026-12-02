from unittest.mock import patch
import pytest
from model.evaluate_challenges import classification_metrics, compare_reports, evaluate


def test_unavailable_predictions_remain_in_accuracy_denominator():
    result = classification_metrics(['HEALTHY', 'HEALTHY', 'UNDETERMINED'], ['HEALTHY', 'UNAVAILABLE', 'UNDETERMINED'])
    assert result['accuracy'] == pytest.approx(2 / 3)
    assert result['per_class']['HEALTHY']['recall'] == .5
    assert result['per_class']['UNDETERMINED']['precision'] == 1
    assert result['abstention_count'] == 1


def test_identical_dataset_required_for_comparison():
    report = {'dataset_sha256': 'abc', 'prompt_sha256': 'def', 'sample_count': 3, 'run_label': 'rules',
              'raw_metrics': {'accuracy': .5, 'macro_f1': .4}}
    other = {**report, 'run_label': 'lora', 'raw_metrics': {'accuracy': .8, 'macro_f1': .6}}
    assert compare_reports(report, other)['raw_accuracy_delta'] == pytest.approx(.3)
    with pytest.raises(ValueError, match='different'):
        compare_reports(report, {**other, 'dataset_sha256': 'changed'})
    with pytest.raises(ValueError, match='prompts'):
        compare_reports(report, {**other, 'prompt_sha256': 'changed'})


def test_rule_fixture_evaluation_tracks_action_and_signal_extraction_separately():
    output = evaluate('rules', 'offline-rules')
    assert output['sample_count'] == 23
    assert output['raw_correct'] == output['sample_count']
    assert output['correct_actions'] == output['sample_count']
    assert output['signal_hypotheses_cases'] == output['signal_hypotheses_correct'] == 6
    assert len(output['dataset_sha256']) == 64
