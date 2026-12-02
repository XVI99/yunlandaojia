"""Disposable gateway/DB checks for real order-service ownership. No merchant charge or fake payment."""
import base64
import concurrent.futures
import datetime as dt
import hashlib
import hmac
import json
import secrets
import socket
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql
import redis
import requests
import yaml
sys.stdout.reconfigure(encoding='utf8')
C=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf-8-sig'))
B=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
A=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in B['pageItems'] if x['dataId']=='shared-mysql.yaml')
DB=pymysql.connect(host=C['INFRA_HOST'],user=A['username'],password=str(A['password']),database='jzo2o-fulfillment',autocommit=True,cursorclass=pymysql.cursors.DictCursor)
RC=redis.Redis(host=C['INFRA_HOST'],port=int(C.get('REDIS_PORT',6380)),password=C['REDIS_PASSWORD'],db=8,decode_responses=True)
BASE=next((int(x.split('=',1)[1]) for x in sys.argv if x.startswith('--cleanup-base=')),8_900_000_000+secrets.randbelow(50_000_000))
TAG='orders-'+str(BASE)
users=[BASE+i for i in range(10)]
activities=[]
checks=[]
offline='--worker-stopped' in sys.argv
report={'passed':False,'checks':checks,'fixture_base':BASE,'worker_stopped':offline,'merchant_payment_executed':False}
trigger='owner_'+str(BASE)

def sql(query,args=()):
    with DB.cursor() as q:
        q.execute(query,args)
        return q.fetchall() if q.description else q.rowcount

def check(name,passed):
    checks.append({'name':name,'passed':bool(passed)})
    print(('PASS ' if passed else 'FAIL ')+name,flush=True)
    if not passed:raise AssertionError(name)

def token(user,role=1):
    def enc(value):return base64.urlsafe_b64encode(json.dumps(value,separators=(',',':')).encode()).rstrip(b'=').decode()
    text=enc({'alg':'HS256','typ':'JWT'})+'.'+enc({'user':{'id':user,'userType':role,'name':base64.b64encode(TAG.encode()).decode()},'exp':int(time.time())+3600})
    key=C['COURSE_OPERATION_JWT_KEY' if role==4 else 'COURSE_CUSTOMER_JWT_KEY']
    return text+'.'+base64.urlsafe_b64encode(hmac.new(key.encode(),text.encode(),hashlib.sha256).digest()).rstrip(b'=').decode()

def api(method,path,user=None,role=1,port=11500,**kwargs):
    headers=kwargs.pop('headers',{})
    headers['Authorization']=token(BASE if user is None else user,role)
    return requests.request(method,'http://127.0.0.1:'+str(port)+path,headers=headers,timeout=25,**kwargs)

def data(response):
    body=response.json()
    if response.status_code!=200 or body.get('code')!=200:
        raise AssertionError('Request rejected: status='+str(response.status_code)+', code='+str(body.get('code'))+', msg='+str(body.get('msg')))
    return body['data']

def order_rows(user):
    result=[]
    for i in range(3):result+=sql('SELECT * FROM `jzo2o-fulfillment`.f_orders_'+str(i)+' WHERE user_id=%s',(user,))
    return result

def order(id):
    rows=[]
    for i in range(3):rows+=sql('SELECT * FROM `jzo2o-fulfillment`.f_orders_'+str(i)+' WHERE id=%s',(id,))
    return rows[0]

def place(user,key,**changes):
    body={'serveId':str(service['id']),'addressBookId':str(user),'purNum':2,'serveStartTime':appointment}
    body.update(changes)
    headers={'Idempotency-Key':key} if key is not None else {}
    return api('POST','/orders-manager/consumer/orders/place',user,json=body,headers=headers)

def cancel(user,id):return data(api('PUT','/orders-manager/consumer/orders/cancel',user,json={'id':id,'cancelReason':TAG}))

def wait(fn,seconds=30):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        if fn():return True
        time.sleep(.2)
    return False

def cleanup():
    sql('DROP TRIGGER IF EXISTS `jzo2o-fulfillment`.`'+trigger+'`')
    ids=[row['id'] for u in users for row in order_rows(u)]
    for id in ids:
        sql('DELETE b FROM `jzo2o-fulfillment`.f_trade_bindings b JOIN `jzo2o-fulfillment`.f_payments p ON p.id=b.payment_id WHERE p.order_id=%s',(id,))
        for table in ['f_outbox','f_consumed','f_fulfillment','f_faults','f_payments','f_cancellations','f_order_visibility','f_refund_tasks','f_refunds','f_dispatch_offers','f_order_details']:
            sql('DELETE FROM `jzo2o-fulfillment`.'+table+' WHERE order_id=%s',(id,))
    for u in users:
        for i in range(3):sql('DELETE FROM `jzo2o-fulfillment`.f_orders_'+str(i)+' WHERE user_id=%s',(u,))
        sql('DELETE FROM `jzo2o-fulfillment`.f_order_requests WHERE user_id=%s',(u,))
        sql('DELETE FROM `jzo2o-fulfillment`.f_address_book WHERE user_id=%s',(u,))
        sql('DELETE FROM `jzo2o-customer`.address_book WHERE user_id=%s',(u,))
        sql('DELETE FROM `jzo2o-customer`.common_user WHERE id=%s AND nickname=%s',(u,TAG))
        RC.delete('ORDERS:CREATE:LOCK:'+str(u)+':'+str(service['id']))
    for a in activities:
        sql('DELETE b FROM `jzo2o-market`.coupon_use_back b JOIN `jzo2o-market`.coupon c ON c.id=b.coupon_id WHERE c.activity_id=%s',(a,))
        for table in ['coupon_reservation','coupon_claim_receipt','coupon_write_off','coupon']:
            sql('DELETE FROM `jzo2o-market`.'+table+' WHERE activity_id=%s',(a,))
        sql('DELETE FROM `jzo2o-market`.activity WHERE id=%s AND name=%s',(a,TAG))
        keys=list(RC.scan_iter('course:coupon:{'+a+'}:*'))
        if keys:RC.delete(*keys)
        RC.srem('course:coupon:active',a)
    report['fixtures_cleaned']=True

service=sql('SELECT s.id,s.price FROM `jzo2o-foundations`.serve s '
            'JOIN `jzo2o-foundations`.region r ON r.id=s.region_id '
            'JOIN `jzo2o-foundations`.serve_item i ON i.id=s.serve_item_id '
            'JOIN `jzo2o-foundations`.serve_type t ON t.id=i.serve_type_id '
            'WHERE s.sale_status=2 AND r.active_status=2 AND i.active_status=2 AND t.active_status=2 AND s.price>1 LIMIT 1')[0]
appointment=(dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))+dt.timedelta(days=3)).strftime('%Y-%m-%d %H:%M:%S')
before_trade=sql('SELECT COUNT(*) n FROM `jzo2o-trade`.trading')[0]['n']
if any(x.startswith('--cleanup-base=') for x in sys.argv):
    activities.extend(str(row['id']) for row in sql('SELECT id FROM `jzo2o-market`.activity WHERE name=%s',(TAG,)))
    cleanup()
    DB.close()
    print('Cleaned fixtures for '+TAG)
    raise SystemExit(0)
try:
    for u in users:
        sql("INSERT INTO `jzo2o-customer`.common_user(id,nickname,phone,status,is_deleted) VALUES(%s,%s,'13000000000',1,0)",(u,TAG))
        sql("INSERT INTO `jzo2o-fulfillment`.f_address_book(id,user_id,name,phone,address,lon,lat) VALUES(%s,%s,%s,'13000000000','fixture',113.6,34.7)",(u,u,TAG))
    if offline:
        with socket.socket() as sock:check('worker application stopped during placement verification',sock.connect_ex(('127.0.0.1',11520))!=0)
    r=place(BASE,TAG,userId=BASE+1,price=.01,totalAmount=.01,waitForPayment=False)
    id=data(r)['id']
    check('gateway reaches actual order-manager process',r.headers.get('X-Orders-Application')=='jzo2o-orders-manager')
    row=order(id)
    check('server owns actor price and pending-payment state',row['user_id']==BASE and row['status']=='PENDING_PAYMENT' and row['total_cents']==int(service['price']*200))
    check('unpaid order does not publish fulfillment event',not sql('SELECT id FROM `jzo2o-fulfillment`.f_outbox WHERE order_id=%s',(id,)))
    check('same request key returns same order',data(place(BASE,TAG))['id']==id and len(order_rows(BASE))==1)
    check('reused key with changed request rejected',place(BASE,TAG,purNum=3).status_code==409)
    check('consumer detail reads the same order',data(api('GET','/orders-manager/consumer/orders/'+id))['id']==id)
    check('other user cannot read order',api('GET','/orders-manager/consumer/orders/'+id,BASE+1).status_code==403)
    check('other user cannot cancel order',api('PUT','/orders-manager/consumer/orders/cancel',BASE+1,json={'id':id}).status_code==403)
    check('operator can query aggregate',data(api('GET','/orders-manager/operation/orders/aggregation/'+id,role=4))['orderInfo']['id']==id)
    check('provider cannot enter consumer placement',api('POST','/orders-manager/consumer/orders/place',role=2,json={}).status_code==403)
    check('direct manager request still requires authentication',requests.get('http://127.0.0.1:11504/orders-manager/consumer/orders/'+id,timeout=10).status_code==403)
    check('invalid quantity rejected',place(BASE+1,TAG+'bad',purNum=0).status_code==400)
    check('foreign address rejected',place(BASE+1,TAG+'addr',addressBookId=BASE).status_code==409)
    check('missing required appointment rejected',place(BASE+1,TAG+'time',serveStartTime=None).status_code==400)
    check('unavailable service rejected',place(BASE+1,TAG+'missing',serveId=9223372036854775000).status_code==404)
    u=BASE+1
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        answers=list(pool.map(lambda _:place(u,TAG+'concurrent'),range(20)))
    accepted=[data(r)['id'] for r in answers if r.status_code==200]
    check('twenty concurrent submissions create exactly one order',len(order_rows(u))==1 and len(set(accepted))==1 and all(r.status_code in (200,409) for r in answers))
    check('fallback fingerprint deduplicates repeated input',data(place(BASE+2,None))['id']==data(place(BASE+2,None))['id'] and len(order_rows(BASE+2))==1)
    # Force the customer's real address-book fallback, rather than only testing extension addresses.
    sql('DELETE FROM `jzo2o-fulfillment`.f_address_book WHERE user_id=%s',(BASE+3,))
    sql("INSERT INTO `jzo2o-customer`.address_book(id,user_id,name,phone,province,city,county,address,lon,lat,is_default,is_deleted) VALUES(%s,%s,%s,'13000000000','河南省','郑州市','金水区','fixture',113.6,34.7,0,0)",(BASE+3,BASE+3,TAG))
    customer_id=data(place(BASE+3,TAG+'customer'))['id']
    check('imported customer address book accepted with ownership check',order(customer_id)['user_id']==BASE+3)
    # No merchant has been configured: test a rejected intent, never fake a paid result.
    payment=api('PUT','/orders-manager/consumer/orders/pay/'+id,json={'tradingChannel':'WECHAT_PAY'})
    check('unconfigured payment cannot report success',payment.status_code==503 and order(id)['status']=='PENDING_PAYMENT')
    check('payment result remains unpaid',data(api('GET','/orders-manager/consumer/orders/pay/'+id+'/result'))['payStatus']==2)
    cancel(BASE,id)
    check('pending-payment cancellation executes in manager',order(id)['status']=='CANCELLED')
    check('cancelled order can be hidden',data(api('PUT','/orders-manager/consumer/orders/hide/'+id))['hidden'])
    # A real course activity/coupon tests Feign write-off and Seata rollback.
    now=sql('SELECT NOW() n')[0]['n']
    form={'name':TAG,'type':1,'amountCondition':0,'discountAmount':1,'validityDays':7,'totalNum':3,
          'distributeStartTime':(now-dt.timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S'),
          'distributeEndTime':(now+dt.timedelta(days=1)).strftime('%Y-%m-%d %H:%M:%S')}
    data(api('POST','/market/operation/activity/save',role=4,json=form))
    aid=str(sql('SELECT id FROM `jzo2o-market`.activity WHERE name=%s',(TAG,))[0]['id']);activities.append(aid)
    for u in [BASE+4,BASE+5]:
        data(api('POST','/market/consumer/coupon/seize',u,json={'id':aid}))
        check('market asynchronously creates coupon '+str(u-BASE),wait(lambda:bool(sql('SELECT id FROM `jzo2o-market`.coupon WHERE user_id=%s AND activity_id=%s',(u,aid)))))
    coupon=sql('SELECT * FROM `jzo2o-market`.coupon WHERE user_id=%s AND activity_id=%s',(BASE+4,aid))[0]
    choices=data(api('GET','/orders-manager/consumer/orders/getAvailableCoupons',BASE+4,params={'serveId':service['id'],'purNum':2,'totalAmount':'.01'}))
    check('available coupons calculated using server price',any(str(x['id'])==str(coupon['id']) for x in choices['list']))
    cid=data(place(BASE+4,TAG+'coupon',couponId=str(coupon['id'])))['id']
    detail=sql('SELECT * FROM `jzo2o-fulfillment`.f_order_details WHERE order_id=%s',(cid,))[0]
    check('coupon written off with authoritative order amount',detail['discount_cents']==100 and detail['payable_cents']==int(service['price']*200)-100 and sql('SELECT status FROM `jzo2o-market`.coupon WHERE id=%s',(coupon['id'],))[0]['status']==2)
    check('occupied coupon cannot back a second order',place(BASE+4,TAG+'duplicate-coupon',couponId=str(coupon['id'])).status_code==409)
    cancel(BASE+4,cid)
    check('cancellation returns course coupon',sql('SELECT status,orders_id,use_time FROM `jzo2o-market`.coupon WHERE id=%s',(coupon['id'],))[0]=={'status':1,'orders_id':None,'use_time':None})
    rollback_coupon=sql('SELECT id FROM `jzo2o-market`.coupon WHERE user_id=%s AND activity_id=%s',(BASE+5,aid))[0]['id']
    sql("CREATE TRIGGER `jzo2o-fulfillment`.`"+trigger+"` BEFORE INSERT ON `jzo2o-fulfillment`.f_order_details FOR EACH ROW BEGIN IF JSON_UNQUOTE(JSON_EXTRACT(NEW.address_json,'$.id'))='"+str(BASE+5)+"' THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='isolated order rollback check'; END IF; END")
    failed=place(BASE+5,TAG+'rollback',couponId=str(rollback_coupon))
    check('failed transaction leaves neither order nor request receipt',failed.status_code==500 and not order_rows(BASE+5) and not sql('SELECT order_id FROM `jzo2o-fulfillment`.f_order_requests WHERE user_id=%s',(BASE+5,)))
    check('failed transaction rolls back coupon reservation',not sql('SELECT coupon_id FROM `jzo2o-market`.coupon_reservation WHERE coupon_id=%s',(rollback_coupon,)))
    sql('DROP TRIGGER `jzo2o-fulfillment`.`'+trigger+'`')
    retried=data(place(BASE+5,TAG+'rollback',couponId=str(rollback_coupon)))['id']
    check('failed submission releases lock so request can retry',order(retried)['status']=='PENDING_PAYMENT')
    cancel(BASE+5,retried)
    if not offline:
        old=api('POST','/orders-manager/consumer/orders/place',port=11520,json={})
        check('worker no longer serves public placement',old.status_code==404)
        evidence=requests.get('http://127.0.0.1:11520/internal/orders/'+customer_id+'/evidence',headers={'Authorization':'Bearer '+C['FULFILLMENT_DIAGNOSTIC_KEY']},timeout=20)
        check('AI evidence can read orders created by manager',evidence.status_code==200 and evidence.json()['order']['id']==customer_id)
        # A protected no-payment experiment exercises the existing Outbox/consumer
        # path. It is not a client payment bypass or a merchant payment test.
        response=requests.post('http://127.0.0.1:11520/api/orders',headers={'Authorization':'Bearer '+C['FULFILLMENT_CLIENT_KEY']},
            json={'userId':BASE+9,'serveId':service['id'],'requestKey':TAG+'experiment','appointmentAt':(dt.datetime.now(dt.timezone.utc)+dt.timedelta(days=3)).isoformat()},timeout=20)
        experiment=response.json()['id']
        check('protected integration order still reaches READY',response.status_code==200 and wait(lambda:order(experiment)['status']=='READY'))
        check('outbox consumer keeps one receipt and fulfillment',len(sql('SELECT event_id FROM `jzo2o-fulfillment`.f_consumed WHERE order_id=%s',(experiment,)))==1 and len(sql('SELECT order_id FROM `jzo2o-fulfillment`.f_fulfillment WHERE order_id=%s',(experiment,)))==1)
    check('merchant transaction rows unchanged',sql('SELECT COUNT(*) n FROM `jzo2o-trade`.trading')[0]['n']==before_trade)
    report['passed']=True
finally:
    try:cleanup()
    finally:
        name='orders-manager-offline-results.json' if offline else 'orders-manager-live-results.json'
        (ROOT/'.runtime'/name).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        DB.close()
