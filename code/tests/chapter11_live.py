"""Chapter 11 gateway integration: disposable providers, bank accounts and manual certification."""
import sys,json,time,secrets,base64,hashlib,hmac,concurrent.futures
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import requests,pymysql,yaml
sys.stdout.reconfigure(encoding='utf8')
C=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf-8-sig'))
B=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf-8-sig'))
A=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in B['pageItems'] if x['dataId']=='shared-mysql.yaml')
DB=pymysql.connect(host=C['INFRA_HOST'],user=A['username'],password=str(A['password']),database='jzo2o-customer',autocommit=True,cursorclass=pymysql.cursors.DictCursor)
TAG='chapter11-'+secrets.token_hex(4); checks=[];providers=[];phones=[];sessions={}
def sql(q,args=()):
 with DB.cursor() as c:
  c.execute(q,args);return list(c.fetchall()) if c.description else c.rowcount
def jwt(uid,role):
 enc=lambda x:base64.urlsafe_b64encode(json.dumps(x,separators=(',',':')).encode()).rstrip(b'=').decode()
 s=enc({'alg':'HS256','typ':'JWT'})+'.'+enc({'user':{'id':uid,'userType':role,'name':base64.b64encode(TAG.encode()).decode()},'exp':int(time.time())+7200})
 key=C['COURSE_OPERATION_JWT_KEY' if role==4 else 'COURSE_CUSTOMER_JWT_KEY']
 return s+'.'+base64.urlsafe_b64encode(hmac.new(key.encode(),s.encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
def api(method,path,token=None,**kw):
 return requests.request(method,'http://127.0.0.1:11500'+path,headers={'Authorization':token or ''},timeout=40,**kw)
def good(r):
 try:return r.status_code==200 and r.json().get('code')==200
 except ValueError:return False
def data(r):
 if not good(r):raise AssertionError('HTTP '+str(r.status_code)+' '+str(r.json().get('msg')))
 return r.json().get('data')
def check(name,result):
 checks.append({'name':name,'passed':bool(result)});print(('PASS ' if result else 'FAIL ')+name,flush=True)
 if not result:raise AssertionError(name)
def run(keep=False):
 operator=jwt(1,4); completed=False
 try:
  for role,typ in [('worker',2),('agency',3)]:
   phone='139'+str(secrets.randbelow(100000000)).zfill(8);phones.append(phone)
   data(api('POST','/publics/sms-code/send',json={'phone':phone,'bussinessType':3 if typ==2 else 1}))
   if typ==3:data(api('POST','/customer/open/serve-provider/institution/register',json={'phone':phone,'password':'Chapter11test!','verifyCode':'123456'}))
   login={'phone':phone,'userType':typ, 'veriryCode':'123456','password':'Chapter11test!'}
   token=data(api('POST','/customer/open/login/worker',json=login))['token']
   uid=sql('SELECT id FROM serve_provider WHERE phone=%s',(phone,))[0]['id'];providers.append(uid);sessions[role]={'token':token,'id':str(uid)}
   check(role+' actual login and provider initialization',bool(sql('SELECT id FROM serve_provider_settings WHERE id=%s',(uid,))))
   if typ==2:check('SMS code cannot be reused',not good(api('POST','/customer/open/login/worker',json=login)))
   prefix='/customer/'+role
   check(role+' initial certification status',data(api('GET',prefix+'/serve-settings/status',token))['certificationStatus']==0)
   check(role+' cannot enable pickup before setup',not good(api('PUT',prefix+'/serve-settings/pick-up',token,json={'canPickUp':1})))
   bank={'id':1,'type':1,'name':TAG,'bankName':'测试银行','province':'北京市','city':'北京市','district':'海淀区','branch':'测试支行','account':'6222020000000000000','accountCertification':'https://example.invalid/bank.png'}
   check(role+' reject incomplete bank account',not good(api('POST',prefix+'/bank-account',token,json={})))
   data(api('POST',prefix+'/bank-account',token,json=bank));bank['branch']='更新支行';data(api('POST',prefix+'/bank-account',token,json=bank))
   mine=data(api('GET',prefix+'/bank-account/currentUserBankAccount',token))
   check(role+' bank upsert uses authenticated identity',str(mine['id'])==str(uid) and mine['type']==typ and mine['branch']=='更新支行' and sql('SELECT COUNT(*) n FROM bank_account WHERE id=%s',(uid,))[0]['n']==1)
   check(role+' operations can read bank account',data(api('GET','/customer/operation/bank-account/'+str(uid),operator))['branch']=='更新支行')
   payload={'serveProviderId':1,'name':TAG,'idCardNo':'110101199001010011','frontImg':'https://example.invalid/front.png','backImg':'https://example.invalid/back.png','certificationMaterial':'https://example.invalid/material.png'} if typ==2 else {'serveProviderId':1,'name':TAG,'idNumber':'911101010000000000','legalPersonName':'测试法人','legalPersonIdCardNo':'110101199001010011','businessLicense':'https://example.invalid/license.png'}
   path=prefix+'/'+role+'-certification-audit';op='/customer/operation/'+role+'-certification-audit'
   check(role+' reject empty certification',not good(api('POST',path,token,json={})))
   with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:responses=list(pool.map(lambda _:api('POST',path,token,json=payload),range(2)))
   check(role+' concurrent submissions create one pending application',sum(map(good,responses))==1)
   rows=sql('SELECT * FROM '+role+'_certification_audit WHERE serve_provider_id=%s ORDER BY id',(uid,));aid=str(rows[-1]['id'])
   check(role+' request cannot impersonate another provider',len(rows)==1 and rows[0]['certification_status']==1)
   page=data(api('GET',op+'/page',operator,params={'name':TAG,'auditStatus':0,'pageNo':1,'pageSize':10}))
   check(role+' pending audit page and filters',int(page['total'])==1 and str(page['list'][0]['id'])==aid)
   check(role+' provider cannot read operations audit list',not good(api('GET',op+'/page',token)))
   check(role+' provider cannot audit',not good(api('PUT',op+'/audit/'+aid,token,params={'certificationStatus':2})))
   check(role+' reject requires reason',not good(api('PUT',op+'/audit/'+aid,operator,params={'certificationStatus':3})))
   check(role+' reject invalid audit status',not good(api('PUT',op+'/audit/'+aid,operator,params={'certificationStatus':9})))
   data(api('PUT',op+'/audit/'+aid,operator,params={'certificationStatus':3,'rejectReason':'照片不清晰'}))
   check(role+' rejection updates current status and reason',data(api('GET',path+'/rejectReason',token))['rejectReason']=='照片不清晰' and data(api('GET',prefix+'/serve-settings/status',token))['certificationStatus']==3)
   check(role+' reviewed application cannot be approved again',not good(api('PUT',op+'/audit/'+aid,operator,params={'certificationStatus':2})))
   data(api('POST',path,token,json=payload));rows=sql('SELECT * FROM '+role+'_certification_audit WHERE serve_provider_id=%s ORDER BY id',(uid,));aid=str(rows[-1]['id'])
   check(role+' resubmission retains audit history',len(rows)==2 and rows[0]['certification_status']==3 and rows[1]['certification_status']==1)
   with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:responses=list(pool.map(lambda _:api('PUT',op+'/audit/'+aid,operator,params={'certificationStatus':2}),range(2)))
   check(role+' concurrent audit only succeeds once',sum(map(good,responses))==1)
   current=sql('SELECT * FROM '+role+'_certification WHERE id=%s',(uid,))[0]
   check(role+' approval persists current certification and auditor',current['certification_status']==2 and current['certification_time'] is not None and sql('SELECT auditor_id FROM '+role+'_certification_audit WHERE id=%s',(aid,))[0]['auditor_id']==1)
   check(role+' approved provider cannot submit again',not good(api('POST',path,token,json=payload)))
   check(role+' approved current application has no rejection reason',data(api('GET',path+'/rejectReason',token))['rejectReason'] in (None,''))
   check(role+' malformed coordinates rejected',not good(api('PUT',prefix+'/serve-settings/serve-scope',token,json={'cityCode':'010','cityName':'北京','location':'NaN,999','intentionScope':'测试范围'})))
   data(api('PUT',prefix+'/serve-settings/serve-scope',token,json={'cityCode':'010','cityName':'北京','location':'116.4,39.9','intentionScope':'测试范围'}))
   category=data(api('GET',prefix+'/serve-skill/category',token));item=next((dict(serveTypeId=c['serveTypeId'],serveItemId=i['serveItemId']) for c in category for i in c['serveSkillItemResDTOList']),None);assert item
   data(api('POST',prefix+'/serve-skill/batchUpsert',token,json=[item]))
   check(role+' skill update affects only current provider',sql('SELECT have_skill FROM serve_provider_settings WHERE id=%s',(uid,))[0]['have_skill']==1)
   data(api('PUT',prefix+'/serve-settings/pick-up',token,json={'canPickUp':1}))
   check(role+' ready provider can enable pickup',data(api('GET',prefix+'/serve-settings/status',token))['canPickUp'] is True)
   data(api('PUT',prefix+'/serve-settings/pick-up',token,json={'canPickUp':0}));check(role+' pickup can be disabled',data(api('GET',prefix+'/serve-settings/status',token))['canPickUp'] is False)
  check('anonymous bank access rejected',not good(api('GET','/customer/worker/bank-account/currentUserBankAccount')))
  report={'passed':True,'checks':checks,'tag':TAG};(ROOT/'.runtime/chapter11-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
  if keep:(ROOT/'.runtime/chapter11-browser-fixture.json').write_text(json.dumps({'providers':providers,'phones':phones,'sessions':sessions,'tag':TAG}),encoding='utf8')
  completed=True
  print('PASSED',len(checks),'checks')
 finally:
  if not keep or not completed:cleanup(providers)
def cleanup(ids):
 for uid in ids:
  for t,c in [('bank_account','id'),('worker_certification_audit','serve_provider_id'),('agency_certification_audit','serve_provider_id'),('worker_certification','id'),('agency_certification','id'),('serve_skill','serve_provider_id'),('serve_provider_settings','id'),('serve_provider_sync','id'),('serve_provider','id')]:sql('DELETE FROM '+t+' WHERE '+c+'=%s',(uid,))
if __name__=='__main__':run('--keep' in sys.argv)

