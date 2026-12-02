"""Real OSS upload and private image round-trip, using generated non-personal image data."""
import chapter11_live as t
import json,secrets,time,hmac,hashlib,base64,urllib.parse
from PIL import Image
import yaml
p=t.ROOT/'.runtime/oss-live-image.png';Image.new('RGB',(80,50),'#48aacc').save(p)
checks=[];uid=None

def check(name,result):
 checks.append({'name':name,'passed':bool(result)});print(('PASS ' if result else 'FAIL ')+name,flush=True)
 if not result:raise AssertionError(name)
try:
 phone='139'+str(secrets.randbelow(100000000)).zfill(8)
 t.data(t.api('POST','/publics/sms-code/send',json={'phone':phone,'bussinessType':3}))
 token=t.data(t.api('POST','/customer/open/login/worker',json={'phone':phone,'userType':2,'veriryCode':'123456'}))['token']
 uid=t.sql('SELECT id FROM serve_provider WHERE phone=%s',(phone,))[0]['id']
 with p.open('rb') as f:r=t.api('POST','/publics/storage/upload',token,files={'file':('probe.png',f,'image/png')})
 url=t.data(r)['url'];check('gateway uploads a real image to private OSS',bool(url))
 (t.ROOT/'.runtime/oss-live-preview-url.txt').write_text(url,encoding='utf8')
 image=t.requests.get(url,timeout=30);check('private image preview returns identical bytes',image.status_code==200 and image.content==p.read_bytes() and image.headers.get('Content-Type','').startswith('image/'))
 parsed=urllib.parse.urlparse(url);q=urllib.parse.parse_qs(parsed.query);key=parsed.path.rsplit('/',1)[-1]
 altered=url.replace(q['signature'][0],'invalid');check('tampered preview signature is rejected',t.requests.get(altered,timeout=15).status_code==403)
 settings=yaml.safe_load((t.ROOT/'.runtime/oss-local.yml').read_text(encoding='utf8'))['ali']['oss'];expires=int(time.time())-10
 sig=base64.urlsafe_b64encode(hmac.new(settings['accessKeySecret'].encode(),(settings['bucketName']+'/'+key+'\n'+str(expires)).encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
 expired=urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode({'expires':expires,'signature':sig})))
 check('expired preview signature is rejected',t.requests.get(expired,timeout=15).status_code==403)
 # Store an expired but originally authentic reference. GET must renew its access signature.
 bank={'name':'OSS live fixture','bankName':'中国工商银行','province':'北京','city':'北京市','district':'海淀区','branch':'测试支行','account':'6222020000000000000','accountCertification':expired}
 t.data(t.api('POST','/customer/worker/bank-account',token,json=bank));stored=t.sql('SELECT account_certification FROM bank_account WHERE id=%s',(uid,))[0]['account_certification']
 check('account saves image reference to MySQL',stored=='oss://'+settings['bucketName']+'/'+key and len(stored)<100)
 saved=t.data(t.api('GET','/customer/worker/bank-account/currentUserBankAccount',token));renewed=saved['accountCertification'];check('reopening account renews expired private image URL',renewed!=expired and t.requests.get(renewed,timeout=30).content==p.read_bytes())
 cert={'name':'OSS live fixture','idCardNo':'110101199001010011','frontImg':url,'backImg':url,'certificationMaterial':url}
 t.data(t.api('POST','/customer/worker/worker-certification-audit',token,json=cert))
 page=t.data(t.api('GET','/customer/operation/worker-certification-audit/page',t.jwt(1,4),params={'name':'OSS live fixture','pageNo':1,'pageSize':10}))
 row=next(x for x in page['list'] if str(x['serveProviderId'])==str(uid));check('operations audit displays private certification images',all(t.requests.get(row[k],timeout=30).content==p.read_bytes() for k in ['frontImg','backImg','certificationMaterial']))
 # Unsigned object access must still be forbidden at OSS; no bucket ACL changes.
 anonymous=t.requests.get('https://'+settings['endpoint']+'/'+key,headers={'Host':settings['bucketName']+'.'+settings['endpoint']},timeout=20)
 check('OSS object remains private',anonymous.status_code==403)
 for extension in ['bad.exe']:
  with p.open('rb') as f:r=t.api('POST','/publics/storage/upload',token,files={'file':(extension,f,'application/octet-stream')})
  check('non-image extension rejected',not t.good(r))
 (t.ROOT/'.runtime/oss-live-verification.json').write_text(json.dumps({'passed':True,'checks':checks,'testObjectKey':key},indent=2),encoding='utf8')
 (t.ROOT/'.runtime/oss-browser-fixture.json').write_text(json.dumps({'id':str(uid),'token':token,'url':renewed,'objectKey':key}),encoding='utf8')
 print('PASSED',len(checks),'checks')
except Exception:
 if uid:t.cleanup([uid])
 raise
