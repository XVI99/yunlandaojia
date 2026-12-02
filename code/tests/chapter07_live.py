"""Isolated chapter 7 acceptance against the gateway, MySQL, Redis and real XXL jobs."""
import concurrent.futures as futures
import datetime as dt
import importlib.util
import json
import pathlib
import time
import uuid

ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('support',ROOT/'tests/chapter06_live.py')
t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t)
import redis
rc=redis.Redis(host=t.C['INFRA_HOST'],port=int(t.C.get('REDIS_PORT',6380)),password=t.C['REDIS_PASSWORD'],db=8)
activities=[]
checks=[]
tag='ch07_'+str(t.BASE)
trigger='ch07_revoke_'+str(t.BASE)

def check(name,passed,**details):
    r={'name':name,'passed':bool(passed),**details};checks.append(r);print(json.dumps(r,ensure_ascii=False),flush=True)
    if not passed:raise AssertionError(name)

def admin(method,path,**kw):return t.as_actor(method,'/market/operation/'+path,1,4,**kw)
def fmt(delta):return (dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))+dt.timedelta(seconds=delta)).strftime('%Y-%m-%d %H:%M:%S')
def body(**kw):return {'name':tag[-15:],'type':1,'discountAmount':1,'amountCondition':0,'totalNum':10,'validityDays':7,'distributeStartTime':fmt(-60),'distributeEndTime':fmt(86400),**kw}
def create(**kw):
    result=t.payload(admin('POST','activity/save',json=body(**kw)));activities.append(result['id']);return result['id']
def detail(id):return t.payload(admin('GET','activity/'+id))
def claim(id,user):return t.api('POST','/market/consumer/coupon/seize',user,json={'id':id})
def count(id):return t.sql('SELECT COUNT(*) AS n FROM f_coupon_claim WHERE activity_id=%s',(id,))[0]['n']
def status(id):return t.sql('SELECT status FROM f_coupon_activity WHERE id=%s',(id,))[0]['status']
def receipt(id,user):return t.sql('SELECT * FROM f_coupon_claim WHERE activity_id=%s AND user_id=%s',(id,user))

def order(id,pay=False):
    user=t.BASE+1000+len(t.fixtures);address=user*1000
    f={'user':user,'address':address,'key':tag+'-'+str(user),'activity':None,'id':None};t.fixtures.append(f)
    t.sql("INSERT INTO f_address_book(id,user_id,name,phone,province,city,county,address,lon,lat) VALUES(%s,%s,'第七章测试','13000000000','测试省','测试市','测试区','隔离地址',116.4,39.9)",(address,user))
    t.payload(claim(id,user));assert t.wait(lambda:bool(receipt(id,user)))
    f['body']={'serveId':str(t.SERVE),'addressBookId':str(address),'serveStartTime':fmt(172800),'purNum':1,'couponId':id}
    f['id']=t.payload(t.api('POST','/orders-manager/consumer/orders/place',user,json=f['body'],headers={'Idempotency-Key':f['key']}))['id']
    if pay:
        t.payload(t.pay(f));t.payload(t.simulate(f));assert t.wait(lambda:t.row(f)['status']=='READY')
    return f

def main():
    started=time.time()
    try:
        check('services_healthy',all(t.requests.get('http://127.0.0.1:'+str(p)+'/actuator/health',timeout=5).status_code==200 for p in [11520,11525]))
        t.SERVE=t.sql("SELECT s.id FROM `jzo2o-foundations`.serve s JOIN `jzo2o-foundations`.serve_item i ON i.id=s.serve_item_id JOIN `jzo2o-foundations`.region r ON r.id=s.region_id WHERE s.sale_status=2 AND i.active_status=2 AND r.active_status=2 LIMIT 1")[0]['id']
        check('consumer_cannot_manage',not t.ok(t.api('POST','/market/operation/activity/save',t.BASE,json=body())))
        for label,kw in [('blank_name',{'name':''}),('negative_stock',{'totalNum':-1}),('fraction_stock',{'totalNum':1.5}),('bad_rate',{'type':2,'discountRate':80}),('negative_threshold',{'amountCondition':-1}),('expired_period',{'distributeEndTime':fmt(-120)}),('zero_validity',{'validityDays':0})]:
            check('reject_'+label,admin('POST','activity/save',json=body(**kw))[0]==400)
        check('missing_detail_returns_404',admin('GET','activity/'+str(uuid.uuid4()))[0]==404)
        check('claims_require_activity_id',admin('GET','coupon/page')[0]==400)
        pending=create(name=tag[-14:]+'待',distributeStartTime=fmt(3600))
        check('new_activity_is_pending',detail(pending)['status']==1 and status(pending)==1)
        check('cannot_claim_before_start',not t.ok(claim(pending,t.BASE)))
        edited=body(id=pending,name=tag[-14:]+'改',totalNum=13,discountAmount=1.25,distributeStartTime=fmt(3600))
        check('edit_pending_activity',t.ok(admin('POST','activity/save',json=edited)) and detail(pending)['totalNum']==13 and float(detail(pending)['discountAmount'])==1.25)
        check('edit_updates_redis_stock',rc.get('fulfillment:coupon:{'+pending+'}:stock')==b'13')
        one=create(name=tag[-14:]+'一');two=create(name=tag[-14:]+'二',type=2,discountRate=8,discountAmount=0)
        paged=t.payload(admin('GET','activity/page',params={'name':tag[-14:],'pageSize':1,'pageNo':2}))
        check('activity_database_pagination',paged['total']==3 and paged['pages']==3 and len(paged['list'])==1)
        filtered=t.payload(admin('GET','activity/page',params={'id':two,'type':2,'status':2}))
        check('combined_filters',filtered['total']==1 and filtered['list'][0]['id']==two)
        check('sort_whitelist_blocks_injection',admin('GET','activity/page',params={'orderBy1':'id DESC; DROP TABLE f_coupon_claim'})[0]==400)
        check('page_size_bound',admin('GET','activity/page',params={'pageSize':101})[0]==400)
        check('cannot_edit_started',not t.ok(admin('POST','activity/save',json=body(id=one))))
        ongoing=t.payload(t.api('GET','/market/consumer/activity/list',t.BASE,params={'tabType':1,'id':one}))
        upcoming=t.payload(t.api('GET','/market/consumer/activity/list',t.BASE,params={'tabType':2,'id':pending}))
        check('consumer_current_and_upcoming_arrays',len(ongoing)==1 and ongoing[0]['status']==2 and len(upcoming)==1 and upcoming[0]['status']==1)
        limited=create(totalNum=20)
        with futures.ThreadPoolExecutor(max_workers=20) as pool:responses=list(pool.map(lambda i:claim(limited,t.BASE+i),range(60)))
        accepted=sum(t.ok(x) for x in responses)
        check('concurrent_stock_not_oversold',accepted==20,requests=60,workers=20,accepted=accepted)
        check('accepted_claims_persist_once',t.wait(lambda:count(limited)==20),persisted=count(limited))
        d=detail(limited);check('real_receipt_aggregates',d['receiveNum']==20 and d['stockNum']==0 and d['writeOffNum']==0)
        page1=t.payload(admin('GET','coupon/page',params={'activityId':limited,'pageNo':1,'pageSize':7}))
        page2=t.payload(admin('GET','coupon/page',params={'activityId':limited,'pageNo':2,'pageSize':7}))
        check('claim_pagination_and_contract',page1['total']==20 and page1['pages']==3 and len(page2['list'])==7 and not {x['id'] for x in page1['list']}&{x['id'] for x in page2['list']} and all('validityTime' in x and 'ordersId' in x for x in page2['list']))
        unlimited=create(totalNum=0)
        user=t.BASE+100
        with futures.ThreadPoolExecutor(max_workers=8) as pool:responses=list(pool.map(lambda _:claim(unlimited,user),range(12)))
        check('one_coupon_per_user',sum(t.ok(x) for x in responses)==1)
        for i in range(4):t.payload(claim(unlimited,user+i+1))
        check('unlimited_stock_and_receipts',t.wait(lambda:count(unlimited)==5) and detail(unlimited)['remainNum'] is None and rc.get('fulfillment:coupon:{'+unlimited+'}:stock')==b'-1')
        # Fault at the second write verifies that activity and coupon invalidation roll back together.
        t.sql("CREATE TRIGGER `"+trigger+"` BEFORE UPDATE ON f_coupon_claim FOR EACH ROW BEGIN IF NEW.activity_id='"+unlimited+"' AND NEW.status=4 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='isolated revoke failure'; END IF; END")
        failed=admin('POST','activity/revoke/'+unlimited)
        check('revoke_transaction_rolls_back',not t.ok(failed) and detail(unlimited)['status']==2 and all(r['status']==1 for r in t.sql('SELECT status FROM f_coupon_claim WHERE activity_id=%s',(unlimited,))))
        t.sql('DROP TRIGGER `'+trigger+'`')
        check('revoke_ongoing_activity',t.ok(admin('POST','activity/revoke/'+unlimited)) and status(unlimited)==4)
        check('unused_coupons_persist_voided',all(r['status']==4 for r in t.sql('SELECT status FROM f_coupon_claim WHERE activity_id=%s',(unlimited,))))
        check('revoked_activity_rejects_claims',not t.ok(claim(unlimited,user+99)))
        check('repeat_revoke_rejected',not t.ok(admin('POST','activity/revoke/'+unlimited)))
        # Replay a durable admission left behind before revocation; scanner must still drain it.
        prefix='fulfillment:coupon:{'+unlimited+'}:'
        rc.sadd(prefix+'users',str(user+99));rc.hset(prefix+'pending',str(user+99),str(user+99))
        check('accepted_pending_replay_after_revoke_is_voided',t.wait(lambda:bool(receipt(unlimited,user+99))) and receipt(unlimited,user+99)[0]['status']==4 and not rc.hexists(prefix+'pending',str(user+99)))
        race=create(totalNum=50)
        with futures.ThreadPoolExecutor(max_workers=10) as pool:
            before=[pool.submit(claim,race,t.BASE+200+i) for i in range(5)]
            revocation=pool.submit(admin,'POST','activity/revoke/'+race)
            after=[pool.submit(claim,race,t.BASE+210+i) for i in range(20)]
            responses=[x.result() for x in before+after];revoked=revocation.result()
        admitted=sum(t.ok(x) for x in responses)
        check('concurrent_claim_and_revoke',t.ok(revoked) and t.wait(lambda:count(race)==admitted) and all(r['status']==4 for r in t.sql('SELECT status FROM f_coupon_claim WHERE activity_id=%s',(race,))) and not t.ok(claim(race,t.BASE+299)),accepted_before_revoke=admitted)
        used=create(totalNum=3)
        f=order(used,pay=True)
        check('payment_persists_coupon_use',receipt(used,f['user'])[0]['status']==2 and receipt(used,f['user'])[0]['use_time'] is not None and detail(used)['writeOffNum']==1)
        t.payload(admin('POST','activity/revoke/'+used))
        check('revoke_preserves_used_coupon',receipt(used,f['user'])[0]['status']==2)
        t.payload(t.cancel(f));check('refund_does_not_resurrect_void_coupon',t.wait(lambda:t.row(f)['status']=='REFUNDED',45) and receipt(used,f['user'])[0]['status']==4 and detail(used)['writeOffNum']==0)
        reserved=create(totalNum=2,type=2,discountRate=8,discountAmount=0)
        f2=order(reserved)
        d=t.details(f2);check('eight_zhe_discount_is_twenty_percent',d['discount_cents']==d['payable_cents']//4 or abs(d['discount_cents']*5-t.row(f2)['total_cents'])<=2)
        t.payload(admin('POST','activity/revoke/'+reserved));t.payload(t.pay(f2));t.payload(t.simulate(f2))
        check('already_reserved_order_keeps_price_snapshot',t.wait(lambda:receipt(reserved,f2['user'])[0]['status']==2))
        # Fast-forward only isolated fixtures; observe actual scheduler writes and successful job logs.
        t.sql('UPDATE f_activity_details SET starts_at=DATE_SUB(NOW(),INTERVAL 1 MINUTE) WHERE activity_id=%s',(pending,))
        check('xxl_job_activates_pending',t.wait(lambda:status(pending)==2,25))
        t.sql('UPDATE f_activity_details SET expires_at=DATE_SUB(NOW(),INTERVAL 1 SECOND) WHERE activity_id=%s',(pending,))
        check('xxl_job_expires_activity',t.wait(lambda:status(pending)==3,25))
        check('expired_activity_cannot_revoke',not t.ok(admin('POST','activity/revoke/'+pending)))
        exp=create(totalNum=2);expuser=t.BASE+500;t.payload(claim(exp,expuser));assert t.wait(lambda:bool(receipt(exp,expuser)))
        t.sql('UPDATE f_coupon_validity SET expires_at=DATE_SUB(NOW(),INTERVAL 1 SECOND) WHERE activity_id=%s',(exp,))
        check('expired_coupon_immediately_unavailable',not t.payload(t.api('GET','/orders-manager/consumer/orders/getAvailableCoupons',expuser,params={'totalAmount':100}))['list'])
        check('xxl_job_persists_coupon_expiry',t.wait(lambda:receipt(exp,expuser)[0]['status']==3,25))
        mine=t.payload(t.api('GET','/market/consumer/coupon/my',expuser,params={'status':3}))
        check('consumer_expired_coupon_array',len(mine)==1 and mine[0]['id']==exp)
        joblogs=t.sql("SELECT i.executor_handler,MAX(l.handle_time) AS handled FROM `xxl_job_2.3.1`.xxl_job_info i JOIN `xxl_job_2.3.1`.xxl_job_log l ON l.job_id=i.id WHERE i.job_group=14 AND i.executor_handler IN ('updateActivityStatus','processExpireCoupon') AND l.handle_code=200 AND l.handle_time>=DATE_SUB(NOW(),INTERVAL 10 MINUTE) GROUP BY i.executor_handler")
        check('both_real_xxl_jobs_report_success',len(joblogs)==2)
    finally:
        t.sql('DROP TRIGGER IF EXISTS `'+trigger+'`')
        t.cleanup()
        for id in activities:
            for table,col in [('f_coupon_usage','activity_id'),('f_coupon_validity','activity_id'),('f_coupon_claim','activity_id'),('f_activity_rules','activity_id'),('f_activity_details','activity_id'),('f_coupon_activity','id')]:t.sql('DELETE FROM '+table+' WHERE '+col+'=%s',(id,))
            keys=list(rc.scan_iter('fulfillment:coupon:{'+id+'}:*'))
            if keys:rc.delete(*keys)
        report={'checks':checks,'passed':sum(x['passed'] for x in checks),'total':len(checks),'fixtures_cleaned':True,'seconds':round(time.time()-started,1)}
        (ROOT/'.runtime/chapter07-live-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        rc.close();t.DB.close()

if __name__=='__main__':main()
