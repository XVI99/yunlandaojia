"""Offline tokenizer-only inspection. Does not load weights, contact a model or start a server."""
import argparse
import json
from copy import deepcopy
from pathlib import Path
from agent.evidence import MAX_LOGS, MAX_SPANS
from agent.workflow import model_view, prompt
from model.diagnostic_challenges import cases


def budget_cases():
    dataset = cases()
    data = deepcopy(dataset[2]['observations'])
    data.update(collected_at=1000, observability={
        'get_queue_metrics': {'observed_at': 999, 'messages_ready': 1000000,
                              'messages_unacknowledged': 1000000, 'consumers': 100},
        'search_service_logs': {'logs': [
            {'order_id': 'challenge-order', '@timestamp': 999, 'message': f'deadlock found {i}'} for i in range(MAX_LOGS)]},
        'get_order_trace': {'traces': [{'trace_id': 't', 'spans': [
            {'span_id': str(i), 'order_id': 'challenge-order', 'started_at': 999, 'duration_us': 999999999,
             'error': True, 'operation': 'jdbc'} for i in range(MAX_SPANS)]}]}})
    dataset.append({'name': 'auxiliary_finding_limit_specimen', 'observations': data})
    return dataset


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tokenizer', type=Path, default=Path(__file__).resolve().parents[1] / 'models/Qwen2.5-0.5B-Instruct')
    parser.add_argument('--context-length', type=int, default=1536)
    parser.add_argument('--max-tokens', type=int, default=256)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.context_length < 1 or args.max_tokens < 1:
        parser.error('token budgets must be positive')
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(args.tokenizer, local_files_only=True)
    rows = []
    for case in budget_cases():
        size = len(tokenizer.apply_chat_template(prompt(model_view(case['observations'])[0]), add_generation_prompt=True))
        rows.append({'name': case['name'], 'input_tokens': size, 'total_with_output': size + args.max_tokens,
                     'fits': size + args.max_tokens <= args.context_length})
    result = {'tokenizer': str(args.tokenizer), 'context_length': args.context_length, 'max_tokens': args.max_tokens,
              'sample_count': len(rows), 'max_input_tokens': max(row['input_tokens'] for row in rows),
              'all_fit': all(row['fits'] for row in rows),
              'scope': 'Fixture prompts and one auxiliary-limit specimen only; not a bound on all business input or GPU memory validation.',
              'rows': rows}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'rows'}, ensure_ascii=False))
    if not result['all_fit']:
        raise SystemExit(2)


if __name__ == '__main__':
    main()
