"""Register only the course seize/dispatch executors and chapter 12 handlers."""
import sys,json,time,argparse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql,yaml

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--enable',action='store_true');args=parser.parse_args()
 c=json.loads((ROOT/'.runtime/runtime.json').read_text('utf-8-sig'))
 b=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text('utf-8-sig'))['pageItems']
 a=yaml.safe_load(next(x['content'] for x in b if x['dataId']=='shared-mysql.yaml'))['spring']['datasource']
 db=pymysql.connect(host=c['INFRA_HOST'],user=a['username'],password=str(a['password']),autocommit=True,cursorclass=pymysql.cursors.DictCursor)
 report=[]
 groups={'seize':(11536,[('seizeSyncJob','0/5 * * * * ?'),('seizeTimeoutIntoDispatchPoolJob','0/15 * * * * ?'),('arriveServeStartTimeStopSeizeJob','0/30 * * * * ?')]),'dispatch':(11537,[('dispatch','0/5 * * * * ?'),('arriveServeStartTimeStopDispatchJob','0/30 * * * * ?')])}
 with db.cursor() as q:
  for name,(port,jobs) in groups.items():
   app='jzo2o-orders-'+name;address='http://192.168.101.1:'+str(port)+'/'
   q.execute('SELECT id FROM `xxl_job_2.3.1`.xxl_job_group WHERE app_name=%s',(app,));g=q.fetchone()
   if not g:
    q.execute('INSERT INTO `xxl_job_2.3.1`.xxl_job_group(app_name,title,address_type,address_list,update_time) VALUES(%s,%s,1,%s,NOW())',(app,'Course chapter12 '+name,address));g={'id':q.lastrowid}
   else:q.execute('UPDATE `xxl_job_2.3.1`.xxl_job_group SET address_type=1,address_list=%s,update_time=NOW() WHERE id=%s',(address,g['id']))
   for handler,cron in jobs:
    q.execute('SELECT id FROM `xxl_job_2.3.1`.xxl_job_info WHERE job_group=%s AND executor_handler=%s',(g['id'],handler));j=q.fetchone()
    if not j:
     q.execute("""INSERT INTO `xxl_job_2.3.1`.xxl_job_info(job_group,job_desc,add_time,update_time,author,schedule_type,schedule_conf,misfire_strategy,executor_route_strategy,executor_handler,executor_param,executor_block_strategy,executor_timeout,executor_fail_retry_count,glue_type,glue_remark,glue_updatetime,trigger_status,trigger_next_time)
      VALUES(%s,%s,NOW(),NOW(),'local','CRON',%s,'DO_NOTHING','FIRST',%s,'','SERIAL_EXECUTION',60,1,'BEAN','chapter12',NOW(),0,0)""",(g['id'],handler,cron,handler));j={'id':q.lastrowid}
    if args.enable:q.execute('UPDATE `xxl_job_2.3.1`.xxl_job_info SET trigger_status=1,trigger_next_time=%s,update_time=NOW() WHERE id=%s',(int(time.time()*1000)+2000,j['id']))
    report.append(dict(id=j['id'],handler=handler,enabled=args.enable))
 db.close();(ROOT/'.runtime/chapter12-jobs.json').write_text(json.dumps(report,indent=2),'utf-8');print(json.dumps(report))
if __name__=='__main__':main()
