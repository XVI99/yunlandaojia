"""Prepare the imported course service, preserving existing marketing tables and rows."""
import argparse, json, secrets, socket, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql, yaml

def property_value(value):
    text=str(value)
    if '${' in text: raise ValueError('Unsupported placeholder in local configuration')
    return text.replace('\\','\\\\').replace('\r','\\r').replace('\n','\\n').replace(' ','\\ ')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--enable-jobs',action='store_true')
    args=parser.parse_args()
    config_path=ROOT/'.runtime/runtime.json'
    c=json.loads(config_path.read_text(encoding='utf8'))
    backup=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
    a=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in backup['pageItems'] if x['dataId']=='shared-mysql.yaml')
    jobs=next(yaml.safe_load(x['content'])['xxl-job'] for x in backup['pageItems'] if x['dataId']=='shared-xxl-job.yaml')
    c.setdefault('MARKET_DB_USER','yunlan_market')
    c.setdefault('MARKET_DB_PASSWORD',secrets.token_urlsafe(32))
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.connect((c['INFRA_HOST'],3306))
        address=sock.getsockname()[0]
    props={k:c[k] for k in ['INFRA_HOST','MARKET_DB_USER','MARKET_DB_PASSWORD',
            'COURSE_REDIS_HOST','COURSE_REDIS_PORT','COURSE_REDIS_PASSWORD','COURSE_OPERATION_JWT_KEY',
            'COURSE_CUSTOMER_JWT_KEY','REDIS_PASSWORD']}
    props['REDIS_PORT']=c.get('REDIS_PORT',6380)
    for key in ['MARKET_INTERNAL_KEY','COUPON_SEATA_ENABLED','SEATA_SERVER']:
        if key in c:props[key]=str(c[key]).lower() if isinstance(c[key],bool) else c[key]
    props.update(MARKET_JOB_ADMIN=jobs['admin']['address'],MARKET_JOB_TOKEN=jobs['access-token'],
                 MARKET_JOB_IP=address,NACOS_USERNAME='unused',NACOS_PASSWORD='unused',
                 NACOS_ADDR=c['INFRA_HOST']+':8848',NACOS_NAMESPACE='local')
    with pymysql.connect(host=c['INFRA_HOST'],user=a['username'],password=str(a['password']),
                         autocommit=True,cursorclass=pymysql.cursors.DictCursor) as db:
        with db.cursor() as q:
            q.execute('SHOW TABLES FROM `jzo2o-market`')
            tables={next(iter(row.values())) for row in q.fetchall()}
            required={'activity','coupon','coupon_write_off','coupon_use_back'}
            if not required.issubset(tables): raise RuntimeError('Course marketing schema is incomplete; no tables overwritten.')
            snapshot_path=ROOT/'.runtime/market-before-import.json'
            if not snapshot_path.exists():
                snapshot={}
                for table in sorted(required):
                    q.execute('SELECT * FROM `jzo2o-market`.`'+table+'`')
                    snapshot[table]=q.fetchall()
                snapshot_path.write_text(json.dumps(snapshot,ensure_ascii=False,default=str,indent=2),encoding='utf8')
            q.execute("CREATE USER IF NOT EXISTS %s@'%%' IDENTIFIED BY %s",(c['MARKET_DB_USER'],c['MARKET_DB_PASSWORD']))
            for table in sorted(required):
                q.execute('GRANT SELECT,INSERT,UPDATE,DELETE ON `jzo2o-market`.`'+table+"` TO %s@'%%'",(c['MARKET_DB_USER'],))
            q.execute('SELECT id FROM `xxl_job_2.3.1`.xxl_job_group WHERE app_name=%s',('jzo2o-market-local',))
            group=q.fetchone()
            job_address='http://'+address+':11511/'
            if group is None:
                q.execute("""INSERT INTO `xxl_job_2.3.1`.xxl_job_group(app_name,title,address_type,address_list,update_time)
                    VALUES(%s,%s,1,%s,NOW())""",('jzo2o-market-local','本地课程营销服务',job_address))
                group={'id':q.lastrowid}
            else:
                q.execute('UPDATE `xxl_job_2.3.1`.xxl_job_group SET address_type=1,address_list=%s,update_time=NOW() WHERE id=%s',(job_address,group['id']))
            result=[]
            for handler,title in [('updateActivityStatus','课程活动状态切换'),('processExpireCoupon','课程领取券过期'),
                                  ('activityPreheat','抢券活动与库存预热'),('seizeCouponSyncJob','抢券结果异步落库')]:
                q.execute('SELECT id FROM `xxl_job_2.3.1`.xxl_job_info WHERE job_group=%s AND executor_handler=%s',(group['id'],handler))
                item=q.fetchone()
                if item is None:
                    q.execute("""INSERT INTO `xxl_job_2.3.1`.xxl_job_info(job_group,job_desc,add_time,update_time,author,schedule_type,schedule_conf,misfire_strategy,executor_route_strategy,executor_handler,executor_param,executor_block_strategy,executor_timeout,executor_fail_retry_count,glue_type,glue_remark,glue_updatetime,trigger_status,trigger_next_time)
                        VALUES(%s,%s,NOW(),NOW(),'local','CRON','0/10 * * * * ?','DO_NOTHING','FIRST',%s,'','SERIAL_EXECUTION',60,1,'BEAN','chapter07-market',NOW(),0,0)""",(group['id'],title,handler))
                    item={'id':q.lastrowid}
                if args.enable_jobs:
                    q.execute('UPDATE `xxl_job_2.3.1`.xxl_job_info SET trigger_status=1,trigger_next_time=%s,update_time=NOW() WHERE id=%s',
                              (int(time.time()*1000)+2000,item['id']))
                result.append({'id':item['id'],'handler':handler})
    config_path.write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding='utf8')
    (ROOT/'.runtime/market-local.properties').write_text('# Private generated configuration; do not commit.\n'+''.join(k+'='+property_value(v)+'\n' for k,v in props.items()),encoding='utf8')
    report={'group_id':group['id'],'address':job_address,'jobs':result}
    (ROOT/'.runtime/chapter07-market-jobs.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print('Prepared imported market service; existing tables retained; '+('own scheduled jobs enabled.' if args.enable_jobs else 'new jobs created paused.'))
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
