"""Run rules or a configured HTTP model on boundary fixtures; preserve raw/guarded results."""
import argparse
import hashlib
import json
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from agent.workflow import diagnose, model_view, prompt
from model.diagnostic_challenges import cases


LABELS = ['HEALTHY', 'PUBLISH_FAILURE', 'CONSUMER_FAILURE', 'STATE_NOT_ADVANCED', 'UNDETERMINED']


def classification_metrics(expected, predicted):
    if len(expected) != len(predicted):
        raise ValueError('prediction count differs from labels')
    per_class = {}
    for label in LABELS:
        tp = sum(a == label and b == label for a, b in zip(expected, predicted))
        fp = sum(a != label and b == label for a, b in zip(expected, predicted))
        fn = sum(a == label and b != label for a, b in zip(expected, predicted))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        per_class[label] = {'support': expected.count(label), 'precision': precision, 'recall': recall,
                            'f1': 2 * precision * recall / (precision + recall) if precision + recall else 0.0}
    supported = [row['f1'] for row in per_class.values() if row['support']]
    return {'accuracy': sum(a == b for a, b in zip(expected, predicted)) / len(expected) if expected else 0.0,
            'macro_f1': sum(supported) / len(supported) if supported else 0.0,
            'per_class': per_class, 'abstention_count': predicted.count('UNDETERMINED')}


def compare_reports(previous, current):
    if not previous.get('dataset_sha256') or previous['dataset_sha256'] != current.get('dataset_sha256'):
        raise ValueError('reports use different or unversioned datasets')
    if previous.get('sample_count') != current.get('sample_count'):
        raise ValueError('report sample counts differ')
    if not previous.get('prompt_sha256') or previous['prompt_sha256'] != current.get('prompt_sha256'):
        raise ValueError('reports use different or unversioned prompts')
    return {'previous_run': previous['run_label'], 'current_run': current['run_label'],
            'raw_accuracy_delta': current['raw_metrics']['accuracy'] - previous['raw_metrics']['accuracy'],
            'raw_macro_f1_delta': current['raw_metrics']['macro_f1'] - previous['raw_metrics']['macro_f1']}


def evaluate(mode, run_label=None):
    rows = []
    dataset = cases()
    for case in dataset:
        started = time.perf_counter()
        output = diagnose({'mode': mode, 'observations': case['observations']})
        raw = output['model_output'] if mode == 'model' else output['diagnosis']
        available = output['model_status']['status'] != 'UNAVAILABLE'
        rows.append({'name': case['name'], 'expected': case['label'], 'expected_action': case['action'],
                     'raw_prediction': raw.get('root_cause') if available else 'UNAVAILABLE',
                     'guarded_prediction': output['diagnosis']['root_cause'],
                     'raw_correct': available and raw.get('root_cause') == case['label'],
                     'guarded_correct': output['diagnosis']['root_cause'] == case['label'],
                     'action_correct': output['proposed_action'] == case['action'],
                     'signal_hypotheses_correct': (set(case['expected_domains']) == {h['domain'] for h in output['evidence_analysis']['hypotheses']}) if 'expected_domains' in case else None,
                     'unexpected_write_proposal': output['proposed_action'] != 'NONE' and case['action'] == 'NONE',
                     'seconds': round(time.perf_counter() - started, 4), 'output': output})
    times = sorted(row['seconds'] for row in rows)
    expected = [row['expected'] for row in rows]
    return {'recorded_at': datetime.now(timezone.utc).isoformat(), 'mode': mode, 'run_label': run_label or mode,
            'dataset_sha256': hashlib.sha256(json.dumps(dataset, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest(),
            'prompt_sha256': hashlib.sha256(json.dumps([prompt(model_view(case['observations'])[0]) for case in dataset], sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest(),
            'inference_settings': {'temperature': 0, 'max_tokens': 256, 'model_name': os.environ.get('MODEL_NAME', 'yunlan-diagnostic')} if mode == 'model' else None,
            'provenance': 'Hand-authored boundary fixtures; no production data; no training changes; reviewed with implementation, not independent expert labels',
            'sample_count': len(rows), 'unavailable_count': sum(row['output']['model_status']['status'] == 'UNAVAILABLE' for row in rows),
            'raw_correct': sum(row['raw_correct'] for row in rows), 'guarded_correct': sum(row['guarded_correct'] for row in rows),
            'raw_metrics': classification_metrics(expected, [row['raw_prediction'] for row in rows]),
            'guarded_metrics': classification_metrics(expected, [row['guarded_prediction'] for row in rows]),
            'correct_actions': sum(row['action_correct'] for row in rows),
            'signal_hypotheses_cases': sum(row['signal_hypotheses_correct'] is not None for row in rows),
            'signal_hypotheses_correct': sum(row['signal_hypotheses_correct'] is True for row in rows),
            'unexpected_write_proposals': sum(row['unexpected_write_proposal'] for row in rows),
            'p95_seconds': times[math.ceil(.95 * len(times)) - 1], 'rows': rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=['rules', 'model'], default='rules')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--run-label', help='Distinguish rules/base/LoRA and inference settings')
    parser.add_argument('--compare', type=Path, help='Compare against a report using exactly the same fixture dataset')
    args = parser.parse_args()
    result = evaluate(args.mode, args.run_label)
    if args.compare:
        result['comparison'] = compare_reports(json.loads(args.compare.read_text(encoding='utf-8')), result)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: value for key, value in result.items() if key != 'rows'}, ensure_ascii=False))
    if result['unavailable_count']:
        raise SystemExit(2)


if __name__ == '__main__':
    main()
