"""Chapter 8 acceptance through the actual gateway, MySQL and Redis; disposable fixtures only."""
import base64,concurrent.futures,datetime as dt,hashlib,hmac,json,secrets,sys,threading,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql,redis,requests,yaml
sys.stdout.reconfigure(encoding='utf8')
C=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf8'))
B=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
A=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in B['pageItems'] if x['dataId']=='shared-mysql.yaml')
DB=pymysql.connect(host=C['INFRA_HOST'],user=A['username'],password=str(A['password']),autocommit=True,cursorclass=pymysql.cursors.DictCursor)
RC=redis.Redis(host=C['INFRA_HOST'],port=int(C.get('REDIS_PORT',6380)),password=C['REDIS_PASSWORD'],db=8,decode_responses=True)
BASE=8_800_000_000+secrets.randbelow(50_000_000);TAG='抢券验收'+str(BASE)
activities=[];users=[];checks=[];guard=threading.Lock();trigger='chapter08_'+str(BASE)
report={'checks':checks,'passed':False,'fixture_base':BASE,'activities':activities}
def sql(query,args=()):
    with guard,DB.cursor() as q:
        q.execute(query,args);return q.fetchall() if q.description else q.rowcount
def check(name,good):
    checks.append({'name':name,'passed':bool(good)});print(('PASS ' if good else 'FAIL ')+name,flush=True)
    if not good:raise AssertionError(name)
def jwt(u,role=1,expired=False):
    enc=lambda x:base64.urlsafe_b64encode(json.dumps(x,separators=(',',':')).encode()).rstrip(b'=').decode()
    s=enc({'alg':'HS256','typ':'JWT'})+'.'+enc({'user':{'id':u,'userType':role,'name':'test'},'exp':int(time.time())+(-1 if expired else 7200)})
    key=C['COURSE_OPERATION_JWT_KEY' if role==4 else 'COURSE_CUSTOMER_JWT_KEY']
    return s+'.'+base64.urlsafe_b64encode(hmac.new(key.encode(),s.encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
def api(method,path,u=BASE,role=1,port=11500,**kwargs):
    headers=kwargs.pop('headers',{})
    if u is not None:headers['Authorization']=jwt(u,role)
    r=requests.request(method,'http://127.0.0.1:'+str(port)+path,headers=headers,timeout=20,**kwargs)
    return r.status_code,r.json()
def ok(r):return r[0]==200 and r[1].get('code')==200
def data(r):
    if not ok(r):raise AssertionError('Request failed: '+str(r))
    return r[1]['data']
JOBS=next(yaml.safe_load(x['content'])['xxl-job'] for x in B['pageItems'] if x['dataId']=='shared-xxl-job.yaml')
JOB_DEFS=json.loads((ROOT/'.runtime/course-eight-provision.json').read_text(encoding='utf8'))
SYNC_JOB=next(j for g in JOB_DEFS['groups'] if g['app']=='jzo2o-market-local' for j in g['jobs'] if j['handler']=='seizeCouponSyncJob')
def synchronize():
    reply=requests.post('http://127.0.0.1:11511/run',headers={'XXL-JOB-ACCESS-TOKEN':JOBS['access-token']},json={'jobId':SYNC_JOB['id'],'executorHandler':'seizeCouponSyncJob','executorParams':'','executorBlockStrategy':'SERIAL_EXECUTION','executorTimeout':120,'logId':int(time.time()*1000)%2000000000,'logDateTime':int(time.time()*1000),'glueType':'BEAN','glueSource':'','glueUpdatetime':0,'broadcastIndex':0,'broadcastTotal':1},timeout=5)
    assert reply.json()['code']==200

def wait(fn,seconds=40):
    deadline=time.monotonic()+seconds
    next_run=0
    while time.monotonic()<deadline:
        if time.monotonic()>=next_run:synchronize();next_run=time.monotonic()+5
        if fn():return True
        time.sleep(.2)
    return False
def create(label,start=-60,end=86400,stock=10):
    now=sql('SELECT NOW() n')[0]['n']
    form={'name':TAG+label,'type':1,'amountCondition':0,'discountAmount':1,'validityDays':7,'totalNum':stock,
        'distributeStartTime':(now+dt.timedelta(seconds=start)).strftime('%Y-%m-%d %H:%M:%S'),
        'distributeEndTime':(now+dt.timedelta(seconds=end)).strftime('%Y-%m-%d %H:%M:%S')}
    data(api('POST','/market/operation/activity/save',role=4,json=form))
    aid=str(sql('SELECT id FROM `jzo2o-market`.activity WHERE name=%s',(form['name'],))[0]['id']);activities.append(aid)
    return aid,form
def user():
    u=BASE+100+len(users);users.append(u)
    sql("INSERT INTO `jzo2o-customer`.common_user(id,nickname,phone,status,is_deleted) VALUES(%s,%s,'13000000000',1,0)",(u,TAG))
    return u
def claim(a,u,**kwargs):return api('POST','/market/consumer/coupon/seize',u,json={'id':a},**kwargs)
def coupons(a,u=None):return sql('SELECT * FROM `jzo2o-market`.coupon WHERE activity_id=%s'+(' AND user_id=%s' if u else ''),(a,u) if u else (a,))
def stock(a):return sql('SELECT stock_num FROM `jzo2o-market`.activity WHERE id=%s',(a,))[0]['stock_num']
def stock_key(a):return 'COUPON:RESOURCE:STOCK:{'+str(int(a)%10)+'}'
def users_key(a):return 'COUPON:SEIZE:LIST:'+str(a)+'_{'+str(int(a)%10)+'}'
def pending_key(a):return 'QUEUE:COUPON:SEIZE:SYNC:{'+str(int(a)%10)+'}'
def field(a,u):return str(a)+':'+str(u)
def meta_key(a):return 'COUPON:ACTIVITY:'+str(a)+':{'+str(int(a)%10)+'}'

def listed(tab=1):return data(api('GET','/market/consumer/activity/list',params={'tabType':tab}))
def cleanup():
    sql('DROP TRIGGER IF EXISTS `jzo2o-market`.`'+trigger+'`')
    for a in activities:
        for t in ['coupon_claim_receipt','coupon_reservation','coupon_write_off','coupon']:
            sql('DELETE FROM `jzo2o-market`.'+t+' WHERE activity_id=%s',(a,))
        sql('DELETE FROM `jzo2o-market`.activity WHERE id=%s AND name LIKE %s',(a,TAG+'%'))
        RC.delete(users_key(a),meta_key(a))
        RC.hdel(stock_key(a),str(a))
        fields=list(RC.hscan_iter(pending_key(a),match=str(a)+':*'))
        if fields:RC.hdel(pending_key(a),*(x[0] for x in fields))
        RC.srem('COUPON:ACTIVE',a)
    for u in users:sql('DELETE FROM `jzo2o-customer`.common_user WHERE id=%s AND nickname=%s',(u,TAG))
    report['fixtures_cleaned']=True

try:
    check('anonymous gateway request rejected',not ok(api('GET','/market/consumer/activity/list',u=None)))
    check('direct market consumer route requires signed identity',not ok(api('GET','/market/consumer/activity/list',u=None,port=11510)))
    check('provider identity cannot claim coupons',not ok(api('POST','/market/consumer/coupon/seize',role=2,port=11510,json={'id':1})))
    check('expired consumer identity rejected',not ok(api('GET','/market/consumer/activity/list',u=None,port=11510,headers={'Authorization':jwt(BASE,expired=True)})))
    a,form=create('当前',stock=100);up,upform=create('预告',start=86400,end=172800,stock=3)
    far,_=create('远期',start=40*86400,end=41*86400)
    check('preheater writes activity cache',RC.exists('ACTIVITY:LIST')==1)
    check('preheater initializes current and upcoming stock',RC.hget(stock_key(a),str(a))=='100' and RC.hget(stock_key(up),str(up))=='3')
    check('ongoing tab shows current activity',any(v['id']==a and v['status']==2 for v in listed()))
    check('upcoming tab excludes activities beyond one month',any(v['id']==up for v in listed(2)) and all(v['id']!=far for v in listed(2)))
    check('invalid activity tab rejected',api('GET','/market/consumer/activity/list',params={'tabType':3})[0]==400)
    upform.update(id=up,totalNum=7)
    data(api('POST','/market/operation/activity/save',role=4,json=upform))
    check('editing upcoming activity refreshes cached stock',RC.hget(stock_key(up),str(up))=='7')
    u=user();check('future activity cannot be claimed',not ok(claim(up,u)))
    check('unknown activity fails closed',not ok(claim('9223372036854775701',u)))
    check('malformed claim rejected',api('POST','/market/consumer/coupon/seize',json={'id':-1})[0]==400)
    # Hold only this fixture's Redisson lock: admission must stay asynchronous.
    lock='LOCK:'+pending_key(a);RC.hset(lock,'chapter08-owner:1',1);RC.pexpire(lock,20000)
    try:
        reply=claim(a,u);check('claim returns ACCEPTED before database insertion',data(reply)['status']=='ACCEPTED' and not coupons(a,u))
        check('atomic admission writes stock user and pending',RC.hget(stock_key(a),str(a))=='99' and RC.hexists(users_key(a),str(u)) and RC.hexists(pending_key(a),field(a,u)))
        data(api('POST','/market/operation/activity/save',role=4,json=upform))
        check('preheating does not reset started stock',RC.hget(stock_key(a),str(a))=='99')
    finally:RC.delete(lock)
    check('async transaction persists coupon and stock',wait(lambda:len(coupons(a,u))==1) and stock(a)==99)
    c=coupons(a,u)[0]
    check('coupon stores authoritative customer profile',c['user_name']==TAG and c['user_phone']=='13000000000')
    check('validity is seven days from database insertion',abs((c['validity_time']-c['create_time']).total_seconds()-7*86400)<2)
    check('pending cleaned and user marker retained',wait(lambda:not RC.hexists(pending_key(a),field(a,u))) and RC.hexists(users_key(a),str(u)))
    check('same activity user duplicate rejected',claim(a,u)[0]==409 and stock(a)==99)
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:repeats=list(pool.map(lambda _:claim(a,u),range(20)))
    check('twenty duplicate requests create one coupon',not any(ok(x) for x in repeats) and len(coupons(a,u))==1 and stock(a)==99)
    # Emulate MySQL commit followed by missing Redis cleanup.
    RC.hset(pending_key(a),field(a,u),str(a))
    check('replayed pending entry does not decrement database twice',wait(lambda:not RC.hexists(pending_key(a),field(a,u))) and len(coupons(a,u))==1 and stock(a)==99)
    check('database receipt has a unique activity user key',len(sql('SELECT * FROM `jzo2o-market`.coupon_claim_receipt WHERE activity_id=%s AND user_id=%s',(a,u)))==1)
    b,_=create('第二活动',stock=2)
    for attempt in range(30):
        if int(a)%10==int(b)%10:break
        b,_=create('相同分片'+str(attempt),stock=2)
    check('two selected activities share the same course queue',int(a)%10==int(b)%10)
    check('same user can claim a different activity',ok(claim(b,u)) and wait(lambda:len(coupons(b,u))==1))
    check('two activities retain independent claim records',len(coupons(a,u))==1 and len(coupons(b,u))==1)
    # Live API concurrency, not an in-process Lua benchmark.
    people=[user() for _ in range(110)]
    started=time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=100) as pool:answers=list(pool.map(lambda v:claim(a,v),people))
    elapsed=time.monotonic()-started;accepted=sum(ok(x) for x in answers)
    report['concurrency']={'requests':110,'workers':100,'initial_stock':100,'already_claimed':1,'accepted':accepted,'seconds':round(elapsed,3)}
    check('100-thread requests accept exactly remaining 99 coupons',accepted==99)
    check('all accepted coupons persisted without overissue',wait(lambda:len(coupons(a))==100,60) and stock(a)==0 and RC.hget(stock_key(a),str(a))=='0')
    check('sold out stock reported from Redis',next(v for v in listed() if v['id']==a)['remainNum']==0)
    # Block activity SQL reads to prove the list and claim hot paths use Redis.
    cached,_=create('缓存隔离',stock=2);cached_user=user()
    blocking=pymysql.connect(host=C['INFRA_HOST'],user=A['username'],password=str(A['password']),autocommit=True)
    try:
        with blocking.cursor() as q:q.execute('LOCK TABLES `jzo2o-market`.activity WRITE')
        t=time.monotonic();views=listed();resp=claim(cached,cached_user);duration=time.monotonic()-t
        check('cached list and claim work while activity table locked',ok(resp) and any(v['id']==cached for v in views) and duration<3)
    finally:
        with blocking.cursor() as q:q.execute('UNLOCK TABLES')
        blocking.close()
    check('queued claim persists after SQL lock released',wait(lambda:len(coupons(cached,cached_user))==1))
    unlimited,_=create('无限量',stock=0);ux=user()
    check('unlimited activity displays null remaining count',next(v for v in listed() if v['id']==unlimited)['remainNum'] is None)
    check('unlimited activity still limits each user once',ok(claim(unlimited,ux)) and wait(lambda:len(coupons(unlimited,ux))==1) and not ok(claim(unlimited,ux)) and stock(unlimited)==0)
    fail,_=create('事务回滚',stock=2);fu=user()
    sql("CREATE TRIGGER `jzo2o-market`.`"+trigger+"` BEFORE UPDATE ON `jzo2o-market`.activity FOR EACH ROW BEGIN IF OLD.id="+fail+" AND NEW.stock_num<OLD.stock_num THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='chapter08 isolated rollback'; END IF; END")
    check('claim accepted while database synchronization fails',ok(claim(fail,fu)))
    synchronize();time.sleep(2)
    check('failed transaction rolls back coupon receipt and stock',RC.hexists(pending_key(fail),field(fail,fu)) and not coupons(fail,fu) and stock(fail)==2 and not sql('SELECT * FROM `jzo2o-market`.coupon_claim_receipt WHERE activity_id=%s AND user_id=%s',(fail,fu)))
    check('failed claim remains in course queue for next scheduler run',RC.hexists(pending_key(fail),field(fail,fu)))
    sql('DROP TRIGGER `jzo2o-market`.`'+trigger+'`')
    check('later XXL run retries the retained claim successfully',wait(lambda:len(coupons(fail,fu))==1) and stock(fail)==1)
    bad,_=create('异常类型',stock=2);bu=user();metadata=RC.hgetall(meta_key(bad));RC.delete(meta_key(bad));RC.set(meta_key(bad),'wrong-type')
    try:
        check('Lua validates wrong key types before any writes',claim(bad,bu)[0]==503 and RC.hget(stock_key(bad),bad)=='2' and not RC.hexists(users_key(bad),str(bu)))
    finally:
        RC.delete(meta_key(bad));RC.hset(meta_key(bad),mapping=metadata)
    revoke,_=create('撤销',stock=2);ru=user();data(api('POST','/market/operation/activity/revoke/'+revoke,role=4))
    check('revocation immediately blocks cached claims',claim(revoke,ru)[0]==409 and all(v['id']!=revoke for v in listed()))
    # A stale status=1 snapshot is classified by time, without a DB status refresh.
    raw=json.loads(RC.get('ACTIVITY:LIST'));now=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).replace(tzinfo=None)
    target=next(v for v in raw if str(v['id'])==cached);target['status']=1
    RC.set('ACTIVITY:LIST',json.dumps(raw,ensure_ascii=False))
    check('stale waiting status recomputed from current time',any(v['id']==cached and v['status']==2 for v in listed()))
    meta=meta_key(cached);original=RC.hget(meta,'end');RC.hset(meta,'end',int(time.time())-1)
    check('Lua independently rejects ended activity',claim(cached,user())[0]==409);RC.hset(meta,'end',original)
    jobrows=sql("SELECT executor_handler FROM `xxl_job_2.3.1`.xxl_job_info WHERE job_group=15 AND executor_handler IN('activityPreheat','seizeCouponSyncJob') AND trigger_status=1")
    check('both chapter 8 XXL jobs enabled',len(jobrows)==2)
    report['passed']=True
finally:
    try:cleanup()
    finally:
        (ROOT/'.runtime/chapter08-live-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        DB.close();RC.close()
