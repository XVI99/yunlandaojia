"""Live verification of the imported jzo2o-market service, using isolated disposable fixtures."""
import base64, concurrent.futures, datetime as dt, hashlib, hmac, json, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql, requests, yaml, redis

BASE='http://127.0.0.1:11510/market'
REPORT=ROOT/'.runtime/chapter07-market-live-results.json'
def main():
    c=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf8'))
    backup=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
    admin=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in backup['pageItems'] if x['dataId']=='shared-mysql.yaml')
    jobs=next(yaml.safe_load(x['content'])['xxl-job'] for x in backup['pageItems'] if x['dataId']=='shared-xxl-job.yaml')
    jobdefs=json.loads((ROOT/'.runtime/chapter07-market-jobs.json').read_text(encoding='utf8'))
    db=pymysql.connect(host=c['INFRA_HOST'],user=admin['username'],password=str(admin['password']),
        database='jzo2o-market',autocommit=True,cursorclass=pymysql.cursors.DictCursor)
    prefix='导入验收'+str(int(time.time()))[-7:]
    activity_ids=[]; coupon_ids=[]; writeoff_ids=[]; results=[]
    rc=redis.Redis(host=c['INFRA_HOST'],port=int(c.get('REDIS_PORT',6380)),password=c['REDIS_PASSWORD'],db=8,decode_responses=True)
    trigger='chapter07_market_rollback'
    def sql(query,args=()):
        with db.cursor() as q:
            q.execute(query,args); return q.fetchall()
    def check(name,value):
        passed=bool(value);results.append({'name':name,'passed':passed})
        print(('PASS ' if passed else 'FAIL ')+name,flush=True)
        if not passed: raise AssertionError(name)
    def token(role=4,expired=False):
        enc=lambda value:base64.urlsafe_b64encode(json.dumps(value,separators=(',',':')).encode()).rstrip(b'=').decode()
        parts=enc({'alg':'HS256','typ':'JWT'})+'.'+enc({'user':{'id':90000001,'userType':role,'name':base64.b64encode('验收运营'.encode()).decode()},'exp':int(time.time())+(-60 if expired else 3600)})
        return parts+'.'+base64.urlsafe_b64encode(hmac.new(c['COURSE_OPERATION_JWT_KEY'].encode(),parts.encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
    auth={'Authorization':token()}
    def call(method,path,body=None,params=None,headers=None):
        r=requests.request(method,BASE+path,json=body,params=params,headers=auth if headers is None else headers,timeout=20)
        return r,r.json()
    def ok(value): return value[0].status_code==200 and value[1].get('code')==200
    def now():return sql('SELECT NOW() AS now')[0]['now']
    def form(suffix,**extra):
        clock=now()
        value={'name':prefix+suffix,'type':1,'amountCondition':100,'discountAmount':20,'validityDays':7,
            'totalNum':10,'distributeStartTime':(clock+dt.timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S'),
            'distributeEndTime':(clock+dt.timedelta(days=1)).strftime('%Y-%m-%d %H:%M:%S')}
        value.update(extra);return value
    def create(name,**extra):
        body=form(name,**extra);resp=call('POST','/operation/activity/save',body)
        if not ok(resp):raise AssertionError('create failed: '+json.dumps(resp[1],ensure_ascii=False))
        aid=sql('SELECT id FROM activity WHERE name=%s',(body['name'],))[0]['id']
        activity_ids.append(aid);return aid,body
    def status(aid):return sql('SELECT status FROM activity WHERE id=%s',(aid,))[0]['status']
    def coupon(aid,idx,state=1,expired=False):
        cid=8000000000000000+int(time.time()*1000)%1000000000*100+idx
        coupon_ids.append(cid)
        sql("""INSERT INTO coupon(id,name,user_id,user_name,user_phone,activity_id,type,amount_condition,
                discount_amount,validity_time,status) VALUES(%s,%s,%s,'验收用户','13000000000',%s,1,100,20,
                DATE_ADD(NOW(),INTERVAL %s DAY),%s)""",(cid,prefix,90000100+idx,aid,-1 if expired else 7,state))
        return cid
    def run_job(handler):
        item=next(j for j in jobdefs['jobs'] if j['handler']==handler)
        logid=int(time.time()*1000)%2000000000
        data={'jobId':item['id'],'executorHandler':handler,'executorParams':'','executorBlockStrategy':'SERIAL_EXECUTION',
              'executorTimeout':60,'logId':logid,'logDateTime':int(time.time()*1000),'glueType':'BEAN',
              'glueSource':'','glueUpdatetime':0,'broadcastIndex':0,'broadcastTotal':1}
        response=requests.post('http://127.0.0.1:11511/run',json=data,
            headers={'XXL-JOB-ACCESS-TOKEN':jobs['access-token']},timeout=15)
        check(handler+' executor accepted',response.json().get('code')==200)
        return logid
    try:
        check('anonymous rejected',call('GET','/operation/activity/page',headers={})[0].status_code==403)
        check('expired token rejected',call('GET','/operation/activity/page',headers={'Authorization':token(expired=True)})[0].status_code==403)
        check('non operator rejected',call('GET','/operation/activity/page',headers={'Authorization':token(role=1)})[0].status_code==403)
        aid,body=create('A')
        check('created in imported course table',status(aid)==1)
        check('stock and authenticated audit identity',sql('SELECT stock_num,create_by FROM activity WHERE id=%s',(aid,))[0]=={'stock_num':10,'create_by':90000001})
        detail=call('GET','/operation/activity/'+str(aid))
        check('detail and empty statistics',ok(detail) and detail[1]['data']['receiveNum']==0 and detail[1]['data']['writeOffNum']==0)
        check('long IDs returned without precision loss',detail[1]['data']['id']==str(aid))
        filtered=call('GET','/operation/activity/page',params={'id':aid,'name':prefix,'type':1,'status':1})
        check('combined activity filters',ok(filtered) and int(filtered[1]['data']['total'])==1)
        beyond=call('GET','/operation/activity/page',params={'id':aid,'pageNo':999,'pageSize':2})
        check('empty page retains total and pages',ok(beyond) and int(beyond[1]['data']['total'])==1 and beyond[1]['data']['list']==[])
        check('sort SQL injection rejected',not ok(call('GET','/operation/activity/page',params={'orderBy1':'id desc; drop table coupon'})))
        check('invalid page rejected',not ok(call('GET','/operation/activity/page',params={'pageSize':0})))
        edited={**body,'id':str(aid),'totalNum':25}
        check('future activity can be edited',ok(call('POST','/operation/activity/save',edited)) and sql('SELECT stock_num FROM activity WHERE id=%s',(aid,))[0]['stock_num']==25)
        # Verify forwarded user headers cannot override the signed identity.
        forged={**auth,'user-info':base64.b64encode(json.dumps({'id':111,'userType':4}).encode()).decode()}
        check('forged gateway identity ignored',ok(call('POST','/operation/activity/save',edited,headers=forged)) and sql('SELECT update_by FROM activity WHERE id=%s',(aid,))[0]['update_by']==90000001)
        discount,_=create('折',type=2,discountRate=8,discountAmount=None,totalNum=0)
        d=call('GET','/operation/activity/'+str(discount))
        check('8折 API to 80 storage roundtrip',ok(d) and d[1]['data']['discountRate']==8 and sql('SELECT discount_rate,stock_num FROM activity WHERE id=%s',(discount,))[0]=={'discount_rate':80,'stock_num':0})
        bads=[{'name':''},{'type':3},{'amountCondition':-1},{'discountAmount':0},{'validityDays':0},
            {'validityDays':None},{'totalNum':-1},{'type':2,'discountRate':0},
            {'type':2,'discountRate':10},{'distributeStartTime':None},
            {'distributeEndTime':body['distributeStartTime']}]
        for index,bad in enumerate(bads):
            check('invalid activity input '+str(index+1),not ok(call('POST','/operation/activity/save',form('坏',**bad))))
        sql('UPDATE activity SET distribute_start_time=DATE_SUB(NOW(),INTERVAL 1 HOUR) WHERE id=%s',(aid,))
        check('stale pending status cannot reset running activity',not ok(call('POST','/operation/activity/save',edited)))
        sql('UPDATE activity SET status=2 WHERE id=%s',(aid,))
        check('running activity edit rejected',not ok(call('POST','/operation/activity/save',edited)))
        c1=coupon(aid,1);c2=coupon(aid,2,state=2);c3=coupon(aid,3,expired=True)
        wid=c2+100;writeoff_ids.append(wid)
        sql('INSERT INTO coupon_write_off(id,coupon_id,user_id,orders_id,activity_id,write_off_time) VALUES(%s,%s,90000102,12345,%s,NOW())',(wid,c2,aid))
        stats=call('GET','/operation/activity/'+str(aid))[1]['data']
        check('actual coupon and writeoff statistics',stats['receiveNum']==3 and stats['writeOffNum']==1)
        records=call('GET','/operation/coupon/page',params={'activityId':aid,'pageSize':2,'pageNo':2})
        check('claim record pagination',ok(records) and int(records[1]['data']['total'])==3 and len(records[1]['data']['list'])==1)
        check('activity ID required for claim records',not ok(call('GET','/operation/coupon/page')))
        # The conditional failure affects only our disposable activity.
        sql('CREATE TRIGGER '+trigger+" BEFORE UPDATE ON coupon FOR EACH ROW BEGIN IF OLD.activity_id="+str(aid)+" AND NEW.status=4 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='isolated rollback verification'; END IF; END")
        failed=call('POST','/operation/activity/revoke/'+str(aid))
        check('coupon failure rolls back activity revocation',not ok(failed) and status(aid)==2)
        check('coupon remains unchanged after rollback',sql('SELECT status FROM coupon WHERE id=%s',(c1,))[0]['status']==1)
        sql('DROP TRIGGER '+trigger)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            answers=list(pool.map(lambda _:call('POST','/operation/activity/revoke/'+str(aid)),range(2)))
        check('concurrent revocation has one successful transition',sum(ok(x) for x in answers)==1 and status(aid)==4)
        states=sql('SELECT status FROM coupon WHERE activity_id=%s ORDER BY id',(aid,))
        check('revocation voids unused and preserves used coupons',[r['status'] for r in states]==[4,2,4])
        start,_=create('启');end,_=create('止');dead,_=create('废')
        sql('UPDATE activity SET distribute_start_time=DATE_SUB(NOW(),INTERVAL 1 HOUR) WHERE id=%s',(start,))
        sql('UPDATE activity SET distribute_end_time=DATE_SUB(NOW(),INTERVAL 1 SECOND) WHERE id=%s',(end,))
        sql('UPDATE activity SET status=4 WHERE id=%s',(dead,))
        ec=coupon(start,10,expired=True);uc=coupon(start,11,state=2,expired=True);vc=coupon(start,12,state=4,expired=True)
        logs=[run_job('updateActivityStatus'),run_job('processExpireCoupon')]
        limit=time.time()+20
        while time.time()<limit:
            if status(start)==2 and status(end)==3 and sql('SELECT status FROM coupon WHERE id=%s',(ec,))[0]['status']==3:break
            time.sleep(.5)
        check('XXL handler starts eligible activity',status(start)==2)
        check('XXL handler expires ended activity',status(end)==3)
        check('XXL handler never reactivates voided activity',status(dead)==4)
        check('XXL handler expires only unused coupon',sql('SELECT status FROM coupon WHERE id IN (%s,%s,%s) ORDER BY id',(ec,uc,vc))==[{'status':3},{'status':2},{'status':4}])
        for logid in logs:
            response=requests.post('http://127.0.0.1:11511/log',json={'logDateTim':int(time.time()*1000),'logId':logid,'fromLineNum':1},
                headers={'XXL-JOB-ACCESS-TOKEN':jobs['access-token']},timeout=15).json()
            check('executor completion log '+str(logid),response.get('code')==200 and 'handleCode=200' in response.get('content',{}).get('logContent',''))
    finally:
        sql('DROP TRIGGER IF EXISTS '+trigger)
        for table,ids in [('coupon_write_off',writeoff_ids),('coupon',coupon_ids),('activity',activity_ids)]:
            if ids:sql('DELETE FROM '+table+' WHERE id IN ('+','.join(['%s']*len(ids))+')',tuple(ids))
        for aid in activity_ids:
            keys=list(rc.scan_iter('course:coupon:{'+str(aid)+'}:*'))
            if keys:rc.delete(*keys)
            rc.srem('course:coupon:active',aid)
        cleaned=not sql('SELECT id FROM activity WHERE name LIKE %s',(prefix+'%',))
        REPORT.write_text(json.dumps({'service':'jzo2o-market','port':11510,'checks':results,
            'passed':sum(x['passed'] for x in results),'total':len(results),'fixtures_cleaned':cleaned,'activities':activity_ids},ensure_ascii=False,indent=2),encoding='utf8')
        db.close()
        rc.close()
        print('Fixtures cleaned:',cleaned)
    print(str(len(results))+'/'+str(len(results))+' passed')

if __name__=='__main__':main()
