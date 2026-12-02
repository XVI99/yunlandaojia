"""Isolated live payment acceptance; never spends money or prints credentials."""
import base64
import concurrent.futures as futures
import datetime as dt
import hashlib
import hmac
import json
import pathlib
import secrets
import sys
import time
import threading
import uuid

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql
import requests
import yaml

sys.stdout.reconfigure(encoding='utf8')
C=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf8'))
assert C.get('PAYMENT_MODE')=='SIMULATOR','Live acceptance only permits simulator mode'
B=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
DS=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in B['pageItems'] if x['dataId']=='shared-mysql.yaml')
DB=pymysql.connect(host=C['INFRA_HOST'],user=DS['username'],password=str(DS['password']),database='jzo2o-fulfillment',autocommit=True,cursorclass=pymysql.cursors.DictCursor)
BASE=8_000_000_000+secrets.randbelow(100_000_000)
TAG='ch05_'+str(BASE)
TRIGGER='ch05_outbox_'+str(BASE)
TRIGGER_INTENT='ch05_intent_'+str(BASE)
fixtures=[]
report={'fixture_base':BASE,'generated_at':dt.datetime.now(dt.timezone.utc).isoformat(),'mode':'SIMULATOR','checks':[]}

sql_lock=threading.Lock()

def sql(query,args=()):
    with sql_lock, DB.cursor() as cursor:
        cursor.execute(query,args)
        return cursor.fetchall() if cursor.description else cursor.rowcount

def check(name,passed,**evidence):
    row={'name':name,'passed':bool(passed),**evidence};report['checks'].append(row)
    print(json.dumps(row,ensure_ascii=False),flush=True)
    if not passed:raise AssertionError(name)

def jwt(user,role=1):
    enc=lambda obj:base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip('=')
    body=enc({'alg':'HS256','typ':'JWT'})+'.'+enc({'user':{'id':user,'userType':role,'name':base64.b64encode(b'chapter05').decode()},'exp':int(time.time())+3600})
    key=C['COURSE_OPERATION_JWT_KEY' if role==4 else 'COURSE_CUSTOMER_JWT_KEY']
    return body+'.'+base64.urlsafe_b64encode(hmac.new(key.encode(),body.encode(),hashlib.sha256).digest()).decode().rstrip('=')

def api(method,path,user,**kwargs):
    headers={'Authorization':jwt(user),'X-User-Type':'1',**kwargs.pop('headers',{})}
    response=requests.request(method,'http://127.0.0.1:11500'+path,headers=headers,timeout=30,**kwargs)
    try:data=response.json()
    except ValueError:data={}
    for _ in range(3):
        if isinstance(data,dict) and data.get('code')==200 and isinstance(data.get('data'),dict) and 'code' in data['data']:data=data['data']
        else:break
    return response.status_code,data

def ok(response):return response[0]==200 and response[1].get('code')==200
def payload(response):
    if not ok(response):raise AssertionError('API rejected request: '+str(response))
    return response[1]['data']

def remote(method,path,**kwargs):
    return requests.request(method,'http://127.0.0.1:11525'+path,headers={'X-Trade-Key':C['TRADE_INTERNAL_KEY']},timeout=15,**kwargs)

def wait(fn,seconds=30):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        if fn():return True
        time.sleep(.25)
    return False

def row(f):
    return sql('SELECT * FROM `jzo2o-fulfillment`.f_orders_'+str(f['user']%3)+' WHERE id=%s',(f['id'],))[0]

def payment(f):
    rows=sql('SELECT * FROM `jzo2o-fulfillment`.f_payments WHERE order_id=%s',(f['id'],))
    return rows[0] if rows else None

def details(f):return sql('SELECT * FROM `jzo2o-fulfillment`.f_order_details WHERE order_id=%s',(f['id'],))[0]

def new_order(coupon=False):
    user=BASE+len(fixtures)+1;address=user*1000;key=TAG+'-'+str(user);activity=str(uuid.uuid4()) if coupon else None
    fixture={'user':user,'address':address,'key':key,'id':None,'activity':activity};fixtures.append(fixture)
    sql('INSERT INTO `jzo2o-fulfillment`.f_address_book(id,user_id,name,phone,province,city,county,address,lon,lat) VALUES(%s,%s,\'第五章联调用户\',\'13000000000\',\'测试省\',\'测试市\',\'测试区\',\'第五章隔离测试地址\',116.4,39.9)',(address,user))
    if coupon:
        sql('INSERT INTO `jzo2o-fulfillment`.f_coupon_activity(id,stock,remaining,enabled) VALUES(%s,1,0,1)',(activity,))
        sql('INSERT INTO `jzo2o-fulfillment`.f_activity_details(activity_id,name,discount_cents,threshold_cents,starts_at,expires_at) VALUES(%s,\'第五章支付测试券\',100,0,DATE_SUB(NOW(),INTERVAL 1 DAY),DATE_ADD(NOW(),INTERVAL 1 DAY))',(activity,))
        sql('INSERT INTO `jzo2o-fulfillment`.f_coupon_claim(activity_id,user_id) VALUES(%s,%s)',(activity,user))
        sql('INSERT INTO `jzo2o-fulfillment`.f_coupon_validity(activity_id,user_id,expires_at) VALUES(%s,%s,DATE_ADD(NOW(),INTERVAL 1 DAY))',(activity,user))
    body={'serveId':str(SERVE),'addressBookId':str(address),'serveStartTime':(dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))+dt.timedelta(days=2)).strftime('%Y-%m-%d %H:%M:%S'),'purNum':1,'couponId':activity or ''}
    response=api('POST','/orders-manager/consumer/orders/place',user,json=body,headers={'Idempotency-Key':key})
    fixture['id']=payload(response)['id'];fixture['body']=body;
    (ROOT/'.runtime/chapter05-live-fixtures.json').write_text(json.dumps(fixtures),encoding='utf8')
    return fixture

def pay(f,channel='WECHAT_PAY'):
    return api('PUT','/orders-manager/consumer/orders/pay/'+f['id'],f['user'],json={'tradingChannel':channel})

def result(f):return api('GET','/orders-manager/consumer/orders/pay/'+f['id']+'/result',f['user'])
def simulate(f):return api('POST','/trade/consumer/tradings/'+payment(f)['id']+'/simulate',f['user'])
def cancel(f):return api('PUT','/orders-manager/consumer/orders/cancel',f['user'],json={'id':f['id'],'cancelReason':'第五章隔离验收'})

def cleanup():
    sql('DROP TRIGGER IF EXISTS `jzo2o-fulfillment`.`'+TRIGGER+'`')
    sql('DROP TRIGGER IF EXISTS `jzo2o-fulfillment`.`'+TRIGGER_INTENT+'`')
    for f in fixtures:
        ids=[x['order_id'] for x in sql('SELECT order_id FROM `jzo2o-fulfillment`.f_order_requests WHERE user_id=%s',(f['user'],))]
        for id in ids:
            sql('DELETE r FROM `jzo2o-trade`.f_trade_refund r JOIN `jzo2o-trade`.f_trading t ON r.trade_id=t.id WHERE t.order_id=%s',(id,))
            sql('DELETE FROM `jzo2o-trade`.f_trading WHERE order_id=%s',(id,))
            for table in ['f_dispatch_offers','f_dispatch_rounds','f_refund_tasks','f_refunds','f_payments','f_cancellations','f_consumed','f_fulfillment','f_faults','f_outbox','f_order_details','f_order_requests','f_coupon_usage','f_order_visibility']:
                sql('DELETE FROM `jzo2o-fulfillment`.'+table+' WHERE order_id=%s',(id,))
            for table in ['f_orders','f_orders_0','f_orders_1','f_orders_2']:
                sql('DELETE FROM `jzo2o-fulfillment`.'+table+' WHERE id=%s AND user_id=%s',(id,f['user']))
        sql('DELETE FROM `jzo2o-fulfillment`.f_address_book WHERE id=%s AND user_id=%s',(f['address'],f['user']))
        if f['activity']:
            for table,column in [('f_coupon_claim','activity_id'),('f_coupon_validity','activity_id'),('f_coupon_activity','id'),('f_activity_details','activity_id')]:
                sql('DELETE FROM `jzo2o-fulfillment`.'+table+' WHERE '+column+'=%s',(f['activity'],))
    import redis
    rc=redis.Redis(host=C['INFRA_HOST'],port=int(C.get('REDIS_PORT',6380)),password=C['REDIS_PASSWORD'],db=8)
    for f in fixtures:rc.delete('ORDERS:CREATE:LOCK:'+str(f['user'])+':'+str(SERVE))
    rc.close();report['fixtures_cleaned']=True

try:
    check('both_services_healthy',all(requests.get('http://127.0.0.1:'+str(port)+'/actuator/health',timeout=5).status_code==200 for port in [11520,11525]))
    check('payment_internal_endpoint_requires_service_credential',requests.get('http://127.0.0.1:11525/trade/inner/tradings/findTradResultByTradingOrderNo?tradingOrderNo='+str(uuid.uuid4()),timeout=5).status_code==403)
    services=sql('SELECT s.id FROM `jzo2o-foundations`.serve s JOIN `jzo2o-foundations`.serve_item i ON s.serve_item_id=i.id JOIN `jzo2o-foundations`.serve_type t ON i.serve_type_id=t.id JOIN `jzo2o-foundations`.region r ON s.region_id=r.id WHERE s.sale_status=2 AND i.active_status=2 AND t.active_status=2 AND r.active_status=2 AND s.price>1 LIMIT 1')
    SERVE=services[0]['id']
    first=new_order(coupon=True)
    check('booking_waits_for_payment',row(first)['status']=='PENDING_PAYMENT' and details(first)['pay_status']=='UNPAID')
    detail=payload(api('GET','/orders-manager/consumer/orders/'+first['id'],first['user']))
    check('payment_timer_uses_server_duration',0<detail['paymentRemainingSeconds']<=900)
    same=payload(api('POST','/orders-manager/consumer/orders/place',first['user'],json=first['body'],headers={'Idempotency-Key':first['key']}))
    check('request_retry_returns_same_order',same['id']==first['id'])
    repeated=api('POST','/orders-manager/consumer/orders/place',first['user'],json=first['body'],headers={'Idempotency-Key':first['key']+'-new'})
    check('new_key_cannot_bypass_30_second_guard',repeated[0]==409)
    check('unsupported_payment_channel_rejected',pay(first,'HACK')[0]==400)
    check('other_user_cannot_pay',api('PUT','/orders-manager/consumer/orders/pay/'+first['id'],first['user']+999,json={'tradingChannel':'WECHAT_PAY'})[0]==403)
    with futures.ThreadPoolExecutor(max_workers=8) as pool:responses=list(pool.map(lambda _:pay(first),range(8)))
    check('concurrent_payments_share_one_trade',all(ok(x) for x in responses) and len({payload(x)['tradingOrderNo'] for x in responses})==1)
    p=payment(first);remote_row=sql('SELECT * FROM `jzo2o-trade`.f_trading WHERE order_id=%s',(first['id'],))[0]
    check('authoritative_discounted_amount_sent_to_trade',p['amount_cents']==details(first)['payable_cents']==remote_row['amount_cents'] and details(first)['discount_cents']==100)
    check('native_contract_returns_labeled_simulation_and_qr',payload(responses[0])['mode']=='SIMULATOR' and payload(responses[0])['qrCode'].startswith('data:image/png;base64,'))
    pending=payload(result(first));check('unpaid_query_does_not_advance_order',pending['payStatus']==2 and row(first)['status']=='PENDING_PAYMENT' and not sql('SELECT id FROM `jzo2o-fulfillment`.f_outbox WHERE order_id=%s',(first['id'],)))
    switched=payload(pay(first,'ALI_PAY'));check('channel_switch_is_saved_on_both_sides',switched['tradingChannel']=='ALI_PAY' and payment(first)['channel']=='ALI_PAY')
    check('other_user_cannot_confirm',api('POST','/trade/consumer/tradings/'+p['id']+'/simulate',first['user']+999)[0]==403)
    with futures.ThreadPoolExecutor(max_workers=8) as pool:confirmed=list(pool.map(lambda _:simulate(first),range(20)))
    check('twenty_confirmations_are_idempotent',all(ok(x) for x in confirmed),requests=20)
    check('paid_order_reaches_fulfillment',wait(lambda:row(first)['status']=='READY'))
    counts=[sql('SELECT COUNT(*) AS n FROM `jzo2o-fulfillment`.'+table+' WHERE order_id=%s',(first['id'],))[0]['n'] for table in ['f_outbox','f_consumed','f_fulfillment']]
    check('one_event_one_receipt_one_fulfillment',counts==[1,1,1],counts=counts)
    check('coupon_used_only_after_payment',sql('SELECT status FROM `jzo2o-fulfillment`.f_coupon_usage WHERE order_id=%s',(first['id'],))[0]['status']=='USED')
    paid=payload(result(first));check('query_returns_transaction_and_channel',paid['payStatus']==4 and paid['transactionId'].startswith('simulator:') and paid['tradingChannel']=='ALI_PAY')
    check('paid_order_cannot_start_another_trade',pay(first)[0]==409)
    check('cancel_paid_order_requests_refund',ok(cancel(first)))
    check('remote_refund_and_local_state_complete',wait(lambda:row(first)['status']=='REFUNDED'))
    check('refund_is_unique_and_coupon_released',sql('SELECT COUNT(*) AS n FROM `jzo2o-trade`.f_trade_refund WHERE trade_id=%s',(p['id'],))[0]['n']==1 and sql('SELECT status FROM `jzo2o-fulfillment`.f_coupon_usage WHERE order_id=%s',(first['id'],))[0]['status']=='RELEASED')

    intent=new_order()
    sql('CREATE TRIGGER `jzo2o-fulfillment`.`'+TRIGGER_INTENT+'` BEFORE UPDATE ON `jzo2o-fulfillment`.f_payments FOR EACH ROW BEGIN IF NEW.order_id=\''+intent['id']+'\' THEN SIGNAL SQLSTATE \'45000\' SET MESSAGE_TEXT=\'chapter05 isolated intent projection failure\'; END IF; END')
    failed_intent=pay(intent)
    check('lost_create_response_preserves_payment_intent',failed_intent[0]>=500 and payment(intent)['status']=='PENDING' and payment(intent)['mode']=='REMOTE_PENDING')
    provider=sql('SELECT id FROM `jzo2o-trade`.f_trading WHERE order_id=%s',(intent['id'],))
    check('provider_trade_is_traceable_after_local_create_rollback',len(provider)==1 and provider[0]['id']==payment(intent)['id'])
    sql('DROP TRIGGER `jzo2o-fulfillment`.`'+TRIGGER_INTENT+'`')
    payload(result(intent))
    check('retry_reuses_provider_trade_after_create_rollback',payload(pay(intent))['tradingOrderNo']==provider[0]['id'])
    check('recovered_intent_can_be_closed',ok(cancel(intent)) and payment(intent)['status']=='CLOSED')

    rollback=new_order(coupon=True);payload(pay(rollback))
    sql('CREATE TRIGGER `jzo2o-fulfillment`.`'+TRIGGER+'` BEFORE INSERT ON `jzo2o-fulfillment`.f_outbox FOR EACH ROW BEGIN IF NEW.order_id=\''+rollback['id']+'\' THEN SIGNAL SQLSTATE \'45000\' SET MESSAGE_TEXT=\'chapter05 isolated transaction failure\'; END IF; END')
    broken=simulate(rollback)
    check('outbox_failure_does_not_report_payment_success',broken[0]>=500)
    check('local_payment_coupon_and_order_roll_back_together',payment(rollback)['status']=='PENDING' and details(rollback)['pay_status']=='UNPAID' and row(rollback)['status']=='PENDING_PAYMENT' and sql('SELECT status FROM `jzo2o-fulfillment`.f_coupon_usage WHERE order_id=%s',(rollback['id'],))[0]['status']=='RESERVED')
    check('provider_success_survives_local_rollback',sql('SELECT state FROM `jzo2o-trade`.f_trading WHERE order_id=%s',(rollback['id'],))[0]['state']==4)
    sql('DROP TRIGGER `jzo2o-fulfillment`.`'+TRIGGER+'`')
    recovered=payload(result(rollback));check('query_repairs_provider_order_gap',recovered['payStatus']==4 and wait(lambda:row(rollback)['status']=='READY'))

    for remote_state,expected in [(3,'CLOSED'),(5,'CANCELLED')]:
        f=new_order();payload(pay(f));remote('POST','/trade/inner/tradings/'+payment(f)['id']+'/simulate',json={'state':remote_state}).raise_for_status()
        terminal=payload(result(f));check('terminal_provider_state_'+str(remote_state),terminal['tradingState']==remote_state and row(f)['status']==expected and pay(f)[0]==409)

    f=new_order();payload(pay(f));check('unpaid_order_cancellation',ok(cancel(f)))
    check('closed_trade_rejects_late_confirmation',simulate(f)[0]==409 and payment(f)['status']=='CLOSED' and row(f)['status']=='CANCELLED')
    f=new_order();payload(pay(f));sql('UPDATE `jzo2o-fulfillment`.f_orders_'+str(f['user']%3)+' SET created_at=DATE_SUB(UTC_TIMESTAMP(),INTERVAL 16 MINUTE) WHERE id=%s',(f['id'],))
    check('expired_order_rejects_payment',pay(f)[0]==409)
    check('scheduler_closes_expired_trade',wait(lambda:row(f)['status']=='CANCELLED',45) and payment(f)['status']=='CLOSED')
    f=new_order();payload(pay(f));remote('POST','/trade/inner/tradings/'+payment(f)['id']+'/simulate',json={'state':4}).raise_for_status()
    check('scheduled_query_repairs_abandoned_browser',wait(lambda:details(f)['pay_status']=='PAID',20))

    for i in range(3):
        f=new_order();payload(pay(f))
        with futures.ThreadPoolExecutor(max_workers=2) as pool:
            calls=[pool.submit(simulate,f),pool.submit(cancel,f)];race=[x.result() for x in calls]
        check('payment_cancel_race_'+str(i),all(x[0] in (200,409) for x in race) and wait(lambda:row(f)['status'] in ['CANCELLED','REFUNDED']))
    report['passed']=True
finally:
    try:cleanup()
    finally:
        (ROOT/'.runtime/chapter05-live-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');DB.close()
