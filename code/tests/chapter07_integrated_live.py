"""Gateway-to-course-marketing acceptance, isolated fixtures and simulator payments only."""
import base64, concurrent.futures, datetime as dt, hashlib, hmac, json, secrets, sys, threading, time, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql, redis, requests, yaml
sys.stdout.reconfigure(encoding='utf8')
C=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf8'))
assert C.get('PAYMENT_MODE')=='SIMULATOR'
B=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
A=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in B['pageItems'] if x['dataId']=='shared-mysql.yaml')
DB=pymysql.connect(host=C['INFRA_HOST'],user=A['username'],password=str(A['password']),database='jzo2o-fulfillment',autocommit=True,cursorclass=pymysql.cursors.DictCursor)
RC=redis.Redis(host=C['INFRA_HOST'],port=int(C.get('REDIS_PORT',6380)),password=C['REDIS_PASSWORD'],db=8,decode_responses=True)
BASE=8_700_000_000+secrets.randbelow(90_000_000)
TAG='页面接入'+str(BASE)[-7:]
TRIGGER='market_order_'+str(BASE)
SYNC_TRIGGER='market_sync_'+str(BASE)
activities=[]; users=[]; results=[]; sql_lock=threading.Lock()
report={'fixture_base':BASE,'checks':results,'mode':'SIMULATOR','passed':False,'activities':activities,'users':users}
def sql(query,args=()):
    with sql_lock,DB.cursor() as q:
        q.execute(query,args);return q.fetchall() if q.description else q.rowcount
def check(name,good):
    results.append({'name':name,'passed':bool(good)});print(('PASS ' if good else 'FAIL ')+name,flush=True)
    if not good:raise AssertionError(name)
def jwt(user,role=1):
    enc=lambda x:base64.urlsafe_b64encode(json.dumps(x,separators=(',',':')).encode()).rstrip(b'=').decode()
    body=enc({'alg':'HS256','typ':'JWT'})+'.'+enc({'user':{'id':user,'userType':role,'name':base64.b64encode(TAG.encode()).decode()},'exp':int(time.time())+7200})
    key=C['COURSE_OPERATION_JWT_KEY' if role==4 else 'COURSE_CUSTOMER_JWT_KEY']
    return body+'.'+base64.urlsafe_b64encode(hmac.new(key.encode(),body.encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
def api(method,path,user=None,role=1,**kwargs):
    headers=kwargs.pop('headers',{})
    if user is not None:headers['Authorization']=jwt(user,role)
    r=requests.request(method,'http://127.0.0.1:11500'+path,headers=headers,timeout=30,**kwargs)
    try:data=r.json()
    except ValueError:data={}
    return r.status_code,data
def ok(r):return r[0]==200 and r[1].get('code')==200
def data(r):
    if not ok(r):raise AssertionError('Request failed: '+str(r))
    return r[1]['data']
def wait(fn,seconds=35):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        if fn():return True
        time.sleep(.25)
    return False
def create(suffix,**extra):
    now=sql('SELECT NOW() AS n')[0]['n']
    form={'name':TAG+suffix,'type':1,'amountCondition':0,'discountAmount':1,'totalNum':10,'validityDays':7,
          'distributeStartTime':(now-dt.timedelta(minutes=1)).strftime('%Y-%m-%d %H:%M:%S'),
          'distributeEndTime':(now+dt.timedelta(days=1)).strftime('%Y-%m-%d %H:%M:%S')}
    form.update(extra)
    data(api('POST','/market/operation/activity/save',BASE,4,json=form))
    aid=str(sql('SELECT id FROM `jzo2o-market`.activity WHERE name=%s',(form['name'],))[0]['id'])
    activities.append(aid);return aid,form
def new_user():
    u=BASE+100+len(users);users.append(u)
    sql("INSERT INTO `jzo2o-customer`.common_user(id,nickname,phone,status,is_deleted) VALUES(%s,%s,'13000000000',1,0)",(u,TAG))
    sql("INSERT INTO `jzo2o-fulfillment`.f_address_book(id,user_id,name,phone,province,city,county,address,lon,lat) VALUES(%s,%s,'接入验收','13000000000','测试省','测试市','测试区','隔离验收地址',116.4,39.9)",(u*100,u))
    return u
def claim(a,u):return api('POST','/market/consumer/coupon/seize',u,json={'id':a})
def coupon(a,u):
    rows=sql('SELECT * FROM `jzo2o-market`.coupon WHERE activity_id=%s AND user_id=%s',(a,u))
    return rows[0] if rows else None
def claimed(a,u):
    data(claim(a,u));assert wait(lambda:coupon(a,u)),'claim did not persist'
    return str(coupon(a,u)['id'])
def booking(u,cid,serve=None,key=None):
    body={'serveId':str(serve or SERVE),'addressBookId':str(u*100),'purNum':1,'couponId':cid,
          'serveStartTime':(dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))+dt.timedelta(days=2)).strftime('%Y-%m-%d %H:%M:%S')}
    return api('POST','/orders-manager/consumer/orders/place',u,json=body,headers={'Idempotency-Key':key or str(uuid.uuid4())})
def unlock(u,serve=None):RC.delete('ORDERS:CREATE:LOCK:'+str(u)+':'+str(serve or SERVE))
def cancel(oid,u):return api('PUT','/orders-manager/consumer/orders/cancel',u,json={'id':oid,'cancelReason':TAG})
def reservation(cid):
    rows=sql('SELECT * FROM `jzo2o-market`.coupon_reservation WHERE coupon_id=%s',(cid,))
    return rows[0] if rows else None
def pay(oid,u):
    p=data(api('PUT','/orders-manager/consumer/orders/pay/'+oid,u,json={'tradingChannel':'WECHAT_PAY'}))
    assert p['mode']=='SIMULATOR'
    return api('POST','/trade/consumer/tradings/'+p['tradingOrderNo']+'/simulate',u)
def revoke(a):return api('POST','/market/operation/activity/revoke/'+a,BASE,4)
def cleanup():
    for trigger,schema in [(TRIGGER,'jzo2o-fulfillment'),(SYNC_TRIGGER,'jzo2o-market')]:
        sql('DROP TRIGGER IF EXISTS `'+schema+'`.`'+trigger+'`')
    for a in activities:
        sql('DELETE b FROM `jzo2o-market`.coupon_use_back b JOIN `jzo2o-market`.coupon c ON b.coupon_id=c.id WHERE c.activity_id=%s',(a,))
        for table in ['coupon_claim_receipt','coupon_reservation','coupon_write_off','coupon']:
            sql('DELETE FROM `jzo2o-market`.'+table+' WHERE activity_id=%s',(a,))
        sql('DELETE FROM `jzo2o-market`.activity WHERE id=%s AND name LIKE %s',(a,TAG+'%'))
        keys=list(RC.scan_iter('course:coupon:{'+a+'}:*'))
        if keys:RC.delete(*keys)
        RC.srem('course:coupon:active',a)
    for u in users:
        ids=[r['order_id'] for r in sql('SELECT order_id FROM `jzo2o-fulfillment`.f_order_requests WHERE user_id=%s',(u,))]
        for oid in ids:
            sql('DELETE r FROM `jzo2o-trade`.f_trade_refund r JOIN `jzo2o-trade`.f_trading t ON t.id=r.trade_id WHERE t.order_id=%s',(oid,))
            sql('DELETE FROM `jzo2o-trade`.f_trading WHERE order_id=%s',(oid,))
            for table in ['f_dispatch_offers','f_dispatch_rounds','f_refund_tasks','f_refunds','f_payments','f_cancellations','f_consumed','f_fulfillment','f_faults','f_outbox','f_order_details','f_order_requests','f_coupon_usage','f_order_visibility']:
                sql('DELETE FROM `jzo2o-fulfillment`.'+table+' WHERE order_id=%s',(oid,))
            for table in ['f_orders','f_orders_0','f_orders_1','f_orders_2']:
                sql('DELETE FROM `jzo2o-fulfillment`.'+table+' WHERE id=%s AND user_id=%s',(oid,u))
        sql('DELETE FROM `jzo2o-fulfillment`.f_address_book WHERE user_id=%s AND id=%s',(u,u*100))
        sql('DELETE FROM `jzo2o-customer`.common_user WHERE id=%s AND nickname=%s',(u,TAG))
        for service in services:unlock(u,service['id'])
    report['fixtures_cleaned']=True

try:
    services=sql('SELECT s.id,s.price FROM `jzo2o-foundations`.serve s JOIN `jzo2o-foundations`.serve_item i ON i.id=s.serve_item_id JOIN `jzo2o-foundations`.serve_type t ON t.id=i.serve_type_id JOIN `jzo2o-foundations`.region r ON r.id=s.region_id WHERE s.sale_status=2 AND i.active_status=2 AND t.active_status=2 AND r.active_status=2 AND s.price>1 LIMIT 2')
    SERVE=services[0]['id']
    check('unauthenticated management rejected',not ok(api('GET','/market/operation/activity/page')))
    check('consumer cannot manage activities',not ok(api('GET','/market/operation/activity/page',BASE,1)))
    a,form=create('链路')
    check('gateway management writes canonical course table',len(sql('SELECT id FROM `jzo2o-market`.activity WHERE id=%s',(a,)))==1 and not sql('SELECT a.activity_id FROM `jzo2o-fulfillment`.f_activity_details a WHERE name=%s',(form['name'],)))
    detail=data(api('GET','/market/operation/activity/'+a,BASE,4))
    check('activity long identifier remains string',detail['id']==a)
    current=data(api('GET','/market/consumer/activity/list',BASE,params={'tabType':1}))
    check('new activity visible to consumer',any(r['id']==a for r in current))
    u=new_user();cid=claimed(a,u)
    check('claim stores real course coupon',coupon(a,u)['status']==1 and coupon(a,u)['activity_id']==int(a))
    check('duplicate claim rejected',not ok(claim(a,u)))
    check('stock deducted once',sql('SELECT stock_num FROM `jzo2o-market`.activity WHERE id=%s',(a,))[0]['stock_num']==9)
    mine=data(api('GET','/market/consumer/coupon/my',u,params={'status':1}))
    check('my coupons uses coupon ID rather than activity ID',any(x['id']==cid and x['activityId']==a for x in mine))
    check('coupon expiry clock preserved',next(x['validityTime'] for x in mine if x['id']==cid)==coupon(a,u)['validity_time'].strftime('%Y-%m-%d %H:%M:%S'))
    available=data(api('GET','/orders-manager/consumer/orders/getAvailableCoupons',u,params={'totalAmount':str(services[0]['price'])}))
    check('order form sees course coupon',any(x['id']==cid for x in available['list']))
    other=new_user();check('coupon ownership enforced',not ok(booking(other,cid)))
    oid=data(booking(u,cid))['id']
    check('booking reserves rather than writes off',reservation(cid)['status']=='RESERVED' and coupon(a,u)['status']==1 and not sql('SELECT id FROM `jzo2o-market`.coupon_write_off WHERE coupon_id=%s',(cid,)))
    detail=data(api('GET','/orders-manager/consumer/orders/'+oid,u))
    check('order pricing applies course discount',float(detail['discountAmount'])==1)
    unlock(u)
    check('coupon cannot be reserved twice',not ok(booking(u,cid)))
    check('reserved coupon absent from usable list',not any(x['id']==cid for x in data(api('GET','/orders-manager/consumer/orders/getAvailableCoupons',u,params={'totalAmount':str(services[0]['price'])}))['list']))
    check('unpaid cancellation succeeds',ok(cancel(oid,u)))
    check('unpaid cancellation releases coupon',reservation(cid)['status']=='RELEASED' and coupon(a,u)['status']==1)
    # Fail after the reservation insert/update. The course row must roll back with the order.
    unlock(u);shard=u%3
    sql("CREATE TRIGGER `jzo2o-fulfillment`.`"+TRIGGER+"` BEFORE INSERT ON `jzo2o-fulfillment`.f_orders_"+str(shard)+" FOR EACH ROW BEGIN IF NEW.user_id="+str(u)+" THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='isolated course transaction rollback'; END IF; END")
    check('forced order write failure rejected',not ok(booking(u,cid)))
    check('course reservation rolls back with failed order',reservation(cid)['status']=='RELEASED' and reservation(cid)['order_id']==oid)
    sql('DROP TRIGGER `jzo2o-fulfillment`.`'+TRIGGER+'`')
    unlock(u);paid=data(booking(u,cid))['id'];check('simulated payment succeeds',ok(pay(paid,u)))
    check('payment writes off canonical coupon once',coupon(a,u)['status']==2 and reservation(cid)['status']=='USED' and len(sql('SELECT id FROM `jzo2o-market`.coupon_write_off WHERE coupon_id=%s AND orders_id=%s',(cid,paid)))==1)
    check('payment repeat is idempotent',data(api('GET','/orders-manager/consumer/orders/pay/'+paid+'/result',u))['payStatus']==4 and len(sql('SELECT id FROM `jzo2o-market`.coupon_write_off WHERE coupon_id=%s',(cid,)))==1)
    check('management statistics read actual consumer coupon',data(api('GET','/market/operation/activity/'+a,BASE,4))['writeOffNum']==1)
    check('paid cancellation accepted',ok(cancel(paid,u)))
    check('refund returns coupon after success',wait(lambda:reservation(cid)['status']=='RELEASED') and coupon(a,u)['status']==1 and len(sql('SELECT id FROM `jzo2o-market`.coupon_use_back WHERE coupon_id=%s',(cid,)))==1 and not sql('SELECT id FROM `jzo2o-market`.coupon_write_off WHERE coupon_id=%s',(cid,)))
    # Accepted order prices survive later revocation, but returned coupons do not revive.
    unlock(u);revoked_order=data(booking(u,cid))['id'];data(revoke(a))
    check('revoked activity refuses new claims',not ok(claim(a,new_user())))
    check('accepted price snapshot can still pay',ok(pay(revoked_order,u)) and coupon(a,u)['status']==2)
    data(cancel(revoked_order,u));check('refund cannot revive revoked coupon',wait(lambda:reservation(cid)['status']=='RELEASED') and coupon(a,u)['status']==4)
    limited,_=create('并发',totalNum=3);claimants=[new_user() for _ in range(12)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:answers=list(pool.map(lambda v:claim(limited,v),claimants))
    check('concurrent stock admission accepts exactly three',sum(ok(x) for x in answers)==3)
    check('concurrent claims persist without overissue',wait(lambda:len(sql('SELECT id FROM `jzo2o-market`.coupon WHERE activity_id=%s',(limited,)))==3) and sql('SELECT stock_num FROM `jzo2o-market`.activity WHERE id=%s',(limited,))[0]['stock_num']==0)
    # One user's parallel requests must not produce duplicate receipts/coupons.
    repeat,_=create('限领');ru=new_user()
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:answers=list(pool.map(lambda _:claim(repeat,ru),range(8)))
    check('concurrent requests of one user admitted once',sum(ok(x) for x in answers)==1 and wait(lambda:coupon(repeat,ru)))
    check('one user has one stored coupon',len(sql('SELECT id FROM `jzo2o-market`.coupon WHERE activity_id=%s AND user_id=%s',(repeat,ru)))==1)
    unlimited,_=create('不限量',type=2,discountAmount=None,discountRate=8,totalNum=0)
    du=new_user();dcid=claimed(unlimited,du);doid=data(booking(du,dcid))['id']
    check('8折 stored as 80 and applied to order',coupon(unlimited,du)['discount_rate']==80 and sql('SELECT discount_cents FROM `jzo2o-fulfillment`.f_order_details WHERE order_id=%s',(doid,))[0]['discount_cents']==int(services[0]['price']*100)-(int(services[0]['price']*100)*80+50)//100)
    check('unlimited stock remains unlimited',RC.get('course:coupon:{'+unlimited+'}:stock')=='-1')
    data(cancel(doid,du))
    # A persistent insert failure is recoverable through the authenticated internal retry API.
    failure,_=create('补偿');fu=new_user()
    sql("CREATE TRIGGER `jzo2o-market`.`"+SYNC_TRIGGER+"` BEFORE INSERT ON `jzo2o-market`.coupon FOR EACH ROW BEGIN IF NEW.activity_id="+failure+" THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='isolated coupon persistence failure'; END IF; END")
    check('failed persistence still starts with accepted receipt',ok(claim(failure,fu)))
    check('five failed attempts retained for recovery',wait(lambda:RC.hexists('course:coupon:{'+failure+'}:dead',str(fu)),40) and coupon(failure,fu) is None)
    sql('DROP TRIGGER `jzo2o-market`.`'+SYNC_TRIGGER+'`')
    r=requests.post('http://127.0.0.1:11520/internal/coupons/'+failure+'/retry',params={'userId':fu},headers={'Authorization':'Bearer '+C['FULFILLMENT_ADMIN_KEY']},timeout=15)
    check('authorized retry restores pending claim',r.status_code==200 and wait(lambda:coupon(failure,fu)))
    check('recovery deducts inventory once',sql('SELECT stock_num FROM `jzo2o-market`.activity WHERE id=%s',(failure,))[0]['stock_num']==9 and not RC.hexists('course:coupon:{'+failure+'}:pending',str(fu)))
    report['passed']=True
finally:
    try:cleanup()
    finally:
        (ROOT/'.runtime/chapter07-integrated-live-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        RC.close();DB.close()
