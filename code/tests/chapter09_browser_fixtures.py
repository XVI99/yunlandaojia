"""Disposable browser fixtures and independent database assertions; never creates a payment."""
import base64,datetime as dt,hashlib,hmac,json,secrets,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql,redis,requests,yaml
sys.stdout.reconfigure(encoding='utf8')
C=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf-8-sig'))
B=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf-8-sig'))
A=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in B['pageItems'] if x['dataId']=='shared-mysql.yaml')
DB=pymysql.connect(host=C['INFRA_HOST'],user=A['username'],password=str(A['password']),autocommit=True,cursorclass=pymysql.cursors.DictCursor)
RC=redis.Redis(host=C['INFRA_HOST'],port=int(C.get('REDIS_PORT',6380)),password=C['REDIS_PASSWORD'],db=8,decode_responses=True)
FILE=ROOT/'.runtime/chapter09-browser-results.json'
def sql(s,args=()):
    with DB.cursor() as q:q.execute(s,args);return list(q.fetchall()) if q.description else q.rowcount
def token(u,role):
    enc=lambda v:base64.urlsafe_b64encode(json.dumps(v,separators=(',',':')).encode()).rstrip(b'=').decode()
    s=enc({'alg':'HS256','typ':'JWT'})+'.'+enc({'user':{'id':u,'userType':role,'name':'YnJvd3Nlcg=='},'exp':int(time.time())+7200})
    k=C['COURSE_OPERATION_JWT_KEY' if role==4 else 'COURSE_CUSTOMER_JWT_KEY']
    return s+'.'+base64.urlsafe_b64encode(hmac.new(k.encode(),s.encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
def api(method,path,u,role=1,**kw):
    r=requests.request(method,'http://127.0.0.1:11500'+path,headers={'Authorization':token(u,role)},timeout=30,**kw)
    assert r.status_code==200 and r.json()['code']==200,'Browser fixture request failed: '+str(r.status_code)
    return r.json().get('data')
def save(r):FILE.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf8')
try:
    action=sys.argv[1]
    if action=='setup':
        if FILE.exists():assert json.loads(FILE.read_text(encoding='utf8')).get('fixtures_cleaned'),'Clean prior browser fixtures first.'
        u=9_200_000_000+secrets.randbelow(20_000_000);tag='第九章页面验收'+str(u)
        service=sql('SELECT s.id,s.region_id,s.city_code,s.price,r.name FROM `jzo2o-foundations`.serve s JOIN `jzo2o-foundations`.region r ON r.id=s.region_id JOIN `jzo2o-foundations`.serve_item i ON i.id=s.serve_item_id JOIN `jzo2o-foundations`.serve_type t ON t.id=i.serve_type_id WHERE s.sale_status=2 AND r.active_status=2 AND i.active_status=2 AND t.active_status=2 AND s.price>20 LIMIT 1')[0]
        r={'user':u,'tag':tag,'service_id':str(service['id']),'activities':[],'coupons':[],'checks':{}}
        save(r)
        sql("INSERT INTO `jzo2o-customer`.common_user(id,nickname,phone,status,is_deleted) VALUES(%s,%s,'13000000000',1,0)",(u,tag))
        sql("INSERT INTO `jzo2o-customer`.address_book(id,user_id,name,phone,province,city,county,address,lon,lat,is_default,is_deleted,create_time,update_time) VALUES(%s,%s,'页面验收','13000000000','河南省','郑州市','中原区','隔离验收地址',113.6,34.7,1,0,NOW(),NOW())",(u,u))
        sql("INSERT INTO `jzo2o-fulfillment`.f_address_book(id,user_id,name,phone,province,city,county,address,lon,lat) VALUES(%s,%s,'页面验收','13000000000','河南省','郑州市','中原区','隔离验收地址',113.6,34.7)",(u,u))
        for i in range(12):
            now=sql('SELECT NOW() n')[0]['n'];name=tag+('%02d'%i)
            form={'name':name,'type':1,'amountCondition':0,'discountAmount':20 if i==0 else 1,'validityDays':7,'totalNum':20,
                'distributeStartTime':(now-dt.timedelta(minutes=2)).strftime('%Y-%m-%d %H:%M:%S'),
                'distributeEndTime':(now+dt.timedelta(days=2)).strftime('%Y-%m-%d %H:%M:%S')}
            api('POST','/market/operation/activity/save',u,4,json=form)
            a=str(sql('SELECT id FROM `jzo2o-market`.activity WHERE name=%s',(name,))[0]['id']);r['activities'].append(a);save(r)
            api('POST','/market/consumer/coupon/seize',u,json={'id':a})
        until=time.monotonic()+30
        while time.monotonic()<until:
            rows=sql('SELECT id FROM `jzo2o-market`.coupon WHERE user_id=%s',(u,))
            if len(rows)==12:break
            time.sleep(.2)
        assert len(rows)==12
        r['coupons']=[str(x['id']) for x in rows];save(r)
        state={'cookies':[],'origins':[{'origin':'http://127.0.0.1:5175','localStorage':[
            {'name':'token','value':token(u,1)},
            {'name':'city','value':json.dumps({'type':'object','data':{'id':str(service['region_id']),'cityCode':service['city_code'],'name':service['name']}})}]}]}
        (ROOT/'.runtime/chapter09-browser-state.json').write_text(json.dumps(state),encoding='utf8')
        print('Prepared 12 claimed coupons, private browser identity and one isolated address. Service id: '+r['service_id'])
    else:
        r=json.loads(FILE.read_text(encoding='utf8'));u=r['user']
        orders=sum([sql('SELECT * FROM `jzo2o-fulfillment`.f_orders_'+str(i)+' WHERE user_id=%s',(u,)) for i in range(3)],[])
        if action=='verify-used':
            assert len(orders)==1 and orders[0]['status']=='PENDING_PAYMENT'
            o=orders[0]['id'];c=sql('SELECT * FROM `jzo2o-market`.coupon WHERE orders_id=%s',(o,))
            assert len(c)==1 and c[0]['status']==2
            detail=sql('SELECT * FROM `jzo2o-fulfillment`.f_order_details WHERE order_id=%s',(o,))[0]
            assert detail['discount_cents']==2000 and detail['payable_cents']==orders[0]['total_cents']-2000
            assert len(sql('SELECT id FROM `jzo2o-market`.coupon_write_off WHERE orders_id=%s',(o,)))==1
            r.update(order=o,coupon=str(c[0]['id']));r['checks']['browser_order_writes_off_coupon']=True
            save(r);print('UI order verified: unpaid order, discount 20 yuan, one real write-off.')
        elif action=='verify-return':
            assert len(orders)==1 and orders[0]['status']=='CANCELLED'
            row=sql('SELECT * FROM `jzo2o-market`.coupon WHERE id=%s',(r['coupon'],))[0]
            assert row['status']==1 and row['orders_id'] is None and row['use_time'] is None
            assert not sql('SELECT id FROM `jzo2o-market`.coupon_write_off WHERE orders_id=%s',(r['order'],))
            assert len(sql('SELECT id FROM `jzo2o-market`.coupon_use_back WHERE coupon_id=%s',(r['coupon'],)))==1
            r['checks']['browser_cancel_returns_coupon']=True;save(r);print('UI cancellation verified: coupon restored and one return record.')
        elif action=='cleanup':
            for o in orders:
                for t in ['f_outbox','f_consumed','f_fulfillment','f_faults','f_payments','f_cancellations','f_order_visibility','f_refund_tasks','f_refunds','f_dispatch_offers','f_order_details']:
                    sql('DELETE FROM `jzo2o-fulfillment`.'+t+' WHERE order_id=%s',(o['id'],))
            for i in range(3):sql('DELETE FROM `jzo2o-fulfillment`.f_orders_'+str(i)+' WHERE user_id=%s',(u,))
            for t in ['f_order_requests','f_address_book']:sql('DELETE FROM `jzo2o-fulfillment`.'+t+' WHERE user_id=%s',(u,))
            for c in r['coupons']:sql('DELETE FROM `jzo2o-market`.coupon_use_back WHERE coupon_id=%s',(c,))
            for a in r['activities']:
                for t in ['coupon_claim_receipt','coupon_reservation','coupon_write_off','coupon']:sql('DELETE FROM `jzo2o-market`.'+t+' WHERE activity_id=%s',(a,))
                sql('DELETE FROM `jzo2o-market`.activity WHERE id=%s AND name LIKE %s',(a,r['tag']+'%'))
                keys=list(RC.scan_iter('course:coupon:{'+a+'}:*'))
                if keys:RC.delete(*keys)
                RC.srem('course:coupon:active',a)
            sql('DELETE FROM `jzo2o-customer`.address_book WHERE user_id=%s',(u,))
            sql('DELETE FROM `jzo2o-customer`.common_user WHERE id=%s AND nickname=%s',(u,r['tag']))
            RC.delete('ORDERS:CREATE:LOCK:'+str(u)+':'+r['service_id'])
            r['fixtures_cleaned']=True;save(r);print('Only disposable browser fixtures removed.')
finally:DB.close();RC.close()
