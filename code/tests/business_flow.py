"""Exercise original-client contracts using real JWTs, live DB/MQ, and explicit simulated payments."""
import base64,concurrent.futures,datetime as dt,hashlib,hmac,json,time,uuid
from pathlib import Path
import pymysql,requests
ROOT=Path(__file__).resolve().parents[1];C=json.loads((ROOT/'.runtime/runtime.json').read_text());BASE='http://127.0.0.1:11520';RESULTS=[]
USER,OTHER,WORKER,AGENCY,STAFF=9911001,9911002,9922001,9923000,9923001
def token(id,type,expired=False):
    enc=lambda b:base64.urlsafe_b64encode(b).rstrip(b'=')
    head=enc(b'{"alg":"HS256","typ":"JWT"}')
    body=enc(json.dumps({'user':{'id':id,'userType':type,'name':'test'},'exp':int(time.time())+(-5 if expired else 3600)}).encode())
    secret=C['COURSE_OPERATION_JWT_KEY' if type==4 else 'COURSE_CUSTOMER_JWT_KEY']
    return (head+b'.'+body+b'.'+enc(hmac.new(secret.encode(),head+b'.'+body,hashlib.sha256).digest())).decode()
def api(method,path,id=USER,role=1,expected=200,**kwargs):
    r=requests.request(method,BASE+path,headers={'Authorization':token(id,role)},timeout=25,**kwargs)
    assert r.status_code==expected,(path,r.status_code,r.text[:700])
    if expected!=200:return r.json()
    value=r.json();assert value.get('code')==200,(path,value);return value['data']
def admin(method,path,**kwargs):
    r=requests.request(method,BASE+path,headers={'Authorization':'Bearer '+C['FULFILLMENT_ADMIN_KEY']},timeout=15,**kwargs);r.raise_for_status();return r.json()
def wait(fn,timeout=45):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        value=fn()
        if value:return value
        time.sleep(.3)
    raise AssertionError('condition timed out')
def record(name,**facts):RESULTS.append({'test':name,'passed':True,**facts});print(name,'PASS',flush=True)
def main():
    db=pymysql.connect(host=C['INFRA_HOST'],user=C['FULFILLMENT_DB_USER'],password=C['FULFILLMENT_DB_PASSWORD'],database='jzo2o-fulfillment',autocommit=True)
    with db.cursor() as cur:
        for user in [USER,OTHER]:cur.execute("INSERT IGNORE INTO f_address_book(id,user_id,name,phone,address,lon,lat) VALUES(%s,%s,'验收测试','00000000000','本地业务验收地址',116.4,39.9)",(user,user))
        cur.execute("INSERT IGNORE INTO f_agency_staff(id,institution_id,name) VALUES(%s,%s,'验收员工')",(STAFF,AGENCY))
    catalog=admin('GET','/api/catalog?city=010');serve=int(catalog[0]['id']);serve2=int(catalog[1]['id'])
    def place(user=USER,coupon=None,service=serve,hours=4):
        body={'serveId':str(service),'addressBookId':user,'purNum':2,'serveStartTime':(dt.datetime.now()+dt.timedelta(hours=hours)).strftime('%Y-%m-%d %H:%M:%S')}
        if coupon:body['couponId']=coupon
        # Distinguish intentional repeat bookings; the front client also sends a stable request key.
        body['requestId']=str(uuid.uuid4())
        return api('POST','/orders-manager/consumer/orders/place',user,json=body)['id']
    def pay(order,user=USER):
        trade=api('PUT',f'/orders-manager/consumer/orders/pay/{order}',user,json={'tradingChannel':'WECHAT_PAY'})
        assert trade['mode']=='SIMULATOR'
        api('POST',f"/trade/consumer/tradings/{trade['tradingOrderNo']}/simulate",user)
        wait(lambda:admin('GET',f'/internal/orders/{order}/evidence')['order']['status']=='READY');return trade['tradingOrderNo']
    invalid=token(USER,1)[:-2]+'xx'
    assert requests.get(BASE+'/orders-manager/consumer/orders/page',headers={'Authorization':invalid}).status_code==403
    assert requests.get(BASE+'/orders-manager/consumer/orders/page',headers={'Authorization':token(USER,1,True)}).status_code==403
    api('GET','/orders-manager/operation/orders/page',expected=403)
    record('jwt_signature_expiry_and_roles')
    activity=api('POST','/market/operation/activity/save',1,4,json={'name':'本地验收满减','totalNum':3,'discountAmount':5,'amountCondition':0,'validityDays':7,'type':1})['id']
    api('POST','/market/consumer/coupon/seize',json={'activityId':activity})
    wait(lambda:any(str(row['activityId'])==str(activity) for row in api('GET','/market/consumer/coupon/my')['list']))
    order=place(coupon=activity)
    before=api('GET',f'/orders-manager/consumer/orders/{order}')
    assert before['ordersStatus']==0 and float(before['discountAmount'])==5 and float(before['realPayAmount'])==float(before['totalAmount'])-5
    api('GET',f'/orders-manager/consumer/orders/{order}',OTHER,expected=403)
    api('POST','/orders-manager/consumer/orders/place',OTHER,json={'serveId':serve,'addressBookId':USER,'purNum':1,'serveStartTime':(dt.datetime.now()+dt.timedelta(days=1)).strftime('%Y-%m-%d %H:%M:%S')},expected=409)
    api('POST','/orders-manager/consumer/orders/place',json={'serveId':serve,'addressBookId':USER,'purNum':1,'serveStartTime':(dt.datetime.now()+dt.timedelta(days=1)).strftime('%Y-%m-%d %H:%M:%S'),'couponId':activity},expected=409)
    record('coupon_reservation_and_order_authorization',discount=5)
    trade=api('PUT',f'/orders-manager/consumer/orders/pay/{order}',json={})['tradingOrderNo']
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:list(pool.map(lambda _:api('POST',f'/trade/consumer/tradings/{trade}/simulate'),range(12)))
    wait(lambda:admin('GET',f'/internal/orders/{order}/evidence')['order']['status']=='READY')
    evidence=admin('GET',f'/internal/orders/{order}/evidence');assert len(evidence['events'])==len(evidence['fulfillment'])==1
    api('POST',f'/trade/consumer/tradings/{trade}/simulate',OTHER,expected=409)
    record('payment_callback_idempotency',callbacks=12,outbox_events=1,mode='SIMULATOR')
    for id,typ,skill,city in [(WORKER,2,serve,'010'),(WORKER+1,2,serve,'0478'),(AGENCY,3,serve2,'010')]:admin('POST',f'/internal/business/providers/{id}?type={typ}',json={'cityCode':city,'serveIds':[str(skill)],'lon':116.4,'lat':39.9,'radiusKm':10,'capacity':3})
    api('POST','/orders-seize/worker',WORKER+1,2,json={'id':order},expected=409)
    pool=api('GET','/orders-seize/worker',WORKER,2);assert any(x['id']==order for x in pool['list'])
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        results=list(executor.map(lambda _:requests.post(BASE+'/orders-seize/worker',headers={'Authorization':token(WORKER,2)},json={'id':order},timeout=25).status_code,range(10)))
    assert results.count(200)==1
    api('POST','/orders-manager/worker/start',WORKER,2,json={'id':order});api('POST','/orders-manager/worker/finish',WORKER,2,json={'id':order})
    record('geo_skill_city_and_competing_acceptance',requests=10,winners=1)
    assert any(x['id']==order for x in api('GET','/orders-history/consumer/orders/list')['list'])
    admin('POST',f'/internal/orders/{order}/archive')
    history=api('GET','/orders-history/consumer/orders/list');assert any(x['id']==order for x in history['list'])
    assert api('GET',f'/orders-history/consumer/orders/{order}')['orderInfo']['ordersStatus']==500
    record('original_history_contract')
    unpaid=place(OTHER);api('PUT','/orders-manager/consumer/orders/cancel',OTHER,json={'id':unpaid,'cancelReason':'取消未付款测试'})
    api('PUT',f'/orders-manager/consumer/orders/pay/{unpaid}',OTHER,json={},expected=409)
    record('unpaid_cancel_prevents_payment')
    refundable=place(OTHER);pay(refundable,OTHER)
    admin('PUT',f'/internal/business/experiments/refunds/{refundable}?enabled=true')
    api('PUT','/orders-manager/consumer/orders/cancel',OTHER,json={'id':refundable,'cancelReason':'退款恢复验证'})
    wait(lambda:admin('GET',f'/internal/business/refunds/{refundable}')[0]['status']=='FAILED',timeout=90)
    admin('PUT',f'/internal/business/experiments/refunds/{refundable}?enabled=false');api('POST',f'/orders-manager/operation/refunds/{refundable}/retry',1,4)
    wait(lambda:admin('GET',f'/internal/business/refunds/{refundable}')[0]['status']=='SUCCESS')
    assert api('GET',f'/orders-manager/consumer/orders/{refundable}',OTHER)['refundStatus']==2
    record('refund_failure_retry_and_compensation',retry_limit=5)
    agency_order=place(OTHER,service=serve2,hours=1);pay(agency_order,OTHER)
    wait(lambda:any(x['id']==agency_order for x in api('GET','/orders-dispatch/agency/queryForPage',AGENCY,3)['list']))
    api('POST','/orders-dispatch/agency/receive',AGENCY,3,json={'id':agency_order})
    api('POST','/orders-manager/agency/start',AGENCY,3,json={'id':agency_order},expected=409)
    api('POST','/orders-manager/agency/allocation',AGENCY,3,json={'id':agency_order,'institutionStaffId':STAFF})
    api('POST','/orders-manager/agency/start',AGENCY,3,json={'id':agency_order});api('POST','/orders-manager/agency/finish',AGENCY,3,json={'id':agency_order})
    assert any(x['id']==agency_order for x in api('GET','/orders-history/worker/orders/list',STAFF,2)['list'])
    admin('POST',f'/internal/orders/{agency_order}/archive')
    assert any(x['id']==agency_order for x in api('GET','/orders-history/worker/orders/list',STAFF,2)['list'])
    record('agency_dispatch_allocation_and_fulfillment')
    output={'generated_at':dt.datetime.now(dt.timezone.utc).isoformat(),'payment_mode':'SIMULATOR','results':RESULTS}
    (ROOT/'.runtime/business-results.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(output,ensure_ascii=False,indent=2));db.close()
if __name__=='__main__':main()
