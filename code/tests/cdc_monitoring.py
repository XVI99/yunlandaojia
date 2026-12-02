import datetime as dt,json,time,uuid
from pathlib import Path
import pika,requests,paramiko,redis
ROOT=Path(__file__).resolve().parents[1];C=json.loads((ROOT/'.runtime/runtime.json').read_text());BASE='http://127.0.0.1:11520'
def admin(method,path,**kw):
 r=requests.request(method,BASE+path,headers={'Authorization':'Bearer '+C['FULFILLMENT_ADMIN_KEY']},timeout=15,**kw);r.raise_for_status();return r.json()
def wait(fn,timeout=40):
 deadline=time.monotonic()+timeout
 while time.monotonic()<deadline:
  result=fn()
  if result:return result
  time.sleep(.3)
 raise AssertionError('condition not reached')
def main():
 id='lab-'+str(uuid.uuid4());url='http://'+C['INFRA_HOST']+':9200/yunlan_services_v2/_doc/'+id
 doc={'id':id,'cityCode':'000','serveItemName':'CDC验收','price':10,'deleted':False}
 started=time.monotonic();admin('POST','/internal/search/experiments/'+id,json=doc)
 wait(lambda:requests.get(url,timeout=3).status_code==200)
 first=requests.get(url).json();assert first['_source']['price']==10
 elapsed=round(time.monotonic()-started,3)
 cache=redis.Redis(host=C['INFRA_HOST'],port=6380,password=C['REDIS_PASSWORD'],db=8)
 cache.set('fulfillment:catalog:'+id,'stale',ex=120)
 admin('POST','/internal/search/experiments/'+id,json=dict(doc,price=20))
 wait(lambda:requests.get(url).json().get('_source',{}).get('price')==20)
 wait(lambda:not cache.exists('fulfillment:catalog:'+id))
 channel_connection=pika.BlockingConnection(pika.ConnectionParameters(C['INFRA_HOST'],virtual_host='/yunlan-fulfillment',credentials=pika.PlainCredentials(C['FULFILLMENT_MQ_USER'],C['FULFILLMENT_MQ_PASSWORD'])))
 channel_connection.channel().basic_publish(exchange='yunlan.catalog.canal',routing_key='yunlan.catalog.index',body=json.dumps({'table':'f_search_sync','data':[{'doc_id':id,'doc_json':json.dumps(doc),'revision':1}]}));channel_connection.close()
 time.sleep(2);assert requests.get(url).json()['_source']['price']==20
 admin('POST','/internal/search/'+id+'/reindex');assert requests.get(url).json()['_source']['price']==20
 admin('POST','/internal/search/experiments/'+id,json=dict(doc,deleted=True));wait(lambda:requests.get(url).json().get('_source',{}).get('deleted') is True)
 grafana=requests.get('http://'+C['INFRA_HOST']+':3001/api/health',timeout=5);grafana.raise_for_status()
 dashboard=requests.get('http://'+C['INFRA_HOST']+':3001/api/dashboards/uid/yunlan-reliability',auth=('admin',C['GRAFANA_ADMIN_PASSWORD']),timeout=5);dashboard.raise_for_status();assert len(dashboard.json()['dashboard']['panels'])==8
 services=requests.get('http://'+C['INFRA_HOST']+':16686/api/services',timeout=5).json()['data'];assert 'yunlan-fulfillment' in services
 ssh=paramiko.SSHClient();ssh.load_system_host_keys();ssh.connect(C['INFRA_HOST'],username='root',password=__import__('os').environ['YUNLAN_VM_PASSWORD'],look_for_keys=False,allow_agent=False)
 _,out,err=ssh.exec_command("curl -s 'http://127.0.0.1:9090/api/v1/query?query=up'",timeout=10)
 prometheus=json.loads(out.read().decode());ssh.close();assert any(r['metric']['job']=='fulfillment' and r['value'][1]=='1' for r in prometheus['data']['result'])
 result={'cdc_row_binlog_via_canal_and_rabbitmq':True,'observed_first_insert_seconds':elapsed,'stale_event_did_not_overwrite':True,'reindex_compensation':True,'deletion_tombstone':True,'grafana_panels':8,'java_trace_received':True,'prometheus_fulfillment_up':True,'generated_at':dt.datetime.now(dt.timezone.utc).isoformat()}
 (ROOT/'.runtime/cdc-monitoring-results.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
if __name__=='__main__':main()
