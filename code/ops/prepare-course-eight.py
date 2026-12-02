"""Provision course chapter 1-8 jobs/configuration and migrate admitted coupon claims.

Reads private local configuration. Does not print credentials or remove business rows.
Run while market, foundations and orders-manager are stopped.
"""
import json, socket, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql, redis, yaml

def main():
    for port in (11509,11510,11504):
        with socket.socket() as probe:
            probe.settimeout(1)
            if probe.connect_ex(('127.0.0.1',port))==0:
                raise RuntimeError(f'Stop the course service on port {port} before provisioning or migrating claims.')
    c=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf8'))
    b=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))['pageItems']
    config=lambda name: yaml.safe_load(next(x['content'] for x in b if x['dataId']==name))
    mysql=config('shared-mysql.yaml')['spring']['datasource']
    jobs=config('shared-xxl-job.yaml')['xxl-job']
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.connect((c['INFRA_HOST'],3306)); ip=sock.getsockname()[0]
    report={'groups':[], 'migrated_activities':[]}
    db=pymysql.connect(host=c['INFRA_HOST'],user=mysql['username'],password=str(mysql['password']),autocommit=True,cursorclass=pymysql.cursors.DictCursor)
    with db.cursor() as q:
        q.execute('''CREATE TABLE IF NOT EXISTS `jzo2o-market`.coupon_claim_receipt(
            activity_id BIGINT NOT NULL,user_id BIGINT NOT NULL,coupon_id BIGINT NOT NULL,
            PRIMARY KEY(activity_id,user_id),UNIQUE KEY uk_claim_coupon(coupon_id)) ENGINE=InnoDB''')
        q.execute('''INSERT IGNORE INTO `jzo2o-market`.coupon_claim_receipt(activity_id,user_id,coupon_id)
            SELECT activity_id,user_id,MIN(id) FROM `jzo2o-market`.coupon GROUP BY activity_id,user_id''')
        q.execute("GRANT SELECT,INSERT,UPDATE,DELETE ON `jzo2o-market`.coupon_claim_receipt TO %s@'%%'",(c['MARKET_DB_USER'],))
        for app,port,tasks in [
            ('jzo2o-foundations',11513,[('activeRegionCacheSync','0 0 0 * * ?')]),
            ('jzo2o-orders-manager',11512,[('cancelOverTimePayOrder','0/30 * * * * ?'),('handleRefundOrders','0/10 * * * * ?')]),
            ('jzo2o-market-local',11511,[('updateActivityStatus','0/10 * * * * ?'),('processExpireCoupon','0 0/1 * * * ?'),('activityPreheat','0 0/1 * * * ?'),('seizeCouponSyncJob','0 0/1 * * * ?')])]:
            address=f'http://{ip}:{port}/'
            q.execute('SELECT id FROM `xxl_job_2.3.1`.xxl_job_group WHERE app_name=%s',(app,)); group=q.fetchone()
            if group:
                q.execute('UPDATE `xxl_job_2.3.1`.xxl_job_group SET address_type=1,address_list=%s,update_time=NOW() WHERE id=%s',(address,group['id']))
            else:
                q.execute('INSERT INTO `xxl_job_2.3.1`.xxl_job_group(app_name,title,address_type,address_list,update_time) VALUES(%s,%s,1,%s,NOW())',(app,app,address));group={'id':q.lastrowid}
            result=[]
            for handler,cron in tasks:
                q.execute('SELECT id FROM `xxl_job_2.3.1`.xxl_job_info WHERE job_group=%s AND executor_handler=%s',(group['id'],handler));job=q.fetchone()
                if not job:
                    q.execute('''INSERT INTO `xxl_job_2.3.1`.xxl_job_info(job_group,job_desc,add_time,update_time,author,schedule_type,schedule_conf,misfire_strategy,executor_route_strategy,executor_handler,executor_param,executor_block_strategy,executor_timeout,executor_fail_retry_count,glue_type,glue_remark,glue_updatetime,trigger_status,trigger_next_time)
                     VALUES(%s,%s,NOW(),NOW(),'local','CRON',%s,'DO_NOTHING','FIRST',%s,'','SERIAL_EXECUTION',120,1,'BEAN','course-eight',NOW(),0,0)''',(group['id'],handler,cron,handler));job={'id':q.lastrowid}
                q.execute('UPDATE `xxl_job_2.3.1`.xxl_job_info SET schedule_conf=%s,trigger_status=1,trigger_next_time=%s,update_time=NOW() WHERE id=%s',(cron,int(time.time()*1000)+5000,job['id']))
                result.append({'id':job['id'],'handler':handler,'cron':cron})
            report['groups'].append({'app':app,'id':group['id'],'address':address,'jobs':result})
            if app=='jzo2o-market-local':continue
            props={'xxl-job.enable':'true','xxl-job.admin.address':jobs['admin']['address'],'xxl-job.access-token':jobs['access-token'],
              'xxl-job.executor.app-name':app,'xxl-job.executor.ip':ip,'xxl-job.executor.port':port,'xxl-job.executor.log-path':'.runtime/'+app+'-job-logs','xxl-job.executor.log-retention-days':7}
            if app=='jzo2o-foundations':
                props.update({'spring.rabbitmq.host':c['INFRA_HOST'],'spring.rabbitmq.username':c['FULFILLMENT_MQ_USER'],'spring.rabbitmq.password':c['FULFILLMENT_MQ_PASSWORD'],
                    'spring.rabbitmq.virtual-host':'/yunlan-fulfillment','spring.rabbitmq.listener.simple.prefetch':1,'spring.rabbitmq.listener.simple.default-requeue-rejected':'true',
                    'jzo2o.es.host':c['INFRA_HOST'],'jzo2o.es.port':9200})
            target=ROOT/('.runtime/'+('foundations-local.properties' if app=='jzo2o-foundations' else 'orders-local.properties'))
            target.write_text('# Private generated local configuration\n'+''.join(str(k)+'='+str(v)+'\n' for k,v in props.items()),encoding='utf8')
    db.close()
    rc=redis.Redis(host=c['INFRA_HOST'],port=c.get('REDIS_PORT',6380),password=c['REDIS_PASSWORD'],db=8,decode_responses=True)
    snapshots=[]
    for aid in sorted(rc.smembers('course:coupon:active')):
        p='course:coupon:{'+aid+'}:'; bucket=int(aid)%10
        old={'id':aid,'stock':rc.get(p+'stock'),'users':list(rc.smembers(p+'users')),'pending':rc.hgetall(p+'pending'),'meta':rc.hgetall(p+'meta'),'dead':rc.hgetall(p+'dead')}
        snapshots.append(old)
        stock=f'COUPON:RESOURCE:STOCK:{{{bucket}}}';users=f'COUPON:SEIZE:LIST:{aid}_{{{bucket}}}';pending=f'QUEUE:COUPON:SEIZE:SYNC:{{{bucket}}}'
        if old['stock'] is not None:rc.hsetnx(stock,aid,old['stock'])
        if old['users']:rc.hset(users,mapping={u:1 for u in old['users']})
        claims={aid+':'+u:aid for u in set(old['pending'])|set(old['dead'])}
        if claims:rc.hset(pending,mapping=claims)
        if old['meta']:rc.hset(f'COUPON:ACTIVITY:{aid}:{{{bucket}}}',mapping=old['meta'])
        rc.sadd('COUPON:ACTIVE',aid)
        assert all(rc.hexists(pending,k) for k in claims)
        report['migrated_activities'].append(aid)
    if snapshots:
        (ROOT/f'.runtime/course-eight-redis-backup-{time.time_ns()}.json').write_text(json.dumps(snapshots,ensure_ascii=False),encoding='utf8')
        for old in snapshots:
            keys=list(rc.scan_iter('course:coupon:{'+old['id']+'}:*'))
            if keys:rc.delete(*keys)
            rc.srem('course:coupon:active',old['id'])
    (ROOT/'.runtime/course-eight-provision.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print('Course jobs/configured executors prepared; admitted claims migrated:',len(snapshots))

if __name__=='__main__':main()
