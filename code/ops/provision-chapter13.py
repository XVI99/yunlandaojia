"""Prepare the course history database, two Canal streams and XXL-JOB schedules."""
import sys,json,re,time,secrets,argparse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql,paramiko,requests,yaml

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--enable-jobs',action='store_true');args=parser.parse_args()
 path=ROOT/'.runtime/runtime.json';c=json.loads(path.read_text('utf-8-sig'))
 c.setdefault('COURSE_HISTORY_DB_USER','yunlan_history');c.setdefault('COURSE_HISTORY_DB_PASSWORD',secrets.token_urlsafe(28))
 path.write_text(json.dumps(c,ensure_ascii=False,indent=2),'utf-8')
 b=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text('utf-8-sig'))['pageItems']
 a=yaml.safe_load(next(x['content'] for x in b if x['dataId']=='shared-mysql.yaml'))['spring']['datasource']
 db=pymysql.connect(host=c['INFRA_HOST'],user=a['username'],password=str(a['password']),autocommit=True,cursorclass=pymysql.cursors.DictCursor)
 with db.cursor() as q:
  q.execute('CREATE USER IF NOT EXISTS %s@\'%%\' IDENTIFIED WITH mysql_native_password BY %s',(c['COURSE_HISTORY_DB_USER'],c['COURSE_HISTORY_DB_PASSWORD']))
  q.execute('GRANT ALL ON `jzo2o-orders-history`.* TO %s@\'%%\'',(c['COURSE_HISTORY_DB_USER'],))
  for table in ['history_orders_sync','history_orders_serve_sync']:q.execute("GRANT SELECT ON `jzo2o-orders-0`."+table+" TO 'yunlan_canal'@'%'")
  q.execute('SHOW MASTER STATUS');master=q.fetchone()
  for table in ['history_orders','history_orders_sync','history_orders_serve','history_orders_serve_sync','stat_day','stat_hour']:
   q.execute('SELECT COUNT(*) FROM `jzo2o-orders-history`.'+table)
 nacos='http://'+c['INFRA_HOST']+':8848/nacos/v1'
 login=requests.post(nacos+'/auth/login',data={'username':'nacos','password':'nacos'},timeout=10);login.raise_for_status()
 query={'dataId':'jzo2o-orders-history.yaml','group':'DEFAULT_GROUP','tenant':'75a593f5-33e6-4c65-b2a0-18c403d20f63','accessToken':login.json()['accessToken']}
 old=requests.get(nacos+'/cs/configs',params=query,timeout=10);old.raise_for_status()
 backup=ROOT/'.runtime/history-before-chapter13.yaml'
 if not backup.exists():backup.write_text(old.text,'utf-8')
 config=yaml.safe_load(old.text) or {};config.setdefault('spring',{}).setdefault('cloud',{}).setdefault('config',{}).update({'allowOverride':True,'overrideSystemProperties':False})
 updated=requests.post(nacos+'/cs/configs',data=dict(query,content=yaml.safe_dump(config,allow_unicode=True,sort_keys=False),type='yaml'),timeout=10);updated.raise_for_status();assert updated.text=='true'
 ssh=paramiko.SSHClient();ssh.load_system_host_keys();ssh.connect(c['INFRA_HOST'],username='root',password=(ROOT/'.runtime/vm-ssh-password.txt').read_text().strip(),look_for_keys=False,allow_agent=False)
 def run(cmd,check=True):
  _,o,e=ssh.exec_command(cmd,timeout=50);out=o.read().decode();err=e.read().decode();code=o.channel.recv_exit_status()
  if code and check:raise RuntimeError('History Canal setup command failed')
  return code,out
 def props(s,values):
  for k,v in values.items():
   p=r'(?m)^'+re.escape(k)+r'\s*=.*$';s=re.sub(p,lambda _:k+' = '+str(v),s) if re.search(p,s) else s+'\n'+k+' = '+str(v)+'\n'
  return s
 name='yunlan-course-history-canal';base='/data/yunlan-course-history-canal'
 streams={'orders':('history_orders_sync','canal-mq-jzo2o-orders-history'),'serves':('history_orders_serve_sync','canal-mq-jzo2o-orders-serve-history')}
 if run('docker inspect '+name,False)[0]!=0:
  _,server=run('docker exec yunlan-canal cat /home/admin/canal-server/conf/canal.properties')
  _,instance=run('docker exec yunlan-canal cat /home/admin/canal-server/conf/yunlan/instance.properties')
  server=props(server,{'canal.id':123470,'canal.destinations':','.join(streams),'canal.auto.scan':'false'})
  run('mkdir -p '+base);ftp=ssh.open_sftp()
  with ftp.open(base+'/canal.properties','w') as f:f.write(server)
  for i,(dest,(table,topic)) in enumerate(streams.items()):
   run('mkdir -p '+base+'/'+dest)
   conf=props(instance,{'canal.instance.mysql.slaveId':123471+i,'canal.instance.master.journal.name':master['File'],'canal.instance.master.position':master['Position'],'canal.instance.filter.regex':r'jzo2o-orders-0\.'+table,'canal.mq.topic':topic})
   with ftp.open(base+'/'+dest+'/instance.properties','w') as f:f.write(conf)
  ftp.close();mounts=' '.join('-v '+base+'/'+d+':/home/admin/canal-server/conf/'+d for d in streams)
  run('docker run -d --name '+name+' --restart unless-stopped --memory=640m --entrypoint /usr/bin/java -p 11141:11111 -v '+base+'/canal.properties:/home/admin/canal-server/conf/canal.properties '+mounts+' canal/canal-server:latest -Xms64m -Xmx384m -Dfile.encoding=UTF-8 -DappName=otter-canal -Dlogback.configurationFile=/home/admin/canal-server/conf/logback.xml -Dcanal.conf=/home/admin/canal-server/conf/canal.properties -cp "/home/admin/canal-server/conf:/home/admin/canal-server/lib/*" com.alibaba.otter.canal.deployer.CanalLauncher')
 else:
  ftp=ssh.open_sftp();changed=False
  for dest,(_,topic) in streams.items():
   file=base+'/'+dest+'/instance.properties'
   with ftp.open(file) as f:old=f.read().decode()
   new=props(old,{'canal.mq.topic':topic})
   if new!=old:
    with ftp.open(file,'w') as f:f.write(new)
    changed=True
  ftp.close()
  if changed:run('docker restart '+name)
 mq=requests.Session();mq.auth=(c['FULFILLMENT_MQ_USER'],c['FULFILLMENT_MQ_PASSWORD']);api='http://'+c['INFRA_HOST']+':15672/api';vhost='%2Fyunlan-fulfillment'
 for table,queue in streams.values():
  mq.put(api+'/queues/'+vhost+'/'+queue,json={'durable':True,'auto_delete':False,'arguments':{}},timeout=10).raise_for_status()
  mq.post(api+'/bindings/'+vhost+'/e/exchange.canal-jzo2o/q/'+queue,json={'routing_key':queue,'arguments':{}},timeout=10).raise_for_status()
 report=[]
 with db.cursor() as q:
  q.execute('SELECT id FROM `xxl_job_2.3.1`.xxl_job_group WHERE app_name=\'jzo2o-orders-history\'');group=q.fetchone()
  if not group:q.execute("INSERT INTO `xxl_job_2.3.1`.xxl_job_group(app_name,title,address_type,address_list,update_time) VALUES('jzo2o-orders-history','Course history and statistics',1,'http://192.168.101.1:11538/',NOW())");group={'id':q.lastrowid}
  else:q.execute("UPDATE `xxl_job_2.3.1`.xxl_job_group SET address_type=1,address_list='http://192.168.101.1:11538/',update_time=NOW() WHERE id=%s",(group['id'],))
  properties=dict(line.split('=',1) for line in (ROOT/'.runtime/orders-local.properties').read_text('utf-8').splitlines() if '=' in line and not line.startswith('#'))
  manager_name=properties['xxl-job.executor.app-name']
  q.execute('SELECT id FROM `xxl_job_2.3.1`.xxl_job_group WHERE app_name=%s',(manager_name,));manager=q.fetchone()
  assert manager is not None,'Start and register the course order manager first'
  old_report=ROOT/'.runtime/chapter13-jobs.json'
  if old_report.exists():
   for old in json.loads(old_report.read_text('utf-8')):
    if old['handler'] not in ['deleteFinishedOrders','deleteFinishedOrdersServe']:continue
    q.execute('SELECT id FROM `xxl_job_2.3.1`.xxl_job_info WHERE job_group=%s AND executor_handler=%s',(manager['id'],old['handler']));exists=q.fetchone()
    if not exists:q.execute('UPDATE `xxl_job_2.3.1`.xxl_job_info SET job_group=%s,trigger_status=0,trigger_next_time=0 WHERE id=%s',(manager['id'],old['id']))
  for g,handler,cron in [(group['id'],'statAndSaveData','0 0 0 * * ?'),(group['id'],'migrateHistoryOrders','0 10 0 * * ?'),(manager['id'],'deleteFinishedOrders','0 20 0 * * ?'),(manager['id'],'deleteFinishedOrdersServe','0 25 0 * * ?')]:
   q.execute('SELECT id FROM `xxl_job_2.3.1`.xxl_job_info WHERE job_group=%s AND executor_handler=%s',(g,handler));job=q.fetchone()
   if not job:
    q.execute("""INSERT INTO `xxl_job_2.3.1`.xxl_job_info(job_group,job_desc,add_time,update_time,author,schedule_type,schedule_conf,misfire_strategy,executor_route_strategy,executor_handler,executor_param,executor_block_strategy,executor_timeout,executor_fail_retry_count,glue_type,glue_remark,glue_updatetime,trigger_status,trigger_next_time)
     VALUES(%s,%s,NOW(),NOW(),'local','CRON',%s,'DO_NOTHING','FIRST',%s,'','SERIAL_EXECUTION',300,1,'BEAN','chapter13',NOW(),0,0)""",(g,handler,cron,handler));job={'id':q.lastrowid}
   # Cron begins after setup; the admin computes the next midnight trigger on its next scan.
   q.execute('UPDATE `xxl_job_2.3.1`.xxl_job_info SET schedule_conf=%s,trigger_status=%s,trigger_next_time=0,update_time=NOW() WHERE id=%s',(cron,1 if args.enable_jobs else 0,job['id']))
   report.append({'id':job['id'],'handler':handler,'enabled':args.enable_jobs})
 (ROOT/'.runtime/chapter13-jobs.json').write_text(json.dumps(report,indent=2),'utf-8')
 ssh.close();db.close();print('Course history DB, two Canal streams and four scoped jobs prepared; credentials not printed.')
if __name__=='__main__':main()
