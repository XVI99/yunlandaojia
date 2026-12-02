import argparse
import datetime as dt
import json
from pathlib import Path
import time
import uuid
import requests

ROOT=Path(__file__).resolve().parents[1];C=json.loads((ROOT/'.runtime/runtime.json').read_text())
JAVA='http://127.0.0.1:11520';AI='http://127.0.0.1:11521'


def request(base,path,role,method='GET',**kw):
    r=requests.request(method,base+path,headers={'Authorization':'Bearer '+C[role]},timeout=30,**kw);r.raise_for_status();return r.json()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('stage',choices=['before','after']);stage=parser.parse_args().stage
    path=ROOT/'.runtime/checkpoint-test.json'
    if stage=='before':
        serve=request(JAVA,'/api/catalog?city=010','FULFILLMENT_CLIENT_KEY')[0]['id']
        body={'userId':9900001,'serveId':serve,'requestKey':str(uuid.uuid4()),'appointmentAt':(dt.datetime.now(dt.timezone.utc)+dt.timedelta(days=2)).isoformat()}
        order=request(JAVA,'/internal/experiments/orders?fault=STATE_NOT_ADVANCED','FULFILLMENT_ADMIN_KEY','POST',json=body)['id']
        for _ in range(40):
            data=request(JAVA,f'/internal/orders/{order}/evidence','FULFILLMENT_DIAGNOSTIC_KEY')
            if data['consumed']:break
            time.sleep(.2)
        task=request(AI,'/incidents','AI_READER_KEY','POST',json={'order_id':order,'mode':'rules'})
        assert task['awaiting_approval']
        path.write_text(json.dumps({'order':order,'incident':task['incident_id']}))
        print('Persistent approval checkpoint created')
    else:
        ids=json.loads(path.read_text());order=ids['order'];incident=ids['incident']
        task=request(AI,f'/incidents/{incident}','AI_READER_KEY')
        assert task['awaiting_approval'] and task['state']['order_id']==order
        request(JAVA,f'/internal/faults/{order}','FULFILLMENT_ADMIN_KEY','PUT',json={'type':'STATE_NOT_ADVANCED','enabled':False})
        result=request(AI,f'/incidents/{incident}/approval','AI_OPERATOR_KEY','POST',json={'approved':True})
        assert result['state']['verification']['recovered']
        result={'test':'checkpoint_process_restart','passed':True,'approval_checkpoint_retained':True,'recovered_after_resume':True}
        (ROOT/'.runtime/checkpoint-restart-results.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))


if __name__=='__main__':main()
