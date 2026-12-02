"""Read-only import/startup checks. Never creates a merchant payment or marks an order paid."""
import base64
import hashlib
import hmac
import json
import socket
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql
import requests
import yaml

sys.stdout.reconfigure(encoding='utf8')
c=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf8'))
b=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
a=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in b['pageItems'] if x['dataId']=='shared-mysql.yaml')
checks=[]


def check(name,passed):
    checks.append({'name':name,'passed':bool(passed)})
    print(('PASS ' if passed else 'FAIL ')+name,flush=True)
    if not passed:raise AssertionError(name)


def jwt():
    def enc(value):return base64.urlsafe_b64encode(json.dumps(value,separators=(',',':')).encode()).rstrip(b'=').decode()
    value=enc({'alg':'HS256','typ':'JWT'})+'.'+enc({'user':{'id':9876543210,'userType':1,'name':base64.b64encode(b'import-check').decode()},'exp':int(time.time())+60})
    return value+'.'+base64.urlsafe_b64encode(hmac.new(c['COURSE_CUSTOMER_JWT_KEY'].encode(),value.encode(),hashlib.sha256).digest()).rstrip(b'=').decode()


def counts(db):
    with db.cursor() as q:
        result={}
        for table in ['trading','refund_record']:
            q.execute('SELECT COUNT(*) FROM `jzo2o-trade`.`'+table+'`');result[table]=q.fetchone()[0]
        return result


def main():
    report={'checks':checks,'merchant_payment_executed':False,'passed':False}
    with pymysql.connect(host=c['INFRA_HOST'],user=a['username'],password=str(a['password'])) as db:
        before=counts(db)
        try:
            r=requests.get('http://127.0.0.1:11505/trade/doc.html',timeout=10)
            check('supplied_trade_api_page',r.status_code==200)
            r=requests.get('http://127.0.0.1:11505/trade/inner/tradings/findByProductOrder',timeout=10)
            check('internal_trade_requires_service_credential',r.status_code==403)
            headers={'X-Trade-Key':c['TRADE_INTERNAL_KEY']}
            r=requests.get('http://127.0.0.1:11505/trade/inner/tradings/findByProductOrder',
                params={'productAppId':'source-import-check','productOrderNo':9223372036854770000},headers=headers,timeout=10)
            check('business_key_lookup_reads_supplied_trading_table',r.status_code==200 and (not r.content or r.json() is None))
            # Even an accidentally enabled channel cannot submit a zero-value test request.
            r=requests.post('http://127.0.0.1:11505/trade/inner/native',headers=headers,
                json={'enterpriseId':0,'productAppId':'source-import-check','productOrderNo':9223372036854770000,
                      'tradingChannel':'WECHAT_PAY','tradingAmount':0,'memo':'invalid-contract-check'},timeout=10)
            check('unconfigured_merchant_cannot_report_payment_success',r.status_code==503)
            with socket.socket() as sock:
                check('old_simulator_port_closed',sock.connect_ex(('127.0.0.1',11525))!=0)
            r=requests.get('http://127.0.0.1:11520/actuator/health',timeout=10)
            check('fulfillment_service_restarted',r.status_code==200 and r.json().get('status')=='UP')
            r=requests.post('http://127.0.0.1:11500/trade/consumer/tradings/00000000-0000-0000-0000-000000000001/simulate',
                headers={'Authorization':jwt()},timeout=10)
            check('simulation_endpoint_removed_from_running_gateway_flow',r.status_code==404)
            with db.cursor() as q:
                q.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='jzo2o-fulfillment' AND table_name='f_trade_bindings'")
                check('uuid_to_numeric_binding_table_initialized',q.fetchone()[0]==1)
            db.commit()
            check('merchant_transactions_and_refunds_unchanged',counts(db)==before)
            report['passed']=True
        finally:
            (ROOT/'.runtime/course-source-live-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':main()
