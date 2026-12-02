"""Create and remove isolated H5 cancellation fixtures without exposing login tokens."""
import argparse
import importlib.util
import json
import pathlib

ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('chapter06_support',ROOT/'tests/chapter06_live.py')
t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t)
parser=argparse.ArgumentParser();parser.add_argument('action',choices=['create','refund-pending','refund-complete','cleanup']);args=parser.parse_args()
fixture_path=ROOT/'.runtime/chapter06-browser-fixtures.json'
state_path=ROOT/'.runtime/chapter06-browser-state.json'
if args.action=='create':
    t.SERVE=t.sql("SELECT id FROM `jzo2o-foundations`.serve WHERE sale_status=2 LIMIT 1")[0]['id']
    f=t.new_order()
    fixture_path.write_text(json.dumps(t.fixtures),encoding='utf8')
    state={'cookies':[],'origins':[{'origin':'http://127.0.0.1:5175','localStorage':[{'name':'token','value':t.jwt(f['user'])}]}]}
    state_path.write_text(json.dumps(state),encoding='utf8')
    (ROOT/'.runtime/chapter06-browser-url.txt').write_text('http://127.0.0.1:5175/#/subPages/order/details?id='+f['id'],encoding='utf8')
    print('Isolated H5 order created:',f['id'])
else:
    t.fixtures.extend(json.loads(fixture_path.read_text(encoding='utf8')))
    f=t.fixtures[0];t.SERVE=f['body']['serveId']
    if args.action=='refund-pending':
        # Create a separate paid order; keep refund pending until the page has been inspected.
        f=t.new_order();t.payload(t.pay(f));t.payload(t.simulate(f));t.wait(lambda:t.row(f)['status']=='READY')
        t.sql("INSERT INTO f_test_failures(entity_id,failure_type,enabled) VALUES(%s,'REFUND',1)",(f['id'],))
        fixture_path.write_text(json.dumps(t.fixtures),encoding='utf8')
        state={'cookies':[],'origins':[{'origin':'http://127.0.0.1:5175','localStorage':[{'name':'token','value':t.jwt(f['user'])}]}]}
        state_path.write_text(json.dumps(state),encoding='utf8')
        (ROOT/'.runtime/chapter06-browser-url.txt').write_text('http://127.0.0.1:5175/#/subPages/order/details?id='+f['id'],encoding='utf8')
        print('Isolated paid H5 order created:',f['id'])
    elif args.action=='refund-complete':
        f=t.fixtures[-1]
        t.sql("UPDATE f_test_failures SET enabled=0 WHERE entity_id=%s AND failure_type='REFUND'",(f['id'],))
        status=t.sql('SELECT status FROM f_refunds WHERE order_id=%s',(f['id'],))[0]['status']
        if status=='FAILED':t.payload(t.as_actor('POST','/orders-manager/operation/refunds/'+f['id']+'/retry',1,4))
        else:t.sql("UPDATE f_refunds SET next_attempt_at=NOW() WHERE order_id=%s",(f['id'],))
        assert t.wait(lambda:t.row(f)['status']=='REFUNDED',40)
        print('H5 refund completed through the real scheduler and simulator payment service.')
    else:
        t.cleanup()
        for path in [state_path,fixture_path,ROOT/'.runtime/chapter06-browser-url.txt']:
            path.unlink(missing_ok=True)
        print('H5 fixtures, fault switches and temporary browser credentials removed.')
