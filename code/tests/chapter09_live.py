"""Chapter 9 through real gateway/Feign/Seata/MySQL; unpaid, disposable orders only."""
import base64, concurrent.futures, datetime as dt, hashlib, hmac, json, secrets, sys, time
from decimal import Decimal
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql, redis, requests, yaml
sys.stdout.reconfigure(encoding='utf8')
C=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf-8-sig'))
B=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf-8-sig'))
A=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in B['pageItems'] if x['dataId']=='shared-mysql.yaml')
DB=pymysql.connect(host=C['INFRA_HOST'],user=A['username'],password=str(A['password']),autocommit=True,cursorclass=pymysql.cursors.DictCursor)
RC=redis.Redis(host=C['INFRA_HOST'],port=int(C.get('REDIS_PORT',6380)),password=C['REDIS_PASSWORD'],db=8,decode_responses=True)
BASE=9_100_000_000+secrets.randbelow(40_000_000);TAG='核销验收'+str(BASE)
users=[];activities=[];coupons=[];checks=[];triggers=[]
probe='chapter09_probe_'+str(BASE)
report={'fixture_base':BASE,'checks':checks,'passed':False}

def sql(s,args=()):
    with DB.cursor() as q:
        q.execute(s,args);return list(q.fetchall()) if q.description else q.rowcount
def check(name,good):
    checks.append({'name':name,'passed':bool(good)});print(('PASS ' if good else 'FAIL ')+name,flush=True)
    if not good:raise AssertionError(name)
def jwt(u,role=1):
    enc=lambda x:base64.urlsafe_b64encode(json.dumps(x,separators=(',',':')).encode()).rstrip(b'=').decode()
    s=enc({'alg':'HS256','typ':'JWT'})+'.'+enc({'user':{'id':u,'userType':role,'name':base64.b64encode(TAG.encode()).decode()},'exp':int(time.time())+7200})
    k=C['COURSE_OPERATION_JWT_KEY' if role==4 else 'COURSE_CUSTOMER_JWT_KEY']
    return s+'.'+base64.urlsafe_b64encode(hmac.new(k.encode(),s.encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
def api(method,path,u=None,role=1,port=11500,**kw):
    headers=kw.pop('headers',{})
    if u is not None:headers['Authorization']=jwt(u,role)
    return requests.request(method,'http://127.0.0.1:'+str(port)+path,headers=headers,timeout=45,**kw)
def ok(r):
    try:return r.status_code==200 and r.json().get('code')==200
    except ValueError:return False
def data(r):
    if not ok(r):
        try:msg=r.json().get('msg')
        except ValueError:msg='non-JSON response'
        raise AssertionError('Request failed: HTTP '+str(r.status_code)+' '+str(msg))
    return r.json().get('data')
def wait(fn,seconds=30):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        if fn():return True
        time.sleep(.2)
    return False
def user():
    u=BASE+len(users);users.append(u)
    sql("INSERT INTO `jzo2o-customer`.common_user(id,nickname,phone,status,is_deleted) VALUES(%s,%s,'13000000000',1,0)",(u,TAG))
    sql("INSERT INTO `jzo2o-fulfillment`.f_address_book(id,user_id,name,phone,address,lon,lat) VALUES(%s,%s,%s,'13000000000','fixture',113.6,34.7)",(u,u,TAG))
    return u
def activity(label,**changes):
    now=sql('SELECT NOW() n')[0]['n']
    form={'name':TAG+label,'type':1,'amountCondition':0,'discountAmount':1,'validityDays':7,'totalNum':100,
          'distributeStartTime':(now-dt.timedelta(minutes=2)).strftime('%Y-%m-%d %H:%M:%S'),
          'distributeEndTime':(now+dt.timedelta(days=1)).strftime('%Y-%m-%d %H:%M:%S')}
    form.update(changes)
    data(api('POST','/market/operation/activity/save',BASE,role=4,json=form))
    aid=str(sql('SELECT id FROM `jzo2o-market`.activity WHERE name=%s',(form['name'],))[0]['id']);activities.append(aid)
    return aid
def claim(a,u):
    data(api('POST','/market/consumer/coupon/seize',u,json={'id':a}))
    assert wait(lambda:bool(sql('SELECT id FROM `jzo2o-market`.coupon WHERE activity_id=%s AND user_id=%s',(a,u))))
    cid=str(sql('SELECT id FROM `jzo2o-market`.coupon WHERE activity_id=%s AND user_id=%s',(a,u))[0]['id']);coupons.append(cid)
    return cid
def coupon(c):return sql('SELECT * FROM `jzo2o-market`.coupon WHERE id=%s',(c,))[0]
def mine(u,status=1,last=None,**kw):
    p={'status':status}
    if last is not None:p['lastId']=last
    p.update(kw)
    return api('GET','/market/consumer/coupon/my',u,params=p)
def available(u,quantity=2,**kw):
    p={'serveId':str(service['id']),'purNum':quantity};p.update(kw)
    return data(api('GET','/orders-manager/consumer/orders/getAvailableCoupons',u,params=p))['list']
def place(u,c,key=None,**kw):
    body={'serveId':str(service['id']),'addressBookId':str(u),'purNum':2,'serveStartTime':appointment,'couponId':c};body.update(kw)
    request_key=hashlib.sha256((key or TAG+secrets.token_hex(4)).encode()).hexdigest()
    return api('POST','/orders-manager/consumer/orders/place',u,json=body,headers={'Idempotency-Key':request_key})
def cancel(u,o):return api('PUT','/orders-manager/consumer/orders/cancel',u,json={'id':o,'cancelReason':TAG})
def orders(u):
    return sum([sql('SELECT * FROM `jzo2o-fulfillment`.f_orders_'+str(i)+' WHERE user_id=%s',(u,)) for i in range(3)],[])
def receipt(o):return sql('SELECT * FROM `jzo2o-market`.coupon_write_off WHERE orders_id=%s',(o,))
def backs(c):return sql('SELECT * FROM `jzo2o-market`.coupon_use_back WHERE coupon_id=%s',(c,))
def trigger(schema,table,timing,condition,observe=''):
    name='chapter09_'+str(BASE)+'_'+str(len(triggers));triggers.append((schema,name))
    sql('CREATE TRIGGER `'+schema+'`.`'+name+'` '+timing+' ON `'+schema+'`.`'+table+"` FOR EACH ROW BEGIN IF "+condition+' THEN '+observe+" SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='chapter09 isolated rollback'; END IF; END")
    return schema,name
def drop(t):sql('DROP TRIGGER IF EXISTS `'+t[0]+'`.`'+t[1]+'`')
def cleanup():
    for t in triggers:drop(t)
    sql('DROP TABLE IF EXISTS `jzo2o-fulfillment`.`'+probe+'`')
    for u in users:
        for row in orders(u):
            o=row['id']
            for table in ['f_outbox','f_consumed','f_fulfillment','f_faults','f_payments','f_cancellations','f_order_visibility','f_refund_tasks','f_refunds','f_dispatch_offers','f_order_details']:
                sql('DELETE FROM `jzo2o-fulfillment`.'+table+' WHERE order_id=%s',(o,))
        for i in range(3):sql('DELETE FROM `jzo2o-fulfillment`.f_orders_'+str(i)+' WHERE user_id=%s',(u,))
        sql('DELETE FROM `jzo2o-fulfillment`.f_order_requests WHERE user_id=%s',(u,))
        sql('DELETE FROM `jzo2o-fulfillment`.f_address_book WHERE user_id=%s',(u,))
        sql('DELETE FROM `jzo2o-customer`.common_user WHERE id=%s AND nickname=%s',(u,TAG))
        RC.delete('ORDERS:CREATE:LOCK:'+str(u)+':'+str(service['id']))
    for c in coupons:sql('DELETE FROM `jzo2o-market`.coupon_use_back WHERE coupon_id=%s',(c,))
    for a in activities:
        for t in ['coupon_claim_receipt','coupon_reservation','coupon_write_off','coupon']:
            sql('DELETE FROM `jzo2o-market`.'+t+' WHERE activity_id=%s',(a,))
        sql('DELETE FROM `jzo2o-market`.activity WHERE id=%s AND name LIKE %s',(a,TAG+'%'))
        keys=list(RC.scan_iter('course:coupon:{'+a+'}:*'))
        if keys:RC.delete(*keys)
        RC.srem('course:coupon:active',a)
    report['fixtures_cleaned']=True

service=sql('SELECT s.id,s.price FROM `jzo2o-foundations`.serve s JOIN `jzo2o-foundations`.region r ON r.id=s.region_id JOIN `jzo2o-foundations`.serve_item i ON i.id=s.serve_item_id JOIN `jzo2o-foundations`.serve_type t ON t.id=i.serve_type_id WHERE s.sale_status=2 AND r.active_status=2 AND i.active_status=2 AND t.active_status=2 AND s.price>1 LIMIT 1')[0]
total=Decimal(service['price'])*2
appointment=(dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))+dt.timedelta(days=3)).strftime('%Y-%m-%d %H:%M:%S')
before_trade=sql('SELECT COUNT(*) n FROM `jzo2o-trade`.trading')[0]['n']
try:
    # This isolated observer deliberately survives rollback, proving the injection
    # was reached after marketing committed an AT branch; it stores no business PII.
    sql('CREATE TABLE `jzo2o-fulfillment`.`'+probe+'`(phase VARCHAR(20),coupon_status INT,receipt_count INT,undo_count INT) ENGINE=MyISAM')
    u=user();other=user()
    check('anonymous my-coupons request rejected',not ok(mine(None)))
    check('direct market request requires signed identity',not ok(api('GET','/market/consumer/coupon/my',port=11510)))
    check('browser JWT cannot invoke inner write-off',not ok(api('POST','/market/inner/coupon/use',u,json={'id':1,'ordersId':'1','totalAmount':10})))
    check('forged user header alone cannot invoke inner query',not ok(api('GET','/market/inner/coupon/getAvailable',port=11510,headers={'X-Market-User':str(u)},params={'totalAmount':10})))
    check('unknown status rejected',mine(u,5).status_code==400)
    fixed=activity('满减',amountCondition=float(total),discountAmount=1)
    c=claim(fixed,u)
    for i in range(11):claim(activity('分页'+str(i)),u)
    # IDs alone cannot serve as a cursor when timestamps have a different order.
    sql('UPDATE `jzo2o-market`.coupon SET create_time=DATE_ADD(NOW(),INTERVAL 2 HOUR) WHERE id=%s',(c,))
    page1=data(mine(u));page2=data(mine(u,last=page1[-1]['id']));all_ids=[str(x['id']) for x in page1+page2]
    check('my coupons uses ten-item cursor pages',len(page1)==10 and len(page2)==2 and len(set(all_ids))==12)
    check('cursor follows creation time then id',str(page1[0]['id'])==c and set(all_ids)==set(coupons))
    check('request userId cannot read another user coupons',data(mine(other,userId=u))==[])
    check('foreign cursor rejected',mine(other,last=c).status_code==400)
    choices=available(u,totalAmount='.01')
    check('authoritative catalog total reaches threshold over Feign',any(str(x['id'])==c for x in choices))
    full=claim(activity('全额',discountAmount=float(total)),u)
    excess=claim(activity('超额',discountAmount=float(total+1)),u)
    blocked=claim(activity('未达门槛',amountCondition=float(total+1)),u)
    rate=claim(activity('折扣',type=2,discountRate=8,discountAmount=None),u)
    choices=available(u);ids={str(x['id']) for x in choices}
    check('zero-pay and over-discount coupons excluded',full not in ids and excess not in ids)
    check('below-threshold coupon excluded',blocked not in ids)
    check('available coupons ordered by discount descending',[Decimal(str(x['discountAmount'])) for x in choices]==sorted([Decimal(str(x['discountAmount'])) for x in choices],reverse=True))
    rate_dto=next(x for x in choices if str(x['id'])==rate)
    expected=total-(total*Decimal('.8')).quantize(Decimal('.01'))
    check('rate coupon displays 8 and calculates cents',Decimal(str(rate_dto['discountRate']))==Decimal('8') and Decimal(str(rate_dto['discountAmount']))==expected)
    check('foreign coupon cannot be used',place(other,c).status_code==409 and coupon(c)['status']==1)
    r=place(u,c,TAG+'once',totalAmount=.01,discountAmount=9999)
    o=data(r)['id'];row=coupon(c);detail=sql('SELECT * FROM `jzo2o-fulfillment`.f_order_details WHERE order_id=%s',(o,))[0]
    check('actual order-manager owns placement',r.headers.get('X-Orders-Application')=='jzo2o-orders-manager')
    check('placement immediately writes off coupon',row['status']==2 and row['orders_id']==o and row['use_time'] is not None)
    check('write-off records actor and order',len(receipt(o))==1 and receipt(o)[0]['write_off_man_name']==TAG and receipt(o)[0]['write_off_man_phone']=='13000000000')
    check('order payable uses authoritative discount',detail['discount_cents']==100 and detail['payable_cents']==int(total*100)-100)
    check('no payment or outbox caused by coupon order',orders(u)[0]['status']=='PENDING_PAYMENT' and not sql('SELECT id FROM `jzo2o-fulfillment`.f_outbox WHERE order_id=%s',(o,)))
    check('same order request is idempotent',data(place(u,c,TAG+'once'))['id']==o and len(receipt(o))==1)
    check('coupon cannot fund a second order',place(u,c).status_code==409)
    check('used coupon appears in used tab',any(str(x['id'])==c for x in data(mine(u,2))))
    # Fail order update after remote useBack has committed its AT branch.
    observe="INSERT INTO `jzo2o-fulfillment`.`"+probe+"` SELECT 'return',status,(SELECT COUNT(*) FROM `jzo2o-market`.coupon_write_off WHERE coupon_id="+c+"),(SELECT COUNT(*) FROM `jzo2o-market`.undo_log) FROM `jzo2o-market`.coupon WHERE id="+c+";"
    t=trigger('jzo2o-fulfillment','f_orders_'+str(u%3),'BEFORE UPDATE',"OLD.id='"+o+"' AND NEW.status='CANCELLED'",observe)
    failed=cancel(u,o)
    check('cancellation failure returned',not ok(failed))
    seen=sql('SELECT * FROM `jzo2o-fulfillment`.`'+probe+"` WHERE phase='return'")
    check('injection observed committed remote return branch',len(seen)==1 and seen[0]['coupon_status']==1 and seen[0]['receipt_count']==0 and seen[0]['undo_count']>0)
    check('Seata rolls back remote return',wait(lambda:coupon(c)['status']==2 and len(receipt(o))==1 and not backs(c)))
    check('failed cancellation preserves active order',orders(u)[0]['status']=='PENDING_PAYMENT')
    drop(t)
    data(cancel(u,o));row=coupon(c)
    check('cancel returns unused coupon and clears SQL NULL fields',row['status']==1 and row['orders_id'] is None and row['use_time'] is None)
    check('return record written and write-off removed',len(backs(c))==1 and not receipt(o))
    data(cancel(u,o));check('duplicate cancellation returns once',len(backs(c))==1)
    # Fail order creation only after the remote coupon write-off succeeds.
    ru=user();rc=claim(fixed,ru)
    observe="INSERT INTO `jzo2o-fulfillment`.`"+probe+"` SELECT 'use',status,(SELECT COUNT(*) FROM `jzo2o-market`.coupon_write_off WHERE coupon_id="+rc+"),(SELECT COUNT(*) FROM `jzo2o-market`.undo_log) FROM `jzo2o-market`.coupon WHERE id="+rc+";"
    t=trigger('jzo2o-fulfillment','f_order_details','BEFORE INSERT',"JSON_UNQUOTE(JSON_EXTRACT(NEW.address_json,'$.id'))='"+str(ru)+"'",observe)
    failed=place(ru,rc,TAG+'rollback')
    check('order-side insertion failure returned',not ok(failed))
    seen=sql('SELECT * FROM `jzo2o-fulfillment`.`'+probe+"` WHERE phase='use'")
    check('injection observed committed remote write-off branch',len(seen)==1 and seen[0]['coupon_status']==2 and seen[0]['receipt_count']==1 and seen[0]['undo_count']>0)
    check('Seata restores coupon after remote write-off',wait(lambda:coupon(rc)['status']==1 and coupon(rc)['orders_id'] is None and not sql('SELECT id FROM `jzo2o-market`.coupon_write_off WHERE coupon_id=%s',(rc,))))
    check('failed placement leaves no order or idempotency receipt',not orders(ru) and not sql('SELECT order_id FROM `jzo2o-fulfillment`.f_order_requests WHERE user_id=%s',(ru,)))
    drop(t)
    retry=data(place(ru,rc,TAG+'rollback'))['id'];data(cancel(ru,retry))
    check('failed placement can retry with same request key',coupon(rc)['status']==1)
    # Failure inside marketing's local transaction must not consume coupon or create order.
    mu=user();mc=claim(fixed,mu)
    t=trigger('jzo2o-market','coupon_write_off','BEFORE INSERT','NEW.coupon_id='+mc)
    failed=place(mu,mc)
    check('market-side failure leaves both services unchanged',not ok(failed) and coupon(mc)['status']==1 and not orders(mu) and not sql('SELECT coupon_id FROM `jzo2o-market`.coupon_reservation WHERE coupon_id=%s',(mc,)))
    drop(t)
    # Several concurrent order attempts must create one write-off and one order.
    cu=user();cc=claim(fixed,cu)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:responses=list(pool.map(lambda _:place(cu,cc),range(8)))
    check('eight concurrent placements consume coupon once',sum(ok(x) for x in responses)==1 and len(orders(cu))==1 and len(receipt(orders(cu)[0]['id']))==1)
    co=orders(cu)[0]['id'];sql('UPDATE `jzo2o-market`.coupon SET validity_time=DATE_SUB(NOW(),INTERVAL 1 SECOND) WHERE id=%s',(cc,))
    data(cancel(cu,co));check('expired coupon returns as expired',coupon(cc)['status']==3 and any(str(x['id'])==cc for x in data(mine(cu,3))))
    vu=user();va=activity('作废退券');vc=claim(va,vu);vo=data(place(vu,vc))['id']
    data(api('POST','/market/operation/activity/revoke/'+va,BASE,role=4))
    data(cancel(vu,vo));check('revoked coupon returns as void',coupon(vc)['status']==4 and any(str(x['id'])==vc for x in data(mine(vu,4))))
    # The scheduler has no HTTP user context or AOP entry; it must open its own
    # global transaction and delegate the order owner's identity when returning.
    tu=user();tc=claim(fixed,tu);to=data(place(tu,tc))['id']
    sql('UPDATE `jzo2o-fulfillment`.f_orders_'+str(tu%3)+' SET created_at=DATE_SUB(UTC_TIMESTAMP(),INTERVAL 16 MINUTE) WHERE id=%s',(to,))
    check('worker automatically cancels unpaid coupon order',wait(lambda:orders(tu)[0]['status']=='CANCELLED',45))
    check('scheduled cancellation returns coupon through marketing',coupon(tc)['status']==1 and coupon(tc)['orders_id'] is None and len(backs(tc))==1 and not receipt(to))
    check('merchant trade table unchanged',sql('SELECT COUNT(*) n FROM `jzo2o-trade`.trading')[0]['n']==before_trade)
    report['passed']=True
finally:
    try:cleanup()
    finally:
        (ROOT/'.runtime/chapter09-live-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        DB.close();RC.close()
