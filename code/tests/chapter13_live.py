"""Course chapter 13 acceptance using real terminal transitions, CDC, jobs and XLSX exports.

Payment/service preconditions are independent fixtures; no actual payment/refund is claimed.
"""
import sys,json,time,secrets,datetime as dt,io,zipfile,xml.etree.ElementTree as ET
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import requests
import chapter10_live as o
import chapter11_live as c
import chapter12_live as p
sql=c.sql;api=c.api;data=c.data;good=c.good;C=c.C
checks=[];ids=[];aged=[];stat_backup={};TAG='chapter13-'+secrets.token_hex(4)
report={'checks':checks,'passed':False,'fixture_type':'independent paid/service preconditions; terminal transitions through actual HTTP'}
operator=c.jwt(1,4);jobs={x['handler']:x['id'] for x in json.loads((ROOT/'.runtime/chapter13-jobs.json').read_text('utf8'))}
admin=requests.Session();admin_url=C['ORDER_JOB_ADMIN_ADDRESSES'].rstrip('/')

def check(name,ok):
 checks.append({'name':name,'passed':bool(ok)});print(('PASS ' if ok else 'FAIL ')+name,flush=True)
 if not ok:raise AssertionError(name)
def wait(fn,seconds=80):
 until=time.monotonic()+seconds
 while time.monotonic()<until:
  if fn():return True
  time.sleep(.3)
 return False
def insert(table,row):
 keys=list(row);sql('INSERT INTO '+table+' ('+','.join('`'+k+'`' for k in keys)+') VALUES('+','.join(['%s']*len(keys))+')',tuple(row[k] for k in keys))
def job(handler):
 jid=jobs[handler];before=sql('SELECT IFNULL(MAX(id),0) id FROM `xxl_job_2.3.1`.xxl_job_log WHERE job_id=%s',(jid,))[0]['id']
 r=admin.post(admin_url+'/jobinfo/trigger',data={'id':jid,'executorParam':'','addressList':''},timeout=15);r.raise_for_status();assert r.json()['code']==200
 def done():
  rows=sql('SELECT trigger_code,handle_code FROM `xxl_job_2.3.1`.xxl_job_log WHERE job_id=%s AND id>%s ORDER BY id DESC LIMIT 1',(jid,before))
  if rows and (rows[0]['trigger_code']==500 or rows[0]['handle_code']==500):raise AssertionError(handler+' job failed; inspect its private executor log')
  return bool(rows) and rows[0]['handle_code']==200
 check('XXL-JOB '+handler,wait(done,180))
def history(oid,table='history_orders_sync'):
 return sql('SELECT * FROM `jzo2o-orders-history`.'+table+' WHERE id=%s',(oid,))
def summary(fromday,today=None):
 return data(api('GET','/orders-history/operation/orders-statistics/homePage',operator,params={'minTime':str(fromday)+' 00:00:00','maxTime':str(today or fromday)+' 23:59:59'}))
def workbook(response):
 check('Excel download has real XLSX bytes',response.status_code==200 and response.content.startswith(b'PK') and 'spreadsheetml' in response.headers.get('Content-Type',''))
 with zipfile.ZipFile(io.BytesIO(response.content)) as z:
  strings=[];ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
  if 'xl/sharedStrings.xml' in z.namelist():strings=[''.join(i.itertext()) for i in ET.fromstring(z.read('xl/sharedStrings.xml'))]
  root=ET.fromstring(z.read('xl/worksheets/sheet1.xml'));rows=[]
  for row in root.findall('.//s:sheetData/s:row',ns):
   values=[]
   for cell in row.findall('s:c',ns):
    value=cell.find('s:v',ns)
    values.append(strings[int(value.text)] if cell.get('t')=='s' and value is not None else (value.text if value is not None else ''.join(cell.itertext())))
   rows.append(values)
  return rows
def backup_stats():
 for table in ['stat_day','stat_hour']:stat_backup[table]=sql('SELECT * FROM `jzo2o-orders-history`.'+table)
def cleanup():
 allids=list(dict.fromkeys(ids+aged+o.ids))
 if allids:
  marks=','.join(['%s']*len(allids))
  for table in ['history_orders','history_orders_sync','history_orders_serve','history_orders_serve_sync']:sql('DELETE FROM `jzo2o-orders-history`.'+table+' WHERE id IN ('+marks+')',allids)
  for i in range(3):
   for table in ['history_orders_sync','history_orders_serve_sync']:sql('DELETE FROM `jzo2o-orders-'+str(i)+'`.'+table+' WHERE id IN ('+marks+')',allids)
 for uid in p.providers:
  for table in ['serve_provider_sync','serve_provider_settings','serve_skill','serve_provider']:
   sql('DELETE FROM `jzo2o-customer`.'+table+' WHERE '+('serve_provider_id' if table=='serve_skill' else 'id')+'=%s',(uid,))
  for i in range(3):sql('DELETE FROM `jzo2o-orders-'+str(i)+'`.serve_provider_sync WHERE id=%s',(uid,))
  requests.delete(p.ES+'/serve_provider_info/_doc/'+str(uid),timeout=10)
 o.cleanup()
 for table,rows in stat_backup.items():
  sql('DELETE FROM `jzo2o-orders-history`.'+table)
  for row in rows:insert('`jzo2o-orders-history`.'+table,row)
 for key in list(o.RC.scan_iter('JZ_STATISTICS*')):o.RC.delete(key)

def main():
 try:
  login=admin.post(admin_url+'/login',data={'userName':'admin','password':'123456'},timeout=15)
  check('XXL admin test session ready',login.status_code==200 and login.json().get('code')==200)
  backup_stats()
  yesterday=dt.date.today()-dt.timedelta(days=1);at=dt.datetime.combine(yesterday,dt.time(10,30))
  service=sql("SELECT s.id,s.serve_item_id,si.serve_type_id FROM `jzo2o-foundations`.serve s JOIN `jzo2o-foundations`.serve_item si ON si.id=s.serve_item_id WHERE s.city_code='010' AND s.sale_status=2 LIMIT 1")[0]
  o.service=service;p.service=service;o.appointment=(dt.date.today()+dt.timedelta(days=1)).isoformat()+' 12:00:00'
  uid=o.user();data(o.place(uid));source=o.row(uid,o.ids[-1]);original=str(source['id']);ids.append(original)
  sql('UPDATE '+o.table(uid,original)+' SET create_time=%s WHERE id=%s',(at,original))
  data(o.cancel(uid,original))
  check('Actual cancellation writes hot history snapshot',bool(sql('SELECT id FROM `jzo2o-orders-0`.history_orders_sync WHERE id=%s',(original,))))
  check('Cancelled order reaches history DB through Canal',wait(lambda:bool(history(original))))
  provider=p.provider();token=provider['token']
  completed=[]
  for n,amount in enumerate(['70.10','30.20']):
   oid=o.seed(source,uid,secrets.randbelow(10_000_000)+1000,state_code='SERVING',status=300,provider=provider['id']);ids.append(oid);completed.append(oid)
   sql('UPDATE '+o.table(uid,oid)+' SET pay_status=4,total_amount=%s,real_pay_amount=%s,create_time=%s WHERE id=%s',(amount,amount,at+dt.timedelta(hours=n),oid))
   data(api('POST','/orders-manager/worker/finish',token,json={'id':oid}))
   check('Completed order and service reach history DB',wait(lambda:bool(history(oid)) and bool(history(oid,'history_orders_serve_sync'))))
  closed=o.seed(source,uid,secrets.randbelow(10_000_000)+1000,state_code='DISPATCHING',status=100);ids.append(closed)
  sql('UPDATE '+o.table(uid,closed)+' SET pay_status=4,trading_order_no=%s,create_time=%s WHERE id=%s',(9_100_000_000+secrets.randbelow(1000000),at,closed))
  data(o.cancel(uid,closed));check('Closed order reaches history DB',wait(lambda:bool(history(closed))))
  row=history(completed[0])[0]
  check('Statistics buckets use placement date and hour',row['day']==int(yesterday.strftime('%Y%m%d')) and row['hour']==int(at.strftime('%Y%m%d%H')))
  check('Retention time is terminal time plus 15 days',row['sort_time']-row['trade_finish_time']==dt.timedelta(days=15))
  job('statAndSaveData');first=summary(yesterday);report['sample_summary']=first;report['view_date']=str(yesterday)
  check('Day counts cover completed, cancelled and closed orders',first['effectiveOrderNum']==2 and first['cancelOrderNum']==1 and first['closeOrderNum']==1 and first['totalOrderNum']==4)
  check('Day amount and weighted average are exact',float(first['effectiveOrderTotalAmount'])==100.3 and float(first['realPayAveragePrice'])==50.15)
  check('Single-day trend has 24 hours and all four orders',len(first['ordersTrend'])==24 and sum(x['count'] for x in first['ordersTrend'])==4)
  multi=summary(yesterday-dt.timedelta(days=1),yesterday)
  check('Multi-day trend fills empty dates',len(multi['ordersTrend'])==2 and multi['ordersTrend'][0]['count']==0 and multi['ordersTrend'][1]['count']==4)
  check('Multi-day average is recomputed from totals',float(multi['realPayAveragePrice'])==50.15)
  job('statAndSaveData');check('Rolling recomputation is idempotent',summary(yesterday)==first)
  check('Invalid reversed range rejected',not good(api('GET','/orders-history/operation/orders-statistics/homePage',operator,params={'minTime':'2026-11-10 00:00:00','maxTime':'2026-11-09 23:59:59'})))
  check('Over-365-day range rejected',not good(api('GET','/orders-history/operation/orders-statistics/homePage',operator,params={'minTime':'2024-01-01 00:00:00','maxTime':'2026-11-09 23:59:59'})))
  check('Consumer cannot read operation statistics',not good(api('GET','/orders-history/operation/orders-statistics/homePage',c.jwt(uid,1),params={'minTime':str(yesterday)+' 00:00:00','maxTime':str(yesterday)+' 23:59:59'})))
  for start,end,label in [(yesterday,yesterday,'hour'),(yesterday-dt.timedelta(days=1),yesterday,'day'),(dt.date(2026,1,31),dt.date(2026,3,1),'empty-cross-month')]:
   response=api('GET','/orders-history/operation/orders-statistics/downloadStatistics',operator,params={'minTime':str(start)+' 00:00:00','maxTime':str(end)+' 23:59:59'})
   rows=workbook(response);(ROOT/('.runtime/chapter13-'+label+'.xlsx')).write_bytes(response.content)
   check('Export contains detail and subtotal rows: '+label,any(any('统计' in v for v in r) for r in rows) and len(rows)>=8)
  # Controlled clock ageing: preserve real terminal snapshots and replay them with an old retention deadline.
  old=dt.datetime.now().replace(microsecond=0)-dt.timedelta(days=16);deadline=old+dt.timedelta(days=15)
  for oid in [original]+completed:
   for i in range(3):sql('UPDATE `jzo2o-orders-'+str(i)+'`.history_orders_sync SET sort_time=%s,trade_finish_time=%s WHERE id=%s',(deadline,old,oid))
   sql('UPDATE '+o.table(uid,oid)+' SET update_time=%s WHERE id=%s',(old,oid))
  for oid in completed:
   for i in range(3):sql('UPDATE `jzo2o-orders-'+str(i)+'`.history_orders_serve_sync SET sort_time=%s WHERE id=%s',(deadline,oid))
  check('Aged snapshots synchronized before migration',wait(lambda:all(history(oid)[0]['sort_time']==deadline for oid in [original]+completed)))
  job('deleteFinishedOrders');check('Hot records retained while cold archive is missing',bool(o.row(uid,original)))
  job('migrateHistoryOrders')
  check('Eligible orders and service tasks migrated to cold tables',all(history(oid,'history_orders') for oid in [original]+completed) and all(history(oid,'history_orders_serve') for oid in completed))
  check('Fresh closed order remains in staging',bool(history(closed)) and not history(closed,'history_orders'))
  check('Migrated staging rows removed',all(not history(oid) for oid in [original]+completed))
  job('migrateHistoryOrders');check('Archive migration can be repeated',all(len(history(oid,'history_orders'))==1 for oid in completed))
  page=data(api('GET','/orders-history/operation/orders/page',operator,params={'minSortTime':str(deadline.date())+' 00:00:00','maxSortTime':str(deadline.date())+' 23:59:59','pageNo':1,'pageSize':10}))
  check('Operation history page returns migrated orders',int(page['total'])==3)
  detail=data(api('GET','/orders-history/operation/orders/'+completed[0],operator));check('Historical detail retains service and payment info',bool(detail['orderInfo']) and bool(detail['serveInfo']) and bool(detail['payInfo']))
  check('Other customer cannot read historical detail',not good(api('GET','/orders-history/consumer/orders/'+completed[0],c.jwt(uid+1,1))))
  job('deleteFinishedOrders');job('deleteFinishedOrdersServe')
  check('Confirmed cold orders removed from hot shards',all(not sql('SELECT id FROM '+o.table(uid,oid)+' WHERE id=%s',(oid,)) for oid in [original]+completed))
  check('Confirmed service tasks removed from hot shards',all(not p.serves(oid) for oid in completed))
  # More than one page exercises anti-join migration without skipping rows.
  template=dict(history(completed[0],'history_orders')[0]);template.update(sort_time=deadline)
  target_columns={r['Field'] for r in sql('SHOW COLUMNS FROM `jzo2o-orders-history`.history_orders_sync')}
  template={k:v for k,v in template.items() if k in target_columns}
  template.update(year=2026,month=202610,day=20261024,hour=2026102410,trade_finish_time=old,place_order_time=old-dt.timedelta(days=1))
  base=int(completed[0])//10_000_000_000*10_000_000_000+10_500_000
  batch=[]
  for n in range(1005):
   item=dict(template,id=base+n);aged.append(str(base+n));batch.append(tuple(item[k] for k in item))
  columns=list(dict(template,id=base))
  with c.DB.cursor() as cursor:cursor.executemany('INSERT INTO `jzo2o-orders-history`.history_orders_sync ('+','.join('`'+k+'`' for k in columns)+') VALUES('+','.join(['%s']*len(columns))+')',batch)
  job('migrateHistoryOrders')
  check('Migration does not skip rows across the 1000-row boundary',sql('SELECT COUNT(*) n FROM `jzo2o-orders-history`.history_orders WHERE id BETWEEN %s AND %s',(base,base+1004))[0]['n']==1005)
  check('All bulk staging rows are removed after confirmed migration',sql('SELECT COUNT(*) n FROM `jzo2o-orders-history`.history_orders_sync WHERE id BETWEEN %s AND %s',(base,base+1004))[0]['n']==0)
  report['passed']=True
 finally:
  cleanup();report['cleaned']=True;(ROOT/'.runtime/chapter13-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')
 print('Chapter13 checks passed:',len(checks))
if __name__=='__main__':main()
