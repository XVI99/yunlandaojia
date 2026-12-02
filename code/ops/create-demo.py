"""Create a new, isolated diagnostic demonstration and clear the injected cause before approval."""
import datetime as dt
import json
from pathlib import Path
import time
import uuid
import requests

ROOT=Path(__file__).resolve().parents[1];C=json.loads((ROOT/'.runtime/runtime.json').read_text())
BASE='http://127.0.0.1:11520'


def request(method,path,admin=False,**kw):
    key='FULFILLMENT_ADMIN_KEY' if admin else 'FULFILLMENT_CLIENT_KEY'
    response=requests.request(method,BASE+path,headers={'Authorization':'Bearer '+C[key]},timeout=15,**kw)
    response.raise_for_status();return response.json()


def main():
    serve=request('GET','/api/catalog?city=010')[0]['id']
    body={'userId':9910001,'serveId':serve,'requestKey':str(uuid.uuid4()),'appointmentAt':(dt.datetime.now(dt.timezone.utc)+dt.timedelta(days=2)).isoformat()}
    order=request('POST','/internal/experiments/orders?fault=STATE_NOT_ADVANCED',True,json=body)['id']
    for _ in range(60):
        data=request('GET',f'/internal/orders/{order}/evidence',True)
        if data['consumed']:break
        time.sleep(.2)
    else:raise RuntimeError('demo order did not reach injected state')
    request('PUT',f'/internal/faults/{order}',True,json={'type':'STATE_NOT_ADVANCED','enabled':False})
    result={'orderId':order,'expectedDiagnosis':'STATE_NOT_ADVANCED','faultSwitchCleared':True,'instructions':'在工作台输入订单编号，选择规则基线，诊断后批准恢复并复核。'}
    (ROOT/'.runtime/demo.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
