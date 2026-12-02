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
with DB.cursor() as cursor:cursor.execute("SET time_zone = '+00:00'")
BASE=8_000_000_000+secrets.randbelow(100_000_000)
TAG='ch06_'+str(BASE)
TRIGGER='ch06_outbox_'+str(BASE)
TRIGGER_INTENT='ch06_intent_'+str(BASE)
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
    sql('INSERT INTO `jzo2o-fulfillment`.f_address_book(id,user_id,name,phone,province,city,county,address,lon,lat) VALUES(%s,%s,\'第六章联调用户\',\'13000000000\',\'测试省\',\'测试市\',\'测试区\',\'第六章隔离测试地址\',116.4,39.9)',(address,user))
    if coupon:
        sql('INSERT INTO `jzo2o-fulfillment`.f_coupon_activity(id,stock,remaining,enabled) VALUES(%s,1,0,1)',(activity,))
        sql('INSERT INTO `jzo2o-fulfillment`.f_activity_details(activity_id,name,discount_cents,threshold_cents,starts_at,expires_at) VALUES(%s,\'第六章支付测试券\',100,0,DATE_SUB(NOW(),INTERVAL 1 DAY),DATE_ADD(NOW(),INTERVAL 1 DAY))',(activity,))
        sql('INSERT INTO `jzo2o-fulfillment`.f_coupon_claim(activity_id,user_id) VALUES(%s,%s)',(activity,user))
        sql('INSERT INTO `jzo2o-fulfillment`.f_coupon_validity(activity_id,user_id,expires_at) VALUES(%s,%s,DATE_ADD(NOW(),INTERVAL 1 DAY))',(activity,user))
    body={'serveId':str(SERVE),'addressBookId':str(address),'serveStartTime':(dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))+dt.timedelta(days=2)).strftime('%Y-%m-%d %H:%M:%S'),'purNum':1,'couponId':activity or ''}
    response=api('POST','/orders-manager/consumer/orders/place',user,json=body,headers={'Idempotency-Key':key})
    fixture['id']=payload(response)['id'];fixture['body']=body;
    (ROOT/'.runtime/chapter06-live-fixtures.json').write_text(json.dumps(fixtures),encoding='utf8')
    return fixture

def pay(f,channel='WECHAT_PAY'):
    return api('PUT','/orders-manager/consumer/orders/pay/'+f['id'],f['user'],json={'tradingChannel':channel})

def result(f):return api('GET','/orders-manager/consumer/orders/pay/'+f['id']+'/result',f['user'])
def simulate(f):return api('POST','/trade/consumer/tradings/'+payment(f)['id']+'/simulate',f['user'])
def cancel(f):return api('PUT','/orders-manager/consumer/orders/cancel',f['user'],json={'id':f['id'],'cancelReason':'第六章隔离验收'})

def cleanup():
    sql('DROP TRIGGER IF EXISTS `jzo2o-fulfillment`.`'+TRIGGER+'`')
    sql('DROP TRIGGER IF EXISTS `jzo2o-fulfillment`.`'+TRIGGER_INTENT+'`')
    for f in fixtures:
        ids=[x['order_id'] for x in sql('SELECT order_id FROM `jzo2o-fulfillment`.f_order_requests WHERE user_id=%s',(f['user'],))]
        for id in ids:
            sql('DELETE r FROM `jzo2o-trade`.f_trade_refund r JOIN `jzo2o-trade`.f_trading t ON r.trade_id=t.id WHERE t.order_id=%s',(id,))
            sql('DELETE FROM `jzo2o-trade`.f_trading WHERE order_id=%s',(id,))
            for table in ['f_test_failures','f_dispatch_offers','f_dispatch_rounds','f_refund_tasks','f_refunds','f_payments','f_cancellations','f_consumed','f_fulfillment','f_faults','f_outbox','f_order_details','f_order_requests','f_coupon_usage','f_order_visibility']:
                sql('DELETE FROM `jzo2o-fulfillment`.'+table+' WHERE '+('entity_id' if table=='f_test_failures' else 'order_id')+'=%s',(id,))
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

def as_actor(method,path,user,role=1,**kwargs):
    response=requests.request(method,'http://127.0.0.1:11500'+path,
            headers={'Authorization':jwt(user,role),'X-User-Type':str(role)},timeout=30,**kwargs)
    data=response.json()
    for _ in range(3):
        if isinstance(data,dict) and data.get('code')==200 and isinstance(data.get('data'),dict) and 'code' in data['data']:data=data['data']
        else:break
    return response.status_code,data

def cancel_as(f,user=None,role=1):
    return as_actor('PUT',('/orders-manager/'+{1:'consumer',2:'worker',3:'agency',4:'operation'}[role]+('/cancel' if role in (2,3) else '/orders/cancel')),
            f['user'] if user is None else user,role,json={'id':f['id'],'cancelReason':'第六章隔离验收'})

def count(table,f):return sql('SELECT COUNT(*) AS n FROM `jzo2o-fulfillment`.'+table+' WHERE order_id=%s',(f['id'],))[0]['n']

def paid_state(state='READY'):
    f=new_order();payload(pay(f));payload(simulate(f))
    if not wait(lambda:row(f)['status']=='READY'):raise AssertionError('fulfillment event not consumed')
    sql('UPDATE `jzo2o-fulfillment`.f_orders_'+str(f['user']%3)+' SET status=%s WHERE id=%s',(state,f['id']))
    return f

def main():
    global SERVE
    try:
        check('services_healthy',all(requests.get('http://127.0.0.1:'+str(port)+'/actuator/health',timeout=5).status_code==200 for port in [11520,11525]))
        SERVE=sql("SELECT s.id FROM `jzo2o-foundations`.serve s JOIN `jzo2o-foundations`.serve_item i ON i.id=s.serve_item_id JOIN `jzo2o-foundations`.region r ON r.id=s.region_id WHERE s.sale_status=2 AND i.active_status=2 AND r.active_status=2 LIMIT 1")[0]['id']
        start=time.time()
        f=new_order(coupon=True)
        check('unpaid_user_cancel',ok(cancel(f)) and row(f)['status']=='CANCELLED')
        check('unpaid_cancel_audit_and_no_refund',count('f_cancellations',f)==1 and count('f_refunds',f)==0)
        audit=sql('SELECT * FROM f_cancellations WHERE order_id=%s',(f['id'],))[0]
        check('authenticated_cancel_name_recorded',audit['actor_id']==f['user'] and audit['actor_type']==1 and audit['actor_name']=='chapter05')
        check('unpaid_coupon_released',sql('SELECT status FROM f_coupon_usage WHERE order_id=%s',(f['id'],))[0]['status']=='RELEASED')
        check('duplicate_unpaid_cancel_is_idempotent',ok(cancel(f)) and count('f_cancellations',f)==1)

        f=paid_state()
        with futures.ThreadPoolExecutor(max_workers=10) as pool:results=list(pool.map(lambda _:cancel(f),range(20)))
        check('twenty_cancels_create_one_refund',all(ok(r) for r in results) and count('f_cancellations',f)==1 and count('f_refunds',f)==1)
        check('paid_refund_completes',wait(lambda:row(f)['status']=='REFUNDED',40))
        check('refund_task_removed_and_audit_preserved',count('f_refund_tasks',f)==0 and count('f_refunds',f)==1)
        detail=payload(as_actor('GET','/orders-manager/consumer/orders/'+f['id'],f['user']))
        check('refund_contract_success_is_two',detail['refundStatus']==2 and bool(detail['refundNo']) and bool(detail['refundId']))
        aggregate=payload(as_actor('GET','/orders-manager/operation/orders/aggregation/'+f['id'],1,4))
        refund=aggregate['refundInfo']
        check('operator_refund_details_have_real_values',aggregate['payInfo']['payStatus']==4 and refund['refundStatus']==2
              and refund['cancelReason']=='第六章隔离验收' and bool(refund['cancelTime'])
              and refund['thirdRefundOrderId']==detail['refundId'] and refund['tradingChannel']=='WECHAT_PAY'
              and float(refund['realPayAmount'])>0)
        check('refund_remains_visible_in_history',any(x['id']==f['id'] for x in payload(as_actor('GET','/orders-history/consumer/orders/list',f['user']))['list']))

        for role,state in [(1,'ASSIGNED'),(4,'PENDING'),(4,'ASSIGNED'),(4,'SERVING'),(4,'COMPLETED')]:
            f=paid_state(state)
            check('role_'+str(role)+'_cancels_'+state,ok(cancel_as(f,user=1 if role==4 else None,role=role)))
            check('role_'+str(role)+'_refunds_'+state,wait(lambda:row(f)['status']=='REFUNDED',40))
        for state in ['SERVING','COMPLETED']:
            f=paid_state(state);response=cancel(f)
            check('user_cannot_cancel_'+state,response[0]==403 and row(f)['status']==state and count('f_cancellations',f)==0)
        f=new_order();response=cancel_as(f,user=1,role=4)
        check('operator_cannot_cancel_unpaid',response[0]==403 and row(f)['status']=='PENDING_PAYMENT')
        check('foreign_user_cannot_cancel',cancel_as(f,user=f['user']+100000)[0]==403 and count('f_cancellations',f)==0)

        f=paid_state('ASSIGNED');provider=f['user']+50000
        sql('UPDATE f_orders_'+str(f['user']%3)+' SET provider_id=%s WHERE id=%s',(provider,f['id']))
        check('provider_release_preserved',ok(cancel_as(f,user=provider,role=2)) and row(f)['status']=='READY' and count('f_refunds',f)==0)

        f=new_order();payload(pay(f))
        sql('UPDATE f_orders_'+str(f['user']%3)+' SET created_at=DATE_SUB(NOW(),INTERVAL 16 MINUTE) WHERE id=%s',(f['id'],))
        check('xxl_timeout_cancels_unpaid',wait(lambda:row(f)['status']=='CANCELLED',65))
        audit=sql('SELECT * FROM f_cancellations WHERE order_id=%s',(f['id'],))[0]
        check('timeout_records_system_actor',audit['actor_id']==0 and audit['actor_type']==0 and audit['actor_name']=='系统定时任务')
        check('timeout_closes_remote_trade',payment(f)['status']=='CLOSED')

        f=paid_state()
        sql("INSERT INTO f_test_failures(entity_id,failure_type,enabled) VALUES(%s,'REFUND',1)",(f['id'],))
        check('refund_failure_cancellation_accepted',ok(cancel(f)))
        # Advance only this fixture's retry eligibility; the real XXL task still performs every attempt.
        for _ in range(6):
            sql("UPDATE f_refunds SET next_attempt_at=NOW() WHERE order_id=%s AND status='PENDING'",(f['id'],))
            if wait(lambda:sql('SELECT status FROM f_refunds WHERE order_id=%s',(f['id'],))[0]['status']=='FAILED',6):break
        failed=sql('SELECT * FROM f_refunds WHERE order_id=%s',(f['id'],))[0]
        check('five_failures_require_manual_recovery',failed['status']=='FAILED' and failed['attempts']==5)
        check('failed_refund_display_is_three',payload(as_actor('GET','/orders-manager/consumer/orders/'+f['id'],f['user']))['refundStatus']==3)
        sql("UPDATE f_test_failures SET enabled=0 WHERE entity_id=%s AND failure_type='REFUND'",(f['id'],))
        check('operator_can_requeue_refund',ok(as_actor('POST','/orders-manager/operation/refunds/'+f['id']+'/retry',1,4)))
        check('requeued_refund_completes',wait(lambda:row(f)['status']=='REFUNDED',40) and count('f_refund_tasks',f)==0)

        f=paid_state()
        sql("CREATE TRIGGER `"+TRIGGER+"` BEFORE INSERT ON f_cancellations FOR EACH ROW BEGIN IF NEW.order_id='"+f['id']+"' THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='chapter06 rollback fixture'; END IF; END")
        rejected=cancel(f)
        check('cancellation_transaction_rolls_back',rejected[0]>=400 and row(f)['status']=='READY' and count('f_refunds',f)==0 and count('f_cancellations',f)==0)
        sql('DROP TRIGGER `'+TRIGGER+'`')

        jobs=json.loads((ROOT/'.runtime/chapter06-jobs.json').read_text(encoding='utf8'))
        logs=sql('SELECT executor_handler,trigger_code,handle_code FROM `xxl_job_2.3.1`.xxl_job_log WHERE job_group=%s AND trigger_time>=FROM_UNIXTIME(%s)',(jobs['group_id'],start))
        check('both_xxl_handlers_executed',all(any(x['executor_handler']==h and x['trigger_code']==200 and x['handle_code']==200 for x in logs) for h in ['handleRefundOrders','cancelOverTimePayOrder']))
        report['all_passed']=True
    finally:
        cleanup()
        report['all_passed']=bool(report.get('all_passed')) and all(x['passed'] for x in report['checks'])
        (ROOT/'.runtime/chapter06-live-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        print('CHECKS',len(report['checks']),'ALL_PASSED',report['all_passed'],'FIXTURES_CLEANED',report.get('fixtures_cleaned'))

if __name__=='__main__':main()
