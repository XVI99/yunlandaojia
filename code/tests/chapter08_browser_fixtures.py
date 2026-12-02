"""Private browser-state preparation, isolated fixtures and post-UI database verification."""
import base64,datetime as dt,hashlib,hmac,json,secrets,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
sys.stdout.reconfigure(encoding='utf8')
import pymysql,requests,redis,yaml
C=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf8'))
B=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
A=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in B['pageItems'] if x['dataId']=='shared-mysql.yaml')
DB=pymysql.connect(host=C['INFRA_HOST'],user=A['username'],password=str(A['password']),autocommit=True,cursorclass=pymysql.cursors.DictCursor)
RC=redis.Redis(host=C['INFRA_HOST'],port=int(C.get('REDIS_PORT',6380)),password=C['REDIS_PASSWORD'],db=8,decode_responses=True)
FILE=ROOT/'.runtime/chapter08-browser-results.json'
def sql(s,args=()):
    with DB.cursor() as q:q.execute(s,args);return q.fetchall() if q.description else q.rowcount
def token(u,role):
    enc=lambda v:base64.urlsafe_b64encode(json.dumps(v,separators=(',',':')).encode()).rstrip(b'=').decode()
    s=enc({'alg':'HS256','typ':'JWT'})+'.'+enc({'user':{'id':u,'userType':role,'name':'browser'},'exp':int(time.time())+7200})
    k=C['COURSE_OPERATION_JWT_KEY' if role==4 else 'COURSE_CUSTOMER_JWT_KEY']
    return s+'.'+base64.urlsafe_b64encode(hmac.new(k.encode(),s.encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
def create(name,start,total):
    now=sql('SELECT NOW() n')[0]['n']
    form={'name':name,'type':1,'amountCondition':0,'discountAmount':20,'totalNum':total,'validityDays':7,
        'distributeStartTime':(now+dt.timedelta(seconds=start)).strftime('%Y-%m-%d %H:%M:%S'),
        'distributeEndTime':(now+dt.timedelta(days=3)).strftime('%Y-%m-%d %H:%M:%S')}
    r=requests.post('http://127.0.0.1:11500/market/operation/activity/save',headers={'Authorization':token(8799999100,4)},json=form,timeout=30)
    assert r.status_code==200 and r.json()['code']==200
    return str(sql('SELECT id FROM `jzo2o-market`.activity WHERE name=%s',(name,))[0]['id'])
try:
    if sys.argv[1]=='setup':
        u=8_900_000_000+secrets.randbelow(10_000_000);tag='第八章页面验收'+str(u)
        assert not sql('SELECT id FROM `jzo2o-customer`.common_user WHERE id=%s',(u,))
        sql("INSERT INTO `jzo2o-customer`.common_user(id,nickname,phone,status,is_deleted) VALUES(%s,%s,'13000000000',1,0)",(u,tag))
        report={'user':u,'tag':tag,'activities':[],'checks':{}}
        FILE.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        for i in range(12):
            report['activities'].append(create(tag+('%02d'%i),-120+i,100))
            FILE.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        report['upcoming']=create(tag+'预告',86400,50);report['activities'].append(report['upcoming'])
        FILE.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        state={'cookies':[],'origins':[{'origin':'http://127.0.0.1:5175','localStorage':[{'name':'token','value':token(u,1)}]}]}
        (ROOT/'.runtime/chapter08-browser-state.json').write_text(json.dumps(state),encoding='utf8')
        print('Prepared 12 ongoing and one upcoming activity; private browser identity saved.')
    elif sys.argv[1]=='verify':
        r=json.loads(FILE.read_text(encoding='utf8'))
        coupons=sql('SELECT id,activity_id,user_name FROM `jzo2o-market`.coupon WHERE user_id=%s',(r['user'],))
        assert len(coupons)==1 and coupons[0]['user_name']==r['tag']
        r['coupon']=str(coupons[0]['id']);r['claimed_activity']=str(coupons[0]['activity_id'])
        r['checks']['ui_claim_created_one_real_coupon']=True
        r['checks']['ui_activity_stock_decremented']=sql('SELECT stock_num FROM `jzo2o-market`.activity WHERE id=%s',(r['claimed_activity'],))[0]['stock_num']==99
        FILE.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf8')
        print('Browser claim verified in course database: one coupon, remaining stock 99.')
    elif sys.argv[1]=='cleanup':
        r=json.loads(FILE.read_text(encoding='utf8'))
        for a in r['activities']:
            for t in ['coupon_claim_receipt','coupon_reservation','coupon_write_off','coupon']:sql('DELETE FROM `jzo2o-market`.'+t+' WHERE activity_id=%s',(a,))
            sql('DELETE FROM `jzo2o-market`.activity WHERE id=%s AND name LIKE %s',(a,r['tag']+'%'))
            keys=list(RC.scan_iter('course:coupon:{'+a+'}:*'))
            if keys:RC.delete(*keys)
            RC.srem('course:coupon:active',a)
        sql('DELETE FROM `jzo2o-customer`.common_user WHERE id=%s AND nickname=%s',(r['user'],r['tag']))
        r['fixtures_cleaned']=True;FILE.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf8')
        print('Removed only named browser fixtures; existing user data retained.')
finally:DB.close();RC.close()
