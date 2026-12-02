"""Chapter 12 live acceptance: real gateway/Canal/MQ/ES/Redis/XXL/three order DBs.

Payment-confirmed orders are explicit independent fixtures, not actual Alipay payments.
The diversion business method is separately covered by OrdersDiversionUnitTest.
"""
import sys,json,time,secrets,datetime as dt,concurrent.futures,argparse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import requests,redis
import chapter11_live as customer
import chapter10_live as orders
sys.stdout.reconfigure(encoding='utf8')
sql=customer.sql;api=customer.api;data=customer.data;good=customer.good
C=customer.C;TAG='chapter12-'+secrets.token_hex(5)
ES='http://'+C['INFRA_HOST']+':9200';RC=orders.RC
checks=[];providers=[];pool_ids=[]
report={'fixture_type':'independent payment-confirmed order fixtures; no real payment claimed','checks':checks,'passed':False}

def check(name,value):
 checks.append({'name':name,'passed':bool(value)});print(('PASS ' if value else 'FAIL ')+name,flush=True)
 if not value:raise AssertionError(name)
def wait(fn,seconds=50):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  if fn():return True
  time.sleep(.3)
 return False
def doc(index,key):
 r=requests.get(ES+'/'+index+'/_doc/'+str(key),timeout=8)
 return r.json().get('_source') if r.status_code==200 else None
def provider(typ=2,skill=True,city='010',lon=116.4,lat=39.9):
 uid=9_700_000_000+secrets.randbelow(20_000_000);providers.append(uid)
 sql('INSERT INTO `jzo2o-customer`.serve_provider(id,code,type,name,phone,status,settings_status,is_deleted) VALUES(%s,%s,%s,%s,%s,0,1,0)',(uid,str(uid),typ,TAG,str(uid).zfill(11)))
 sql('INSERT INTO `jzo2o-customer`.serve_provider_settings(id,city_code,city_name,lon,lat,have_skill,can_pick_up,is_deleted) VALUES(%s,%s,%s,%s,%s,1,1,0)',(uid,city,'验收区域',lon,lat))
 if skill:sql('INSERT INTO `jzo2o-customer`.serve_skill(id,serve_provider_id,serve_provider_type,serve_type_id,serve_item_id,is_delete) VALUES(%s,%s,%s,%s,%s,0)',(uid,uid,typ,service['serve_type_id'],service['serve_item_id']))
 sql('INSERT INTO `jzo2o-customer`.serve_provider_sync(id,serve_item_ids,serve_provider_type,lon,lat,city_code,pick_up,evaluation_score,setting_status,status) VALUES(%s,%s,%s,%s,%s,%s,1,50,1,0)',(uid,json.dumps([int(service['serve_item_id'])] if skill else []),typ,lon,lat,city))
 return {'id':uid,'type':typ,'token':customer.jwt(uid,typ)}
def pool(source,start=None,dispatch=False,item=None,timeout=0):
 uid=orders.users[0];suffix=secrets.randbelow(14_000_000)+1000
 oid=orders.seed(source,uid,suffix,state_code='DISPATCHING',status=100)
 pool_ids.append(oid);start=start or dt.datetime.now().replace(minute=0,second=0,microsecond=0)+dt.timedelta(days=1,hours=2)
 item=item or service['serve_item_id']
 sql('UPDATE '+orders.table(uid,oid)+' SET pay_status=4,pay_time=NOW(),serve_start_time=%s,city_code=\'010\',lon=116.4,lat=39.9,serve_item_id=%s WHERE id=%s',(start,item,oid))
 for i in range(3):
  schema='`jzo2o-orders-'+str(i)+'`.'
  sql('INSERT INTO '+schema+'orders_seize(id,city_code,serve_type_id,serve_type_name,serve_item_id,serve_item_name,serve_item_img,serve_address,orders_amount,serve_start_time,pay_success_time,lon,lat,pur_num,is_time_out,sort_by) VALUES(%s,\'010\',%s,\'家庭服务\',%s,\'课程验收服务\',\'\',%s,10,%s,NOW(),116.4,39.9,1,%s,%s)',(oid,service['serve_type_id'],item,TAG,start,timeout,int(time.time()*1000)))
  if dispatch:sql('INSERT INTO '+schema+'orders_dispatch(id,city_code,serve_type_id,serve_type_name,serve_item_id,serve_item_name,serve_item_img,serve_address,orders_amount,serve_start_time,lon,lat,pur_num,is_transfer_manual) VALUES(%s,\'010\',%s,\'家庭服务\',%s,\'课程验收服务\',\'\',%s,10,%s,116.4,39.9,1,0)',(oid,service['serve_type_id'],item,TAG,start))
 check('Canal projects seize order '+oid,wait(lambda:doc('orders_seize',oid) is not None and RC.hget('ORDERS:RESOURCE:STOCK:{0}',oid)=='1'))
 return oid
def serves(oid):
 return [r for i in range(3) for j in range(3) for r in sql('SELECT * FROM `jzo2o-orders-'+str(i)+'`.orders_serve_'+str(j)+' WHERE orders_id=%s',(oid,))]
def claim(p,oid):return api('POST','/orders-seize/'+('worker' if p['type']==2 else 'agency'),p['token'],json={'id':oid})
def pools_gone(oid):return all(not sql('SELECT id FROM `jzo2o-orders-'+str(i)+'`.'+name+' WHERE id=%s',(oid,)) for i in range(3) for name in ['orders_seize','orders_dispatch'])
def cleanup():
 for oid in pool_ids:
  for i in range(3):
   for table in ['orders_seize','orders_dispatch']:sql('DELETE FROM `jzo2o-orders-'+str(i)+'`.'+table+' WHERE id=%s',(oid,))
  requests.delete(ES+'/orders_seize/_doc/'+oid,timeout=10)
  RC.zrem('ORDERS:DISPATCH:LIST',oid)
  for i in range(10):
   RC.hdel('ORDERS:RESOURCE:STOCK:{'+str(i)+'}',oid)
   RC.hdel('QUEUE:ORDERS:SEIZE:SYNC:{'+str(i)+'}',oid)
 for uid in providers:
  for i in range(3):sql('DELETE FROM `jzo2o-orders-'+str(i)+'`.serve_provider_sync WHERE id=%s',(uid,))
  for table in ['serve_provider_sync','serve_skill','serve_provider_settings','serve_provider']:
   sql('DELETE FROM `jzo2o-customer`.'+table+' WHERE '+('serve_provider_id' if table=='serve_skill' else 'id')+'=%s',(uid,))
  requests.delete(ES+'/serve_provider_info/_doc/'+str(uid),timeout=10)
  RC.hdel('PROVIDER:SERVE_STATE:{0}',str(uid)+'_times',str(uid)+'_num')
 orders.cleanup()

def main():
 global service
 try:
  service=sql('SELECT s.id,s.serve_item_id,si.serve_type_id FROM `jzo2o-foundations`.serve s JOIN `jzo2o-foundations`.serve_item si ON si.id=s.serve_item_id WHERE s.city_code=\'010\' AND s.sale_status=2 LIMIT 1')[0]
  orders.service=service;orders.appointment=(dt.datetime.now()+dt.timedelta(days=1)).strftime('%Y-%m-%d')+' 12:00:00'
  user=orders.user();data(orders.place(user));source=orders.row(user,orders.ids[-1])
  a=provider();b=provider();agency=provider(3);unskilled=provider(skill=False);remote=provider(city='0478')
  check('Customer Canal provider projection',wait(lambda:all(doc('serve_provider_info',p['id']) is not None for p in [a,b,agency,unskilled,remote])))
  oid=pool(source)
  check('Worker can query matching order from ES',wait(lambda:any(str(x['id'])==oid for x in data(api('GET','/orders-seize/worker',a['token']))['ordersSeizes'])))
  check('Unskilled provider cannot see order',not data(api('GET','/orders-seize/worker',unskilled['token']))['ordersSeizes'])
  check('Anonymous seize request is rejected',not good(api('POST','/orders-seize/worker',json={'id':oid})))
  check('Other city provider cannot seize by guessing ID',not good(claim(remote,oid)))
  check('Unskilled provider cannot seize by guessing ID',not good(claim(unskilled,oid)))
  with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:responses=list(executor.map(lambda n:claim(a if n%2==0 else b,oid),range(20)))
  check('20 concurrent claims accept exactly one',sum(good(r) for r in responses)==1)
  check('XXL sync creates exactly one service record',wait(lambda:len(serves(oid))==1))
  record=serves(oid)[0];winner=a if record['serve_provider_id']==a['id'] else b
  check('Worker service links order and customer; source manual',record['user_id']==user and str(record['orders_id'])==oid and record['serve_status']==1 and record['orders_origin_type']==1)
  check('Main order transitions to NO_SERVE',orders.row(user,oid)['orders_status']==200)
  check('All pool copies removed after successful sync',wait(lambda:pools_gone(oid)))
  check('ES and Redis stock removed through CDC',wait(lambda:doc('orders_seize',oid) is None and RC.hget('ORDERS:RESOURCE:STOCK:{0}',oid) is None))
  check('Provider time and count projected back to ES and Redis',wait(lambda:(doc('serve_provider_info',winner['id']) or {}).get('acceptance_num')==1 and RC.hget('PROVIDER:SERVE_STATE:{0}',str(winner['id'])+'_num')=='1'))
  start=record['serve_start_time'];same=pool(source,start=start)
  check('Worker conflicting hour is rejected',not good(claim(winner,same)))
  check('Rejected claim leaves stock intact',RC.hget('ORDERS:RESOURCE:STOCK:{0}',same)=='1')
  RC.hset('PROVIDER:SERVE_STATE:{0}',str(winner['id'])+'_num',10)
  cap=pool(source,start=start+dt.timedelta(hours=3))
  check('Provider at capacity cannot seize another order',not good(claim(winner,cap)))
  RC.hset('PROVIDER:SERVE_STATE:{0}',str(winner['id'])+'_num',1)
  aid=pool(source,start=start+dt.timedelta(hours=1));data(claim(agency,aid))
  check('Agency creates unallocated service record',wait(lambda:len(serves(aid))==1) and serves(aid)[0]['serve_status']==0 and serves(aid)[0]['serve_provider_type']==3)
  # Different future hour avoids the worker's previous accepted service hour.
  did=pool(source,start=dt.datetime.now().replace(minute=0,second=0,microsecond=0)+dt.timedelta(hours=2),dispatch=True,timeout=1)
  check('Automatic dispatch uses the machine-seize flow',wait(lambda:len(serves(did))==1,70) and serves(did)[0]['orders_origin_type']==2)
  check('Dispatch result cleans DB pools and sorted set',wait(lambda:pools_gone(did) and RC.zscore('ORDERS:DISPATCH:LIST',did) is None))
  unmatched=pool(source,start=dt.datetime.now()+dt.timedelta(hours=1),item=9_999_999_999_999,timeout=0)
  check('Near-start job copies seize row into dispatch pool',wait(lambda:bool(sql('SELECT id FROM `jzo2o-orders-0`.orders_dispatch WHERE id=%s',(unmatched,)))))
  check('No-match dispatch sets a future retry score',wait(lambda:(RC.zscore('ORDERS:DISPATCH:LIST',unmatched) or 0)>time.time()*1000+120_000))
  check('Retry interval is three minutes in milliseconds',120_000 < RC.zscore('ORDERS:DISPATCH:LIST',unmatched)-time.time()*1000 < 185_000)
  check('No-match order remains available; no service fabricated',not serves(unmatched) and bool(sql('SELECT id FROM `jzo2o-orders-0`.orders_seize WHERE id=%s',(unmatched,))))
  expired=pool(source)
  for i in range(3):sql('UPDATE `jzo2o-orders-'+str(i)+'`.orders_seize SET serve_start_time=%s WHERE id=%s',(dt.datetime.now()-dt.timedelta(minutes=1),expired))
  check('Expired appointment cannot be seized',not good(claim(a,expired)))
  check('Expiry job cleans the seize pool',wait(lambda:not sql('SELECT id FROM `jzo2o-orders-0`.orders_seize WHERE id=%s',(expired,)),50))
  report['passed']=True
 finally:
  cleanup();report['cleaned']=True;(ROOT/'.runtime/chapter12-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
 print('Chapter12 live checks passed:',len(checks))
if __name__=='__main__':main()
