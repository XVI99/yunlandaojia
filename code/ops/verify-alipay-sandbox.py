"""Verify sandbox QR precreation and query through the imported TradeApplication.

Does not scan, pay, refund, close, or mark a payment successful. Reuses its own
business key on subsequent runs. Reports contain no credentials or signed requests.
"""
import base64
import datetime as dt
import json
import pathlib
import re
import secrets
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '.venv-ops/Lib/site-packages'))
import pymysql
import requests

HOST = 'openapi-sandbox.dl.alipaydev.com'
BASE = 'http://127.0.0.1:11505/trade'
REPORT_PATH = ROOT / '.runtime/alipay-sandbox-check.json'


def main():
    config = json.loads((ROOT / '.runtime/runtime.json').read_text(encoding='utf-8-sig'))
    setup = json.loads((ROOT / '.runtime/alipay-sandbox-setup.json').read_text(encoding='utf-8-sig'))
    if not config.get('TRADE_SANDBOX_ONLY') or setup.get('gateway_host') != HOST:
        raise RuntimeError('Sandbox setup is required')
    previous = json.loads(REPORT_PATH.read_text(encoding='utf-8-sig')) if REPORT_PATH.exists() else {}
    product_no = previous.get('product_order_no', 9_000_000_000 + secrets.randbelow(1_000_000_000))
    report = {'verified_at': dt.datetime.now(dt.timezone.utc).isoformat(),
              'environment': 'sandbox', 'passed': False, 'product_app_id': 'yunlan-alipay-sandbox-check',
              'product_order_no': product_no, 'checks': [], 'buyer_payment_executed': False,
              'callback_delivery_verified': False}
    headers = {'X-Trade-Key': config['TRADE_INTERNAL_KEY']}

    def check(name, ok):
        report['checks'].append({'name': name, 'passed': bool(ok)})
        print(('PASS ' if ok else 'FAIL ') + name, flush=True)
        if not ok:
            raise AssertionError(name)

    def request(method, path, **kwargs):
        response = requests.request(method, BASE + path, headers=headers, timeout=(3, 25), **kwargs)
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code != 200 or (isinstance(body, dict) and 'code' in body and body['code'] not in [0, 200]):
            failure = {'http_status': response.status_code, 'application_code': body.get('code')}
            message = str(body.get('msg', ''))
            inner_error = response.headers.get('INNER-ERROR')
            if inner_error:
                try:
                    code, message = base64.b64decode(inner_error).decode('utf-8').split('|', 1)
                    failure['application_code'] = int(code)
                except (ValueError, UnicodeDecodeError):
                    pass
            # Only retain provider error identifiers, never arbitrary response content.
            match = re.search(r'([0-9]{5})/([A-Za-z0-9_.]+)', message)
            if match:
                failure.update(provider_code=match[1], provider_sub_code=match[2])
            report['request_failure'] = failure
            raise RuntimeError('TradeApplication rejected the sandbox request')
        return body.get('data', body) if isinstance(body, dict) else body

    try:
        unauthorized = requests.post(BASE + '/inner/native', json={}, timeout=5)
        check('internal payment API requires its server credential', unauthorized.status_code == 403)
        callback = requests.post(BASE + '/open/notify/ALI_PAY', data={}, timeout=5)
        check('public callbacks remain disabled', callback.status_code == 503)
        payload = {'enterpriseId': setup['enterprise_id'], 'productAppId': report['product_app_id'],
                   'productOrderNo': product_no, 'tradingChannel': 'ALI_PAY',
                   'tradingAmount': '0.01', 'memo': 'Yunlan Alipay sandbox check', 'changeChannel': False}
        created = request('POST', '/inner/native', json=payload)
        trading_no = str(created.get('tradingOrderNo', ''))
        report['trading_order_no'] = trading_no
        check('official sandbox returns a QR code and an unpaid trade',
              bool(created.get('qrCode')) and created.get('tradingState') == 2 and trading_no.isdigit())
        qr = created['qrCode']
        if qr.startswith('data:image/') and ';base64,' in qr:
            image_path = ROOT / '.runtime/alipay-sandbox-qr.png'
            image_path.write_bytes(base64.b64decode(qr.split(';base64,', 1)[1], validate=True))
            report['qr_image_path'] = str(image_path)
        repeated = request('POST', '/inner/native', json=payload)
        check('repeated precreate reuses the existing transaction',
              str(repeated.get('tradingOrderNo')) == trading_no and repeated.get('qrCode') == qr)
        queried = request('GET', '/inner/tradings/findTradResultByTradingOrderNo',
                          params={'tradingOrderNo': trading_no})
        check('query stays unpaid before buyer payment', queried.get('tradingState') == 2)
        connection = pymysql.connect(host=config['INFRA_HOST'], user=config['TRADE_DB_USER'],
                                     password=config['TRADE_DB_PASSWORD'], database='jzo2o-trade')
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT COUNT(*),MIN(trading_state),MAX(trading_state) FROM trading '
                               'WHERE product_app_id=%s AND product_order_no=%s',
                               (report['product_app_id'], product_no))
                count, minimum, maximum = cursor.fetchone()
                check('database contains one unpaid transaction', count == 1 and minimum == maximum == 2)
        finally:
            connection.close()
        report['passed'] = True
    except Exception as exc:
        report['error_type'] = type(exc).__name__
        print('Sandbox verification incomplete: ' + type(exc).__name__, flush=True)
        if 'request_failure' in report:
            print(json.dumps(report['request_failure']), flush=True)
    finally:
        REPORT_PATH.write_text(json.dumps(report, indent=2), encoding='utf-8')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
