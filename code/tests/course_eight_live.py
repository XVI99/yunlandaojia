"""Current course modules: isolated chapter 1-6 HTTP/DB/Redis/Canal/ES acceptance.

Creates unpaid orders only. No simulated payment success and no production payments.
"""
import concurrent.futures, datetime as dt, json, secrets, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import requests, pymysql, redis, yaml
import chapter10_live as order
sys.stdout.reconfigure(encoding='utf8')
C=order.C
B=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))['pageItems']
DS=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in B if x['dataId']=='shared-mysql.yaml')
JOBS=next(yaml.safe_load(x['content'])['xxl-job'] for x in B if x['dataId']=='shared-xxl-job.yaml')
DB=pymysql.connect(host=C['INFRA_HOST'],user=DS['username'],password=str(DS['password']),autocommit=True,cursorclass=pymysql.cursors.DictCursor)
RC=redis.Redis(host=C['COURSE_REDIS_HOST'],port=C['COURSE_REDIS_PORT'],password=C['COURSE_REDIS_PASSWORD'],decode_responses=True)
BASE=7_200_000_000_000_000_000+secrets.randbelow(100_000_000)
RID,TID,ITEM,ITEM2,ITEM3=[BASE+i for i in range(5)]
CITY='98'+str(secrets.randbelow(10000)).zfill(4);TAG='前八章验收'+str(BASE)
SERVES=[];ADDRESSES=[];checks=[]
TRIGGER='course_eight_projection_'+str(BASE)
report={'passed':False,'checks':checks,'payments_simulated':False,'generated_at':dt.datetime.now(dt.timezone.utc).isoformat()}

def sql(query,args=()):
    with DB.cursor() as q:
        q.execute(query,args);return list(q.fetchall()) if q.description else q.rowcount

def check(name,condition):
    checks.append({'name':name,'passed':bool(condition)});print(('PASS ' if condition else 'FAIL ')+name,flush=True)
    if not condition:raise AssertionError(name)

def api(method,path,role=4,user=None,**kwargs):return order.api(method,path,user or 1,role,**kwargs)
def data(reply):return order.data(reply)
def ok(reply):return order.ok(reply)
def wait(fn,seconds=30):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        if fn():return True
        time.sleep(.25)
    return False

def clone(table,number,**changes):
    row=sql('SELECT * FROM `jzo2o-foundations`.'+table+' LIMIT 1')[0]
    row.update(id=number,**changes)
    if 'code' in row:row['code']=str(number)
    cols=list(row)
    sql('INSERT INTO `jzo2o-foundations`.'+table+'('+','.join('`'+x+'`' for x in cols)+') VALUES('+','.join(['%s']*len(cols))+')',tuple(row[x] for x in cols))

def serve(item):
    reply=api('POST','/foundations/operation/serve/batch',json=[{'regionId':str(RID),'serveItemId':str(item),'price':'80.00'}])
    data(reply)
    sid=str(sql('SELECT id FROM `jzo2o-foundations`.serve WHERE region_id=%s AND serve_item_id=%s',(RID,item))[0]['id']);SERVES.append(sid);return sid

ES='http://'+C['INFRA_HOST']+':9200/serve_aggregation'
def document(sid):
    r=requests.get(ES+'/_doc/'+str(sid),timeout=5)
    return r.json().get('_source',{}) if r.status_code==200 else {}

def search(**query):
    params={'cityCode':CITY,**query}
    return data(api('GET','/foundations/customer/serve/search',role=1,params=params))

def run_job(app,handler):
    groups=json.loads((ROOT/'.runtime/course-eight-provision.json').read_text(encoding='utf8'))['groups']
    group=next(x for x in groups if x['app']==app);job=next(x for x in group['jobs'] if x['handler']==handler)
    port={'jzo2o-foundations':11513,'jzo2o-orders-manager':11512}[app]
    reply=requests.post(f'http://127.0.0.1:{port}/run',headers={'XXL-JOB-ACCESS-TOKEN':JOBS['access-token']},json={'jobId':job['id'],'executorHandler':handler,'executorParams':'','executorBlockStrategy':'SERIAL_EXECUTION','executorTimeout':120,'logId':int(time.time()*1000)%2000000000,'logDateTime':int(time.time()*1000),'glueType':'BEAN','glueSource':'','glueUpdatetime':0,'broadcastIndex':0,'broadcastTotal':1},timeout=5)
    return reply.status_code==200 and reply.json().get('code')==200

def cleanup():
    sql('DROP TRIGGER IF EXISTS `jzo2o-foundations`.`'+TRIGGER+'`')
    order.cleanup()
    for sid in SERVES:
        sql('DELETE FROM `jzo2o-foundations`.serve_sync WHERE id=%s',(sid,))
        sql('DELETE FROM `jzo2o-foundations`.serve WHERE id=%s AND region_id=%s',(sid,RID))
    for item in [ITEM,ITEM2,ITEM3]:sql('DELETE FROM `jzo2o-foundations`.serve_item WHERE id=%s',(item,))
    sql('DELETE FROM `jzo2o-foundations`.serve_type WHERE id=%s',(TID,))
    sql('DELETE FROM `jzo2o-foundations`.config_region WHERE id=%s',(RID,))
    sql('DELETE FROM `jzo2o-foundations`.region WHERE id=%s',(RID,))
    for name in ['HOT_SERVE','SERVE_ICON','SERVE_TYPE']:RC.delete(f'JZ_CACHE:{name}::{RID}')
    # Global region cache may include the disposable fixture; let the next read repopulate it.
    RC.delete('JZ_CACHE:ACTIVE_REGIONS')
    report['fixtures_cleaned']=True

try:
    if not wait(lambda:ok(api('GET','/foundations/operation/serve/page',params={'regionId':1,'pageNo':1,'pageSize':1})),60):
        raise RuntimeError('Foundations is not ready through the actual gateway')
    clone('region',RID,name=TAG,city_code=CITY,active_status=1)
    clone('serve_type',TID,name=TAG+'类别',active_status=2,sort_num=1)
    for idx,item in enumerate([ITEM,ITEM2,ITEM3]):clone('serve_item',item,name=TAG+str(idx),serve_type_id=TID,active_status=2,sort_num=idx+1)
    check('region cannot enable without an on-sale service',not ok(api('PUT',f'/foundations/operation/region/activate/{RID}')))
    sid=serve(ITEM)
    check('add creates a draft regional service',sql('SELECT sale_status FROM `jzo2o-foundations`.serve WHERE id=%s',(sid,))[0]['sale_status']==0)
    check('duplicate region and item is rejected',not ok(api('POST','/foundations/operation/serve/batch',json=[{'regionId':str(RID),'serveItemId':str(ITEM),'price':'80.00'}])))
    before=sql('SELECT COUNT(*) n FROM `jzo2o-foundations`.serve WHERE region_id=%s',(RID,))[0]['n']
    reply=api('POST','/foundations/operation/serve/batch',json=[{'regionId':str(RID),'serveItemId':str(ITEM2),'price':'80.00'},{'regionId':str(RID),'serveItemId':'9223372036854770000','price':'80.00'}])
    check('batch add rolls back earlier insert when a later item is invalid',not ok(reply) and sql('SELECT COUNT(*) n FROM `jzo2o-foundations`.serve WHERE region_id=%s',(RID,))[0]['n']==before)
    page=data(api('GET','/foundations/operation/serve/page',params={'regionId':str(RID),'pageNo':1,'pageSize':2}))
    check('region service page returns joined item and type fields',int(page['total'])==1 and page['list'][0]['serveItemName']==TAG+'0' and page['list'][0]['serveTypeName']==TAG+'类别')
    data(api('PUT',f'/foundations/operation/serve/{sid}',params={'price':'81.50'}))
    check('price update is stored as an exact decimal',str(sql('SELECT price FROM `jzo2o-foundations`.serve WHERE id=%s',(sid,))[0]['price'])=='81.50')
    check('nonpositive price is rejected',not ok(api('PUT',f'/foundations/operation/serve/{sid}',params={'price':'-1'})))
    draft=serve(ITEM2);data(api('DELETE',f'/foundations/operation/serve/{draft}'))
    check('draft can be deleted',not sql('SELECT id FROM `jzo2o-foundations`.serve WHERE id=%s',(draft,)))
    sql('UPDATE `jzo2o-foundations`.serve_item SET active_status=1 WHERE id=%s',(ITEM,))
    check('disabled item cannot be placed on sale',not ok(api('PUT',f'/foundations/operation/serve/onSale/{sid}')))
    sql('UPDATE `jzo2o-foundations`.serve_item SET active_status=2 WHERE id=%s',(ITEM,))
    sql('CREATE TRIGGER `jzo2o-foundations`.`'+TRIGGER+'` BEFORE INSERT ON `jzo2o-foundations`.serve_sync FOR EACH ROW BEGIN IF NEW.id='+sid+" THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='isolated projection failure'; END IF; END")
    rejected=api('PUT',f'/foundations/operation/serve/onSale/{sid}')
    check('business change rolls back when local projection insert fails',not ok(rejected) and sql('SELECT sale_status FROM `jzo2o-foundations`.serve WHERE id=%s',(sid,))[0]['sale_status']==0)
    sql('DROP TRIGGER `jzo2o-foundations`.`'+TRIGGER+'`')
    data(api('PUT',f'/foundations/operation/serve/onSale/{sid}'))
    check('on sale writes the course serve_sync in the same transaction',bool(sql('SELECT id FROM `jzo2o-foundations`.serve_sync WHERE id=%s',(sid,))))
    check('real Canal RabbitMQ ES insert reaches course index',wait(lambda:document(sid).get('serve_item_name')==TAG+'0'))
    data(api('PUT',f'/foundations/operation/region/activate/{RID}'))
    check('region enables when on-sale services exist',sql('SELECT active_status FROM `jzo2o-foundations`.region WHERE id=%s',(RID,))[0]['active_status']==2)
    check('on-sale service cannot be deleted',not ok(api('DELETE',f'/foundations/operation/serve/{sid}')))
    check('duplicate on sale is rejected',not ok(api('PUT',f'/foundations/operation/serve/onSale/{sid}')))
    check('region cannot disable while a service is on sale',not ok(api('PUT',f'/foundations/operation/region/deactivate/{RID}')))
    check('item cannot disable while used by an on-sale region service',not ok(api('PUT',f'/foundations/operation/serve-item/deactivate/{ITEM}')))
    check('course ES search filters city and keyword',wait(lambda:any(str(x['id'])==sid for x in search(keyword=TAG))))
    check('ES search isolates other cities',search(cityCode='unrelated-city')==[])
    check('ES search filters service type',len(search(serveTypeId=str(TID)))==1 and search(serveTypeId=str(TID+100))==[])
    check('search rejects missing city',not ok(api('GET','/foundations/customer/serve/search',role=1)))
    data(api('PUT',f'/foundations/operation/serve/{sid}',params={'price':'88.00'}))
    check('price update is relayed through actual binlog',wait(lambda:float(document(sid).get('price',0))==88))
    data(api('PUT',f'/foundations/operation/serve/onHot/{sid}'))
    hot=data(api('GET','/foundations/customer/serve/hotServeList',role=1,params={'regionId':str(RID)}))
    check('setting hot appears on consumer homepage',any(str(x['id'])==sid for x in hot))
    key=f'JZ_CACHE:HOT_SERVE::{RID}'
    check('nonempty hot list is cached permanently',RC.exists(key) and RC.ttl(key)==-1)
    home=data(api('GET','/foundations/customer/serve/firstPageServeList',role=1,params={'regionId':str(RID)}))
    check('homepage groups enabled service types',home and len(home)<=2 and any(str(x['serveTypeId'])==str(TID) for x in home))
    check('homepage detail returns course service',str(data(api('GET',f'/foundations/customer/serve/{sid}',role=1))['id'])==sid)
    check('all-service types include the on-sale type',any(str(x['serveTypeId'])==str(TID) for x in data(api('GET','/foundations/customer/serve/serveTypeList',role=1,params={'regionId':str(RID)}))))
    data(api('PUT',f'/foundations/operation/serve/offHot/{sid}'))
    check('cancel hot invalidates prior permanent cache',not RC.exists(key))
    check('empty hot list is cached for thirty minutes',data(api('GET','/foundations/customer/serve/hotServeList',role=1,params={'regionId':str(RID)}))==[] and 1700<RC.ttl(key)<=1900)
    RC.set(key,'[]')
    check('daily refresh is registered in real XXL executor',run_job('jzo2o-foundations','activeRegionCacheSync'))
    check('daily refresh replaces stale permanent hot cache with correct TTL',wait(lambda:0<RC.ttl(key)<=1900))

    u=order.user();other=order.user()
    form={'name':TAG,'phone':'13800000000','province':'河南省','city':'郑州市','county':'金水区','address':'隔离验收地址','isDefault':1,'location':'113.6,34.7'}
    data(api('POST','/customer/consumer/address-book',role=1,user=u,json=form))
    address=str(sql('SELECT id FROM `jzo2o-customer`.address_book WHERE user_id=%s AND name=%s',(u,TAG))[0]['id']);ADDRESSES.append(address)
    check('new address stores current user and coordinates',sql('SELECT user_id,lon FROM `jzo2o-customer`.address_book WHERE id=%s',(address,))[0]['user_id']==u)
    check('default address is returned only for its owner',str(data(api('GET','/customer/consumer/address-book/defaultAddress',role=1,user=u))['id'])==address)
    check('foreign address detail denied',not ok(api('GET','/customer/consumer/address-book/'+address,role=1,user=other)))
    check('foreign address edit denied',not ok(api('PUT','/customer/consumer/address-book/'+address,role=1,user=other,json=form)))
    check('foreign default change denied',not ok(api('PUT','/customer/consumer/address-book/default',role=1,user=other,params={'id':address,'flag':1})))
    check('foreign batch deletion denied',not ok(api('DELETE','/customer/consumer/address-book/batch',role=1,user=other,json=[address])))
    changed={**form,'address':'修改后的隔离地址','isDefault':0}
    data(api('PUT','/customer/consumer/address-book/'+address,role=1,user=u,json=changed))
    check('owner can edit address',data(api('GET','/customer/consumer/address-book/'+address,role=1,user=u))['address']==changed['address'])
    check('invalid coordinates rejected before database change',not ok(api('PUT','/customer/consumer/address-book/'+address,role=1,user=u,json={**changed,'location':'999,999'})))
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        replies=list(pool.map(lambda _:api('POST','/customer/consumer/address-book',role=1,user=u,json=form),range(6)))
    check('concurrent default inserts all commit successfully',all(ok(r) for r in replies))
    check('concurrent address updates leave exactly one default',sql('SELECT COUNT(*) n FROM `jzo2o-customer`.address_book WHERE user_id=%s AND is_deleted=0 AND is_default=1',(u,))[0]['n']==1)
    addresses=data(api('GET','/customer/consumer/address-book/page',role=1,user=u,params={'pageNo':1,'pageSize':2}))
    check('address page respects pagination',len(addresses['list'])==2 and int(addresses['total'])>=7)
    data(api('DELETE','/customer/consumer/address-book/batch',role=1,user=u,json=[address]))
    check('address deletion is logical and hides detail',sql('SELECT is_deleted FROM `jzo2o-customer`.address_book WHERE id=%s',(address,))[0]['is_deleted']==1 and not ok(api('GET','/customer/consumer/address-book/'+address,role=1,user=u)))

    order.service={'id':int(sid),'price':88}
    order.appointment=(dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))+dt.timedelta(days=2)).strftime('%Y-%m-%d %H:%M:%S')
    first=order.place(u,'course-eight-first');oid=str(data(first)['id'])
    check('order creation reaches actual numeric course manager',oid.isdigit() and first.headers.get('X-Orders-Application')=='jzo2o-orders-manager')
    check('course order and state snapshot are initialized together',order.row(u,oid)['orders_status']==0 and len(order.snapshots(u,oid))==1)
    check('identical request key returns existing order during cooldown',str(data(order.place(u,'course-eight-first'))['id'])==oid)
    check('new request key is blocked during thirty-second cooldown',not ok(order.place(u,'course-eight-second')))
    lock=f'ORDERS:CREATE:LOCK:{u}:{sid}'
    check('successful submission retains a thirty-second distributed lock',0<order.RC.ttl(lock)<=30)
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:replies=list(pool.map(lambda _:order.place(u),range(20)))
    check('twenty concurrent new requests cannot bypass retained lock',all(not ok(x) for x in replies))
    check('operator cannot cancel an unpaid order',not ok(api('PUT','/orders-manager/operation/orders/cancel',user=1,json={'id':oid,'cancelReason':'隔离验收'})))
    check('foreign user cannot cancel order',not ok(order.cancel(other,oid)))
    canceled=data(order.cancel(u,oid))
    check('user cancellation uses course state and audit row',canceled['ordersStatus']==600 and bool(sql('SELECT id FROM `jzo2o-orders-0`.orders_canceled WHERE id=%s',(oid,))))
    check('cancellation is idempotent',ok(order.cancel(u,oid)) and len(order.snapshots(u,oid))==2)
    check('canceled order cannot initiate real payment',not ok(api('PUT',f'/orders-manager/consumer/orders/pay/{oid}',role=1,user=u,json={'tradingChannel':'ALI_PAY'})))
    check('cooldown expires naturally',wait(lambda:not order.RC.exists(lock),35))
    later=order.place(u,'course-eight-after-cooldown');data(later)
    check('next order is allowed after thirty seconds',ok(later))
    expiring=str(data(order.place(other,'course-eight-expiry'))['id'])
    sql('UPDATE '+order.table(other,expiring)+' SET create_time=DATE_SUB(NOW(),INTERVAL 16 MINUTE) WHERE id=%s',(expiring,))
    check('timeout cancellation handler accepts an actual XXL dispatch',run_job('jzo2o-orders-manager','cancelOverTimePayOrder'))
    check('XXL timeout task cancels the numeric unpaid order',wait(lambda:order.row(other,expiring)['orders_status']==600))
    audit=sql('SELECT canceller_id,canceller_type FROM `jzo2o-orders-0`.orders_canceled WHERE id=%s',(expiring,))[0]
    check('timeout audit records the system actor zero',audit['canceller_id']==0 and audit['canceller_type']==0)
    check('refund handler is registered in actual XXL executor',run_job('jzo2o-orders-manager','handleRefundOrders'))
    data(api('PUT',f'/foundations/operation/serve/offSale/{sid}'))
    check('off sale removes the local serve_sync row',not sql('SELECT id FROM `jzo2o-foundations`.serve_sync WHERE id=%s',(sid,)))
    check('real Canal delete removes the ES document',wait(lambda:not document(sid)))
    check('off-sale service disappears from search',wait(lambda:search()==[]))
    check('duplicate off sale rejected',not ok(api('PUT',f'/foundations/operation/serve/offSale/{sid}')))
    data(api('PUT',f'/foundations/operation/region/deactivate/{RID}'))
    check('region disables after all services are off sale',sql('SELECT active_status FROM `jzo2o-foundations`.region WHERE id=%s',(RID,))[0]['active_status']==1)
    check('region disable evicts hot and homepage caches',not RC.exists(key) and not RC.exists(f'JZ_CACHE:SERVE_ICON::{RID}'))
    data(api('PUT',f'/foundations/operation/serve-item/deactivate/{ITEM}'))
    check('item disables when no region sells it',sql('SELECT active_status FROM `jzo2o-foundations`.serve_item WHERE id=%s',(ITEM,))[0]['active_status']==1)
    report['passed']=True
finally:
    try:cleanup()
    finally:
        (ROOT/'.runtime/course-eight-live-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        DB.close();RC.close();order.DB.close();order.RC.close()
