"""Create short-lived local fixture JWTs for frontend testing; no public login endpoint is added."""
import argparse,base64,hashlib,hmac,json,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('role',choices=['consumer','worker','agency','operation']);args=parser.parse_args()
    role={'consumer':(9911001,1,5175),'worker':(9922001,2,5176),'agency':(9923000,3,6001),'operation':(1,4,3000)}[args.role]
    id,type,port=role;c=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf-8'))
    enc=lambda value:base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip('=')
    body=enc({'alg':'HS256','typ':'JWT'})+'.'+enc({'user':{'id':id,'userType':type,'name':'5pys5Zyw5rWL6K+V'},'exp':int(time.time())+3600})
    key=c['COURSE_OPERATION_JWT_KEY' if type==4 else 'COURSE_CUSTOMER_JWT_KEY']
    token=body+'.'+base64.urlsafe_b64encode(hmac.new(key.encode(),body.encode(),hashlib.sha256).digest()).decode().rstrip('=')
    output=ROOT/'.runtime'/('client-session-'+args.role+'.txt');output.write_text(token,encoding='utf-8')
    print('Local fixture session saved:',output)
    print('Origin:',f'http://127.0.0.1:{port}','localStorage key:','xzb' if type in [3,4] else 'token','expires in 1 hour')
