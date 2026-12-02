"""Read-only smoke checks for the local delivery; never print credentials or response bodies."""
import datetime as dt
import json
import os
from pathlib import Path
import time

import paramiko
import requests

ROOT = Path(__file__).resolve().parents[1]


def main():
    config = json.loads((ROOT / '.runtime/runtime.json').read_text(encoding='utf-8'))
    checks = []

    def check(name, fn):
        try:
            assert fn(), 'unexpected response'
            checks.append({'name': name, 'passed': True})
        except Exception as exc:
            # URLs, credentials and business data in exceptions are intentionally omitted.
            checks.append({'name': name, 'passed': False, 'error_type': type(exc).__name__})

    def get(url, **kwargs):
        response = requests.get(url, timeout=15, **kwargs)
        response.raise_for_status()
        return response

    check('fulfillment_health', lambda: get('http://127.0.0.1:11520/actuator/health').json()['status'] == 'UP')
    check('diagnosis_console', lambda: get('http://127.0.0.1:11521/').status_code == 200)
    check('vllm_health', lambda: get('http://127.0.0.1:11524/health').status_code == 200)
    check('vllm_lora_loaded', lambda: 'yunlan-diagnostic' in [r['id'] for r in get('http://127.0.0.1:11524/v1/models').json()['data']])
    for name, port in [('operation', 3000), ('agency', 6001), ('consumer', 5175), ('worker', 5176)]:
        check(name + '_html', lambda port=port: 'html' in get(f'http://127.0.0.1:{port}/').text.lower())
    check('authenticated_java_metrics', lambda: 'http_server_requests' in get('http://127.0.0.1:11520/actuator/prometheus', headers={'Authorization': 'Bearer ' + config['FULFILLMENT_DIAGNOSTIC_KEY']}).text)
    check('authenticated_ai_metrics', lambda: 'yunlan_diagnoses' in get('http://127.0.0.1:11521/metrics', headers={'Authorization': 'Bearer ' + config['AI_READER_KEY']}).text)
    host = config['INFRA_HOST']
    check('grafana_health', lambda: get(f'http://{host}:3001/api/health').json()['database'] == 'ok')
    check('grafana_eight_panels', lambda: len(get(f'http://{host}:3001/api/dashboards/uid/yunlan-reliability', auth=('admin', config['GRAFANA_ADMIN_PASSWORD'])).json()['dashboard']['panels']) == 8)
    for service in ['yunlan-fulfillment', 'yunlan-diagnosis', 'yunlan-model']:
        check('traces_' + service, lambda service=service: bool(get(f'http://{host}:16686/api/traces', params={'service': service, 'start': int((time.time()-900)*1e6), 'end': int(time.time()*1e6), 'limit': 1}).json()['data']))
    if os.environ.get('YUNLAN_VM_PASSWORD'):
        def prometheus():
            ssh = paramiko.SSHClient()
            ssh.load_system_host_keys()
            try:
                ssh.connect(host, username='root', password=os.environ['YUNLAN_VM_PASSWORD'], look_for_keys=False, allow_agent=False, timeout=10)
                _, out, _ = ssh.exec_command("curl --fail --silent 'http://127.0.0.1:9090/api/v1/query?query=up'", timeout=15)
                values = json.loads(out.read().decode())['data']['result']
                jobs = {row['metric']['job']: row['value'][1] for row in values}
                return all(jobs.get(job) == '1' for job in ['fulfillment', 'diagnosis', 'vllm'])
            finally:
                ssh.close()
        check('all_three_prometheus_jobs_up', prometheus)
    result = {'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(), 'checks': checks,
              'all_passed': all(row['passed'] for row in checks),
              'prometheus_ssh_checked': bool(os.environ.get('YUNLAN_VM_PASSWORD'))}
    (ROOT / '.runtime/readiness-results.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result, indent=2))
    return 0 if result['all_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
