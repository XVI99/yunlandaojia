"""Bounded, order-correlated observability facts. Raw log text never enters the model prompt."""
import hashlib
import json
import math
import re
import time
from datetime import datetime

MAX_FINDINGS = 12
MAX_LOGS = 6
MAX_SPANS = 5

# Match only fixed diagnostic signatures; never copy arbitrary messages, tokens or personal data.
SIGNATURES = (
    ('DB_DEADLOCK', re.compile(r'deadlock found|deadlockloser|sqlstate\W*40001', re.I)),
    ('DB_LOCK_TIMEOUT', re.compile(r'lock wait timeout|cannotacquirelock', re.I)),
    ('DB_POOL_EXHAUSTED', re.compile(r'hikaripool.{0,80}connection is not available|connection pool.{0,40}exhaust', re.I)),
    ('MQ_CONNECTION_FAILURE', re.compile(r'(?:rabbit|amqp|broker).{0,100}(?:connection refused|connection reset|connectexception|connection timed out)', re.I)),
    ('CONSUMER_HANDLER_ERROR', re.compile(r'listenerexecutionfailed|consumer.{0,60}(?:processing failed|handler failed)', re.I)),
)


def timestamp(value):
    try:
        if isinstance(value, (float, int)) and not isinstance(value, bool):
            return float(value) if math.isfinite(value) else None
        if isinstance(value, str):
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
            return parsed.timestamp() if parsed.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        pass
    return None


def recent(value, now, window):
    parsed = timestamp(value)
    return parsed is not None and -5 <= now - parsed <= window


def bounded_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 10**15 and math.isfinite(value)


def rows(value, limit):
    return value[:limit] if isinstance(value, list) else []


def operation_group(value):
    text = str(value).lower()
    for needle, group in [('publish', 'MQ_PUBLISH'), ('consume', 'MQ_CONSUME'), ('jdbc', 'DATABASE'),
                          ('mysql', 'DATABASE'), ('redis', 'CACHE'), ('http', 'HTTP')]:
        if needle in text:
            return group
    return 'OTHER'


def summarize(observations):
    """Return typed facts and collection gaps, never a claim that an operation was repaired."""
    now = timestamp(observations.get('collected_at')) or time.time()
    order_id = observations['order']['id']
    tools = observations.get('observability', {})
    tools = tools if isinstance(tools, dict) else {}
    findings, gaps = [], []

    def add(source, code, scope, values, identity):
        digest = hashlib.sha256(str(identity).encode()).hexdigest()[:16]
        findings.append({'id': source + ':' + digest, 'source': source, 'code': code,
                         'scope': scope, 'values': values})

    queue = tools.get('get_queue_metrics', {})
    if not isinstance(queue, dict) or queue.get('unavailable'):
        gaps.append('QUEUE_UNAVAILABLE')
    elif not recent(queue.get('observed_at'), now, 30):
        gaps.append('QUEUE_TIMING_UNVERIFIED')
    elif all(bounded_number(queue.get(k)) for k in ('messages_ready', 'messages_unacknowledged', 'consumers')):
        values = {k: queue[k] for k in ('messages_ready', 'messages_unacknowledged', 'consumers')}
        code = 'NO_CONSUMERS_WITH_BACKLOG' if values['consumers'] == 0 and values['messages_ready'] > 0 else 'QUEUE_SNAPSHOT'
        add('queue', code, 'shared_queue', values, json.dumps(values, sort_keys=True) + str(queue['observed_at']))
    else:
        gaps.append('QUEUE_SCHEMA_INVALID')

    logs = tools.get('search_service_logs', {})
    if not isinstance(logs, dict) or logs.get('unavailable'):
        gaps.append('LOGS_UNAVAILABLE')
    elif not isinstance(logs.get('logs'), list):
        gaps.append('LOGS_SCHEMA_INVALID')
    else:
        added = 0
        for row in rows(logs.get('logs'), 20):
            if not isinstance(row, dict):
                continue
            message = str(row.get('message', ''))[:4096]
            correlated = row.get('order_id') == order_id or re.search(r'\border[=: ]+' + re.escape(order_id) + r'(?![\w-])', message)
            if not correlated or not recent(row.get('@timestamp'), now, 900):
                continue
            for code, pattern in SIGNATURES:
                if pattern.search(message):
                    add('log', code, 'order', {}, (row.get('@timestamp'), message))
                    added += 1
                    break
            if added >= MAX_LOGS:
                break

    traces = tools.get('get_order_trace', {})
    if not isinstance(traces, dict) or traces.get('unavailable'):
        gaps.append('TRACES_UNAVAILABLE')
    elif not isinstance(traces.get('traces'), list):
        gaps.append('TRACES_SCHEMA_INVALID')
    else:
        spans = []
        for trace in rows(traces.get('traces'), 5):
            if not isinstance(trace, dict):
                continue
            for span in rows(trace.get('spans'), 50):
                if not isinstance(span, dict) or span.get('order_id') != order_id:
                    continue
                if not recent(span.get('started_at'), now, 900) or not bounded_number(span.get('duration_us')):
                    continue
                if span.get('error') is True or span['duration_us'] >= 1_000_000:
                    spans.append((trace.get('trace_id'), span))
        spans.sort(key=lambda row: (row[1].get('error') is True, row[1]['duration_us']), reverse=True)
        for trace_id, span in spans[:MAX_SPANS]:
            add('trace', 'ERROR_SPAN' if span.get('error') is True else 'SLOW_SPAN', 'order',
                {'operation_group': operation_group(span.get('operation')), 'duration_us': span['duration_us']},
                (trace_id, span.get('span_id')))
    # Duplicate log/trace hits must not inflate either the prompt or evidence coverage.
    unique = {item['id']: item for item in findings}
    return {'findings': list(unique.values())[:MAX_FINDINGS], 'gaps': gaps,
            'scope': 'Observability facts support investigation; shared queue metrics do not establish an individual order root cause.'}


def hypotheses(summary, root_cause):
    """Evidence-backed possibilities, kept separate from the business classification and write permissions."""
    result = []
    domains = {'DB_DEADLOCK': 'DATABASE_CONTENTION', 'DB_LOCK_TIMEOUT': 'DATABASE_CONTENTION',
               'DB_POOL_EXHAUSTED': 'DATABASE_CAPACITY', 'CONSUMER_HANDLER_ERROR': 'CONSUMER_PROCESSING',
               'MQ_CONNECTION_FAILURE': 'BROKER_CONNECTIVITY', 'NO_CONSUMERS_WITH_BACKLOG': 'CONSUMER_UNAVAILABLE'}
    for fact in summary['findings']:
        domain = domains.get(fact['code'])
        if not domain or root_cause not in {'PUBLISH_FAILURE', 'CONSUMER_FAILURE', 'UNDETERMINED'}:
            continue
        if domain == 'BROKER_CONNECTIVITY' and root_cause == 'CONSUMER_FAILURE':
            continue
        if domain == 'CONSUMER_UNAVAILABLE' and root_cause != 'CONSUMER_FAILURE':
            continue
        result.append({'domain': domain, 'evidence_ids': [fact['id']], 'status': 'REQUIRES_CONFIRMATION',
                       'scope': fact['scope']})
    return result[:6]
