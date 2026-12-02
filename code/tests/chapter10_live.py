"""Chapter 10 acceptance against the course schema, actual gateway, MySQL and Redis.

Uses independent customers and unpaid orders. Never calls a payment success simulator.
"""
import argparse, base64, concurrent.futures, datetime as dt, hashlib, hmac, json, secrets, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql, redis, requests
sys.stdout.reconfigure(encoding='utf8')
C=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf-8-sig'))
DB=pymysql.connect(host=C['INFRA_HOST'],user=C['COURSE_ORDERS_DB_USER'],password=C['COURSE_ORDERS_DB_PASSWORD'],autocommit=True,cursorclass=pymysql.cursors.DictCursor)
RC=redis.Redis(host=C['INFRA_HOST'],port=int(C.get('REDIS_PORT',6380)),password=C['REDIS_PASSWORD'],db=8,decode_responses=True)
BASE=9_500_000_000+secrets.randbelow(40_000_000);TAG='订单优化验收'+str(BASE)
users=[];ids=[];triggers=[];checks=[];activities=[]
probe='chapter10_probe_'+str(BASE)
report={'fixture_base':BASE,'checks':checks,'passed':False}

def sql(query,args=()):
    with DB.cursor() as q:
        q.execute(query,args);return list(q.fetchall()) if q.description else q.rowcount
def check(name,good):
    checks.append({'name':name,'passed':bool(good)});print(('PASS ' if good else 'FAIL ')+name,flush=True)
    if not good:raise AssertionError(name)
def jwt(user,role=1):
    enc=lambda x:base64.urlsafe_b64encode(json.dumps(x,separators=(',',':')).encode()).rstrip(b'=').decode()
    value=enc({'alg':'HS256','typ':'JWT'})+'.'+enc({'user':{'id':user,'userType':role,'name':base64.b64encode(TAG.encode()).decode()},'exp':int(time.time())+3600})
    key=C['COURSE_OPERATION_JWT_KEY' if role==4 else 'COURSE_CUSTOMER_JWT_KEY']
    return value+'.'+base64.urlsafe_b64encode(hmac.new(key.encode(),value.encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
def api(method,path,user=None,role=1,**kw):
    headers=kw.pop('headers',{})
    if user:headers['Authorization']=jwt(user,role)
    return requests.request(method,'http://127.0.0.1:11500'+path,headers=headers,timeout=50,**kw)
def ok(response):
    try:return response.status_code==200 and response.json().get('code')==200
    except ValueError:return False
def data(response):
    if not ok(response):
        try:message=response.json().get('msg')
        except ValueError:message='non-JSON response'
        raise AssertionError('HTTP '+str(response.status_code)+' '+str(message))
    return response.json()['data']
def user():
    value=BASE+len(users);users.append(value)
    sql("INSERT INTO `jzo2o-customer`.common_user(id,nickname,phone,status,is_deleted) VALUES(%s,%s,'13000000000',1,0)",(value,TAG))
    sql("INSERT INTO `jzo2o-customer`.address_book(id,user_id,name,phone,province,city,county,address,lon,lat) VALUES(%s,%s,%s,'13000000000','河南省','郑州市','金水区','独立验收地址',113.6,34.7)",(value,value,TAG))
    return value
def place(value,key=None,**changes):
    body={'serveId':str(service['id']),'addressBookId':str(value),'purNum':2,'serveStartTime':appointment};body.update(changes)
    response=api('POST','/orders-manager/consumer/orders/place',value,json=body,headers={'Idempotency-Key':key or secrets.token_hex(16)})
    if ok(response):
        order=str(response.json()['data']['id'])
        if order not in ids:ids.append(order)
    return response
def table(value,order,name='orders'):
    return '`jzo2o-orders-'+str(value%3)+'`.'+name+'_'+str(int(order)%10_000_000_000//15_000_000)
def row(value,order):return sql('SELECT * FROM '+table(value,order)+' WHERE id=%s',(order,))[0]
def snapshots(value,order):return sql('SELECT * FROM '+table(value,order,'biz_snapshot')+' WHERE biz_id=%s ORDER BY id',(order,))
def state(order):return [sql('SELECT state FROM `jzo2o-orders-'+str(i)+'`.state_persister WHERE state_machine_name=\'order\' AND biz_id=%s',(order,)) for i in range(3)]
def detail(value,order):return api('GET','/orders-manager/consumer/orders/'+str(order),value)
def page(value,**params):return data(api('GET','/orders-manager/consumer/orders/consumerQueryList',value,params=params))
def cancel(value,order):return api('PUT','/orders-manager/consumer/orders/cancel',value,json={'id':str(order),'cancelReason':TAG})
def await_true(fn,seconds=40):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        if fn():return True
        time.sleep(.2)
    return False
def seed(source,value,suffix,state_code='NO_PAY',status=0,provider=None):
    """Independent pre-existing order fixture; subsequent transitions run through HTTP."""
    order=int(source['id'])//10_000_000_000*10_000_000_000+suffix
    assert not any(sql('SELECT id FROM `jzo2o-orders-'+str(i)+'`.orders_'+str(j)+' WHERE id=%s',(order,)) for i in range(3) for j in range(3))
    ids.append(str(order));copy=dict(source);copy.update(id=order,user_id=value,orders_status=status,sort_by=source['sort_by']+suffix)
    columns=list(copy);sql('INSERT INTO '+table(value,order)+' ('+','.join(columns)+') VALUES ('+','.join(['%s']*len(columns))+')',tuple(copy[x] for x in columns))
    snapshot={'id':order,'userId':value,'ordersStatus':status,'serveId':copy['serve_id'],'serveItemName':copy['serve_item_name'],'realPayAmount':float(copy['real_pay_amount']),'contactsName':TAG}
    sql('INSERT INTO '+table(value,order,'biz_snapshot')+' (id,state_machine_name,biz_id,db_shard_id,state,biz_data) VALUES(%s,\'order\',%s,%s,%s,%s)',(order,str(order),value,state_code,json.dumps(snapshot)))
    for i in range(3):sql('INSERT INTO `jzo2o-orders-'+str(i)+'`.state_persister(id,state_machine_name,biz_id,state) VALUES(%s,\'order\',%s,%s)',(order,str(order),state_code))
    if provider:
        sql('INSERT INTO '+table(provider,order,'orders_serve')+' (id,user_id,serve_provider_id,serve_provider_type,orders_id,orders_origin_type,city_code,serve_type_id,serve_item_id,serve_status) VALUES(%s,%s,%s,2,%s,1,%s,%s,%s,1)',(order,value,provider,order,copy['city_code'],copy['serve_type_id'],copy['serve_item_id']))
    return str(order)
def cleanup():
    for schema,name in triggers:sql('DROP TRIGGER IF EXISTS `'+schema+'`.`'+name+'`')
    for value in users:
        for i in range(3):
            schema='`jzo2o-orders-'+str(i)+'`.'
            order_ids=[str(x['id']) for j in range(3) for x in sql('SELECT id FROM '+schema+'orders_'+str(j)+' WHERE user_id=%s',(value,))]
            for order in order_ids:
                if order not in ids:ids.append(order)
            for order in ids:
                for name in ['state_persister']:
                    sql('DELETE FROM '+schema+name+' WHERE state_machine_name=\'order\' AND biz_id=%s',(order,))
                for name in ['orders_submission','orders_canceled','orders_refund']:
                    sql('DELETE FROM '+schema+name+' WHERE id=%s',(order,))
                for j in range(3):
                    sql('DELETE FROM '+schema+'biz_snapshot_'+str(j)+' WHERE biz_id=%s',(order,))
                    sql('DELETE FROM '+schema+'orders_serve_'+str(j)+' WHERE orders_id=%s',(order,))
            for j in range(3):sql('DELETE FROM '+schema+'orders_'+str(j)+' WHERE user_id=%s',(value,))
        sql('DELETE FROM `jzo2o-customer`.address_book WHERE user_id=%s',(value,))
        sql('DELETE FROM `jzo2o-customer`.common_user WHERE id=%s AND nickname=%s',(value,TAG))
        RC.delete('CACHE_ORDERS:PAGE_QUERY:PAGE_'+str(value))
    for order in ids:RC.delete('JZ_STATE_MACHINE:order:'+order)
    for activity in activities:
        for name in ['coupon_use_back','coupon_claim_receipt','coupon_reservation','coupon_write_off','coupon']:
            if name=='coupon_use_back':sql('DELETE FROM `jzo2o-market`.coupon_use_back WHERE coupon_id IN (SELECT id FROM `jzo2o-market`.coupon WHERE activity_id=%s)',(activity,))
            else:sql('DELETE FROM `jzo2o-market`.'+name+' WHERE activity_id=%s',(activity,))
        sql('DELETE FROM `jzo2o-market`.activity WHERE id=%s AND name=%s',(activity,TAG))
        keys=list(RC.scan_iter('course:coupon:{'+str(activity)+'}:*'))
        if keys:RC.delete(*keys)
        RC.srem('course:coupon:active',activity)
    sql('DROP TABLE IF EXISTS `jzo2o-orders-0`.`'+probe+'`')
    report['fixtures_cleaned']=True

def main(keep=False):
    global service,appointment
    service=sql('SELECT s.id,s.price FROM `jzo2o-foundations`.serve s JOIN `jzo2o-foundations`.region r ON r.id=s.region_id JOIN `jzo2o-foundations`.serve_item i ON i.id=s.serve_item_id JOIN `jzo2o-foundations`.serve_type t ON t.id=i.serve_type_id WHERE s.sale_status=2 AND r.active_status=2 AND i.active_status=2 AND t.active_status=2 AND s.price>1 LIMIT 1')[0]
    appointment=(dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))+dt.timedelta(days=3)).strftime('%Y-%m-%d %H:%M:%S')
    try:
        u=user();other=user();third=user()
        check('all three database shard values represented',{x%3 for x in users}=={0,1,2})
        check('anonymous order requests rejected',not ok(detail(None,1)))
        first=place(u,'chapter10-repeat');first_data=data(first);order=str(first_data['id'])
        check('gateway reaches the course order manager',first.headers.get('X-Orders-Application')=='jzo2o-orders-manager')
        check('new order uses a numeric Long identifier',order.isdigit() and len(order)==19)
        check('order stored in the expected original course shard',row(u,order)['orders_status']==0)
        check('state initialization broadcast to all three databases',all(x and x[0]['state']=='NO_PAY' for x in state(order)))
        check('initial snapshot uses user-id database shard',len(snapshots(u,order))==1 and snapshots(u,order)[0]['db_shard_id']==u)
        check('no UUID-store write for course user',not any(sql('SELECT id FROM `jzo2o-fulfillment`.f_orders_'+str(i)+' WHERE user_id=%s',(u,)) for i in range(3)))
        check('repeat submission returns the same order',str(data(place(u,'chapter10-repeat'))['id'])==order)
        check('same request key rejects different content',not ok(place(u,'chapter10-repeat',purNum=3)))
        check('foreign address rejected',not ok(place(other,addressBookId=str(u))))
        check('foreign detail denied',detail(other,order).status_code==403)
        d=data(detail(u,order))
        check('detail comes from the initial course snapshot',str(d['id'])==order and d['ordersStatus']==0)
        check('detail snapshot cache has a thirty-minute TTL',0<RC.ttl('JZ_STATE_MACHINE:order:'+order)<=1800)
        for value in [other,third]:data(place(value))
        for i in range(12):data(place(u))
        operation=data(api('GET','/orders-manager/operation/orders/page',u,role=4,params={'pageNo':1,'pageSize':2}))
        check('operation page retains bounded pagination and a total',len(operation['list'])==2 and int(operation['total'])>=2)
        p1=page(u,ordersStatus='',sortBy='');p2=page(u,sortBy=p1[-1]['sortBy']);p3=page(u,sortBy=p2[-1]['sortBy'])
        returned=[str(x['id']) for x in p1+p2]
        check('cursor pages contain ten then three unique orders',len(p1)==10 and len(p2)==3 and p3==[] and len(set(returned))==13)
        check('cursor follows descending sort_by',all(int(a['sortBy'])>int(b['sortBy']) for a,b in zip(p1+p2,(p1+p2)[1:])))
        hash_key='CACHE_ORDERS:PAGE_QUERY:PAGE_'+str(u)
        check('batch cache stores individual orders and TTL600',RC.hlen(hash_key)==13 and 0<RC.ttl(hash_key)<=600)
        missing=returned[1:4];RC.hdel(hash_key,*missing)
        check('partial cache miss preserves requested order',[str(x['id']) for x in page(u)]==returned[:10])
        check('missing cache fields were batch-loaded',all(RC.hexists(hash_key,x) for x in missing))
        check('status filter returns pending orders',len(page(u,ordersStatus=0))==10)
        response=cancel(u,order);result=data(response)
        check('cancel transition updates the order and state',result['ordersStatus']==600 and row(u,order)['orders_status']==600 and all(x[0]['state']=='CANCELED' for x in state(order)))
        check('cancel appends exactly one course snapshot',len(snapshots(u,order))==2)
        check('state transition clears detail and list cache',not RC.exists('JZ_STATE_MACHINE:order:'+order) and not RC.hexists(hash_key,order))
        check('reloaded detail and list show canceled state',data(detail(u,order))['ordersStatus']==600 and page(u,ordersStatus=600)[0]['ordersStatus']==600)
        check('repeat cancel is idempotent',ok(cancel(u,order)) and len(snapshots(u,order))==2)
        check('canceled order cannot enter payment',not ok(api('PUT','/orders-manager/consumer/orders/pay/'+order,u,json={'tradingChannel':'ALI_PAY'})))
        check('hide removes an ended order from list',ok(api('PUT','/orders-manager/consumer/orders/hide/'+order,u)) and page(u,ordersStatus=600)==[])
        # Fail snapshot INSERT after the order and three broadcast writes have occurred.
        schema='jzo2o-orders-'+str(u%3);name='chapter10_rollback_'+str(BASE)
        triggers.append((schema,name))
        sql('CREATE TRIGGER `'+schema+'`.`'+name+'` BEFORE INSERT ON `'+schema+"`.biz_snapshot_0 FOR EACH ROW BEGIN IF NEW.db_shard_id="+str(u)+" THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='chapter10 isolated snapshot failure'; END IF; END")
        count_before=sum(sql('SELECT COUNT(*) n FROM `jzo2o-orders-'+str(i)+'`.orders_0 WHERE user_id=%s',(u,))[0]['n'] for i in range(3))
        rejected=place(u,'chapter10-rollback')
        check('snapshot failure rejects order creation',not ok(rejected))
        check('order insert rolled back with snapshot failure',sum(sql('SELECT COUNT(*) n FROM `jzo2o-orders-'+str(i)+'`.orders_0 WHERE user_id=%s',(u,))[0]['n'] for i in range(3))==count_before)
        check('request marker rolled back in all three databases',all(not sql('SELECT id FROM `jzo2o-orders-'+str(i)+'`.orders_submission WHERE user_id=%s AND request_key=%s',(u,'chapter10-rollback')) for i in range(3)))
        sql('DROP TRIGGER `'+schema+'`.`'+name+'`');data(place(u,'chapter10-rollback'))
        check('retry succeeds after isolated failure is removed',True)
        # Covering indexes are checked on every physical order table, not just ds0.
        covering=[]
        for i in range(3):
            for j in range(3):
                name='`jzo2o-orders-'+str(i)+'`.orders_'+str(j)
                for status,index in [('', 'query_index_1'),(' AND orders_status=0','query_index_0')]:
                    plan=sql('EXPLAIN SELECT id FROM '+name+' FORCE INDEX ('+index+') WHERE user_id=%s AND display=1'+status+' AND sort_by<%s ORDER BY sort_by DESC LIMIT 10',(u,9_000_000_000_000_000))
                    covering.append(plan[0]['key']==index and 'Using index' in (plan[0]['Extra'] or ''))
        check('both list queries have covering indexes on all nine tables',all(covering))
        source=row(u,returned[0])
        routes=[]
        for value in users:
            for j in range(3):
                seeded=seed(source,value,j*15_000_000+100_000+value%3)
                result=data(cancel(value,seeded))
                routes.append(result['ordersStatus']==600 and row(value,seeded)['orders_status']==600 and len(snapshots(value,seeded))==2)
        check('HTTP transitions write to every original order/snapshot shard',all(routes))
        provider=BASE+200
        serving=seed(source,u,15_100_200,'NO_SERVE',200,provider)
        invalid=seed(source,u,30_100_200,'NO_PAY',0,provider)
        bad=api('POST','/orders-manager/worker/start',provider,role=2,json={'id':invalid})
        check('invalid event rolls back the service-record update',not ok(bad) and sql('SELECT serve_status FROM '+table(provider,invalid,'orders_serve')+' WHERE id=%s',(invalid,))[0]['serve_status']==1 and row(u,invalid)['orders_status']==0)
        start=data(api('POST','/orders-manager/worker/start',provider,role=2,json={'id':serving}))
        finish=data(api('POST','/orders-manager/worker/finish',provider,role=2,json={'id':serving}))
        check('provider start and completion go through course state events',start['ordersStatus']==300 and finish['ordersStatus']==500 and len(snapshots(u,serving))==3 and row(u,serving)['real_serve_end_time'] is not None)
        check('provider-owned service shard updated independently',sql('SELECT serve_status FROM '+table(provider,serving,'orders_serve')+' WHERE id=%s',(serving,))[0]['serve_status']==3)
        check('finished service cannot be started again',not ok(api('POST','/orders-manager/worker/start',provider,role=2,json={'id':serving})))
        # Exercise existing marketing integration with numeric course orders.
        now=sql('SELECT NOW() n')[0]['n']
        form={'name':TAG,'type':1,'amountCondition':0,'discountAmount':1,'validityDays':7,'totalNum':10,'distributeStartTime':(now-dt.timedelta(minutes=2)).strftime('%Y-%m-%d %H:%M:%S'),'distributeEndTime':(now+dt.timedelta(days=1)).strftime('%Y-%m-%d %H:%M:%S')}
        data(api('POST','/market/operation/activity/save',u,role=4,json=form))
        activity=sql('SELECT id FROM `jzo2o-market`.activity WHERE name=%s',(TAG,))[0]['id'];activities.append(activity)
        coupon_ids=[]
        for value in [u,other]:
            data(api('POST','/market/consumer/coupon/seize',value,json={'id':str(activity)}))
            assert await_true(lambda:bool(sql('SELECT id FROM `jzo2o-market`.coupon WHERE activity_id=%s AND user_id=%s',(activity,value))))
            coupon_ids.append(str(sql('SELECT id FROM `jzo2o-market`.coupon WHERE activity_id=%s AND user_id=%s',(activity,value))[0]['id']))
        available=data(api('GET','/orders-manager/consumer/orders/getAvailableCoupons',u,params={'serveId':str(service['id']),'purNum':2}))
        check('numeric order flow queries available coupons over Feign',any(str(x['id'])==coupon_ids[0] for x in available))
        coupon_order=str(data(place(u,couponId=coupon_ids[0]))['id'])
        check('numeric order write-off and discount committed',sql('SELECT status,orders_id FROM `jzo2o-market`.coupon WHERE id=%s',(coupon_ids[0],))[0]=={'status':2,'orders_id':coupon_order} and row(u,coupon_order)['discount_amount']==1)
        data(cancel(u,coupon_order))
        check('cancel returns the coupon through the marketing transaction',await_true(lambda:sql('SELECT status FROM `jzo2o-market`.coupon WHERE id=%s',(coupon_ids[0],))[0]['status']==1))
        schema='jzo2o-orders-'+str(other%3);name='chapter10_coupon_rollback_'+str(BASE);triggers.append((schema,name))
        sql('CREATE TABLE `jzo2o-orders-0`.`'+probe+'` (coupon_status INT) ENGINE=MyISAM')
        sql('CREATE TRIGGER `'+schema+'`.`'+name+'` BEFORE INSERT ON `'+schema+"`.biz_snapshot_0 FOR EACH ROW BEGIN IF NEW.db_shard_id="+str(other)+' THEN INSERT INTO `jzo2o-orders-0`.`'+probe+'` SELECT status FROM `jzo2o-market`.coupon WHERE id='+coupon_ids[1]+"; SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='chapter10 remote rollback'; END IF; END")
        failed=place(other,'chapter10-coupon-rollback',couponId=coupon_ids[1])
        check('snapshot failure occurred after marketing branch used coupon',not ok(failed) and sql('SELECT coupon_status FROM `jzo2o-orders-0`.`'+probe+'`')==[{'coupon_status':2}])
        check('Seata rolled back the remote numeric-order write-off',await_true(lambda:sql('SELECT status FROM `jzo2o-market`.coupon WHERE id=%s',(coupon_ids[1],))[0]['status']==1) and not sql('SELECT id FROM `jzo2o-market`.coupon_write_off WHERE coupon_id=%s',(coupon_ids[1],)))
        sql('DROP TRIGGER `'+schema+'`.`'+name+'`');sql('DROP TABLE `jzo2o-orders-0`.`'+probe+'`')
        retry=place(other,'chapter10-coupon-rollback',couponId=coupon_ids[1])
        check('numeric order retries after remote rollback',ok(retry))
        expiring=str(data(retry)['id'])
        sql('UPDATE '+table(other,expiring)+' SET create_time=DATE_SUB(NOW(),INTERVAL 16 MINUTE) WHERE id=%s',(expiring,))
        check('numeric-order scheduler cancels expired payment and returns coupon',await_true(lambda:row(other,expiring)['orders_status']==600 and sql('SELECT status FROM `jzo2o-market`.coupon WHERE id=%s',(coupon_ids[1],))[0]['status']==1))
        report['passed']=True
        if keep:
            (ROOT/'.runtime/chapter10-browser-fixtures.json').write_text(json.dumps({'users':users,'ids':ids,'tag':TAG,'activities':activities,'probe':probe}),encoding='utf8')
            state_file={'cookies':[],'origins':[{'origin':'http://127.0.0.1:5175','localStorage':[{'name':'token','value':jwt(u)}]}]}
            (ROOT/'.runtime/chapter10-browser-state.json').write_text(json.dumps(state_file),encoding='utf8')
            (ROOT/'.runtime/chapter10-browser-order.txt').write_text(returned[0],encoding='utf8')
            print('Browser fixtures retained for the next verification step.',flush=True)
    finally:
        if not keep or not report['passed']:cleanup()
        (ROOT/'.runtime/chapter10-live-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        DB.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--keep',action='store_true');parser.add_argument('--cleanup',action='store_true');args=parser.parse_args()
    if args.cleanup:
        fixture=json.loads((ROOT/'.runtime/chapter10-browser-fixtures.json').read_text(encoding='utf8'));users.extend(fixture['users']);ids.extend(fixture['ids']);activities.extend(fixture.get('activities',[]));TAG=fixture['tag'];probe=fixture.get('probe',probe);cleanup()
        for name in ['chapter10-browser-fixtures.json','chapter10-browser-state.json','chapter10-browser-order.txt']:(ROOT/'.runtime'/name).unlink(missing_ok=True)
        print('Chapter 10 browser fixtures and credentials removed.')
    else:main(args.keep)
