"""Course chapter 12: isolated Canal destinations, queues and the two ES mappings.

Existing Canal destinations/binlog checkpoints and business rows are preserved.
Secrets are loaded locally and never included in output.
"""
import sys,json,re,time,argparse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import requests,yaml,paramiko,pymysql

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--backfill',action='store_true',help='Read existing projection rows into the same course MQ consumers');args=parser.parse_args()
 c=json.loads((ROOT/'.runtime/runtime.json').read_text('utf-8-sig'))
 b=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text('utf-8-sig'))['pageItems']
 # Bootstrap's remote settings must permit the launcher to select local ports/credentials.
 nacos='http://'+c['INFRA_HOST']+':8848/nacos/v1'
 session=requests.Session()
 login=session.post(nacos+'/auth/login',data={'username':'nacos','password':'nacos'},timeout=10);login.raise_for_status()
 token=login.json()['accessToken'];tenant='75a593f5-33e6-4c65-b2a0-18c403d20f63'
 for app in ['jzo2o-customer','jzo2o-orders-seize','jzo2o-orders-dispatch']:
  query={'dataId':app+'.yaml','group':'DEFAULT_GROUP','tenant':tenant,'accessToken':token}
  old=session.get(nacos+'/cs/configs',params=query,timeout=10);old.raise_for_status()
  backup=ROOT/('.runtime/'+app+'-before-chapter12.yaml')
  if not backup.exists():backup.write_text(old.text,'utf-8')
  settings=yaml.safe_load(old.text) or {}
  settings.setdefault('spring',{}).setdefault('cloud',{}).setdefault('config',{}).update({'allowOverride':True,'overrideSystemProperties':False})
  result=session.post(nacos+'/cs/configs',data=dict(query,content=yaml.safe_dump(settings,allow_unicode=True,sort_keys=False),type='yaml'),timeout=10)
  result.raise_for_status();assert result.text=='true'
 a=yaml.safe_load(next(x['content'] for x in b if x['dataId']=='shared-mysql.yaml'))['spring']['datasource']
 db=pymysql.connect(host=c['INFRA_HOST'],user=a['username'],password=str(a['password']),autocommit=True)
 destinations={'seize':('jzo2o-orders-0','orders_seize','canal-mq-jzo2o-orders-seize'),
  'dispatch':('jzo2o-orders-0','orders_dispatch','canal-mq-jzo2o-orders-dispatch'),
  'provider':('jzo2o-orders-0','serve_provider_sync','canal-mq-jzo2o-orders-provider'),
  'customer':('jzo2o-customer','serve_provider_sync','canal-mq-jzo2o-customer-provider')}
 with db.cursor() as q:
  for catalog,table,_ in destinations.values():q.execute(f"GRANT SELECT ON `{catalog}`.`{table}` TO 'yunlan_canal'@'%'")
  q.execute('SHOW MASTER STATUS');master=q.fetchone()
 ssh=paramiko.SSHClient();ssh.load_system_host_keys();ssh.connect(c['INFRA_HOST'],username='root',password=(ROOT/'.runtime/vm-ssh-password.txt').read_text().strip(),look_for_keys=False,allow_agent=False)
 def run(cmd,check=True):
  _,o,e=ssh.exec_command(cmd,timeout=50);out=o.read().decode();err=e.read().decode();status=o.channel.recv_exit_status()
  if check and status:raise RuntimeError('Remote infrastructure command failed (details retained locally)')
  return status,out
 def props(s,values):
  for k,v in values.items():
   pattern=r'(?m)^'+re.escape(k)+r'\s*=.*$'
   s=re.sub(pattern,lambda _:k+' = '+str(v),s) if re.search(pattern,s) else s+'\n'+k+' = '+str(v)+'\n'
  return s
 name='yunlan-course-orders-canal';base='/data/yunlan-course-orders-canal'
 exists=run('docker inspect '+name,False)[0]==0
 if exists and run("docker inspect --format '{{.Path}}' "+name)[1].strip()!='/usr/bin/java':
  # The image's convenience entrypoint rejects multiple destinations; no stream started.
  run('docker rm -f '+name);exists=False
 if not exists:
  _,server=run('docker exec yunlan-canal cat /home/admin/canal-server/conf/canal.properties')
  _,template=run('docker exec yunlan-canal cat /home/admin/canal-server/conf/yunlan/instance.properties')
  server=props(server,{'canal.id':123460,'canal.destinations':','.join(destinations),'canal.auto.scan':'false','canal.serverMode':'rabbitMQ','canal.mq.flatMessage':'true'})
  run('mkdir -p '+base)
  ftp=ssh.open_sftp()
  with ftp.open(base+'/canal.properties','w') as f:f.write(server)
  for i,(dest,(catalog,table,topic)) in enumerate(destinations.items()):
   run('mkdir -p '+base+'/'+dest)
   conf=props(template,{'canal.instance.mysql.slaveId':123461+i,'canal.instance.master.journal.name':master[0],'canal.instance.master.position':master[1],'canal.instance.filter.regex':catalog+r'\.'+table,'canal.mq.topic':topic,'canal.instance.tsdb.enable':'false'})
   with ftp.open(base+'/'+dest+'/instance.properties','w') as f:f.write(conf)
  ftp.close()
  mounts=' '.join('-v '+base+'/'+d+':/home/admin/canal-server/conf/'+d for d in destinations)
  run('docker run -d --name '+name+' --restart unless-stopped --memory=768m --entrypoint /usr/bin/java -p 11131:11111 -v '+base+'/canal.properties:/home/admin/canal-server/conf/canal.properties '+mounts+' canal/canal-server:latest -Xms96m -Xmx512m -Dfile.encoding=UTF-8 -DappName=otter-canal -Dlogback.configurationFile=/home/admin/canal-server/conf/logback.xml -Dcanal.conf=/home/admin/canal-server/conf/canal.properties -cp "/home/admin/canal-server/conf:/home/admin/canal-server/lib/*" com.alibaba.otter.canal.deployer.CanalLauncher')
 # Dedicated vhost shared with the current course catalog listener.
 mq=requests.Session();mq.auth=(c['FULFILLMENT_MQ_USER'],c['FULFILLMENT_MQ_PASSWORD'])
 api='http://'+c['INFRA_HOST']+':15672/api';vhost='%2Fyunlan-fulfillment'
 for _,_,queue in destinations.values():
  mq.put(api+'/queues/'+vhost+'/'+queue,json={'durable':True,'auto_delete':False,'arguments':{}},timeout=10).raise_for_status()
  mq.post(api+'/bindings/'+vhost+'/e/exchange.canal-jzo2o/q/'+queue,json={'routing_key':queue,'arguments':{}},timeout=10).raise_for_status()
 es='http://'+c['INFRA_HOST']+':9200'
 common={'id':{'type':'long'},'city_code':{'type':'keyword'},'location':{'type':'geo_point'}}
 seize=dict(common,serve_type_id={'type':'long'},serve_item_id={'type':'long'},serve_time={'type':'integer'},orders_amount={'type':'float'},pur_num={'type':'integer'},key_words={'type':'text','analyzer':'ik_max_word','search_analyzer':'ik_smart'})
 for k in ['serve_address','serve_item_name','serve_type_name','serve_start_time','serve_item_img']:seize[k]={'type':'text','index':False}
 provider=dict(common,serve_provider_type={'type':'integer'},serve_item_ids={'type':'long'},pick_up={'type':'integer'},setting_status={'type':'integer'},status={'type':'integer'},evaluation_score={'type':'double'},acceptance_num={'type':'integer'},serve_times={'type':'integer'})
 for index,fields in [('orders_seize',seize),('serve_provider_info',provider)]:
  if requests.head(es+'/'+index,timeout=10).status_code==404:requests.put(es+'/'+index,json={'mappings':{'properties':fields}},timeout=15).raise_for_status()
 if args.backfill:
  # Bootstrap existing projection rows through the normal course handlers, without changing business rows.
  total=0
  with db.cursor(pymysql.cursors.DictCursor) as q:
   for catalog,table,topic in destinations.values():
    q.execute('SELECT * FROM `'+catalog+'`.`'+table+'` ORDER BY id');rows=q.fetchall()
    for start in range(0,len(rows),100):
     payload=json.dumps({'database':catalog,'table':table,'type':'INSERT','isDdl':False,'data':rows[start:start+100]},default=str,ensure_ascii=False)
     published=mq.post(api+'/exchanges/'+vhost+'/exchange.canal-jzo2o/publish',json={'properties':{'delivery_mode':2},'routing_key':topic,'payload':payload,'payload_encoding':'string'},timeout=20)
     published.raise_for_status();assert published.json()['routed'];total+=len(rows[start:start+100])
  print('Existing projection snapshot queued through course consumers:',total)
 ssh.close();db.close()
 print('Chapter 12: four Canal destinations and queues ready; both course ES indices ready. Existing data preserved.')
if __name__=='__main__':main()
