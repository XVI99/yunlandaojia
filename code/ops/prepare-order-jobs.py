"""Provision only this application's XXL-JOB group; never enable supplied course jobs."""
import argparse
import json
import pathlib
import socket
import sys
import time

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql
import yaml

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--enable',action='store_true');args=parser.parse_args()
    config_path=ROOT/'.runtime/runtime.json';config=json.loads(config_path.read_text(encoding='utf8'))
    backup=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
    mysql=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in backup['pageItems'] if x['dataId']=='shared-mysql.yaml')
    jobs=next(yaml.safe_load(x['content'])['xxl-job'] for x in backup['pageItems'] if x['dataId']=='shared-xxl-job.yaml')
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.connect((config['INFRA_HOST'],3306));address='http://'+sock.getsockname()[0]+':11526/'
    config.update(ORDER_JOB_SCHEDULER='xxl',ORDER_JOB_ADMIN_ADDRESSES=jobs['admin']['address'],
                  ORDER_JOB_TOKEN=jobs['access-token'],ORDER_JOB_ADDRESS=address,ORDER_JOB_APP_NAME='jzo2o-fulfillment')
    config_path.write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf8')
    prop=ROOT/'.runtime/fulfillment-idea.properties'
    content='\n'.join(line for line in prop.read_text(encoding='utf8').splitlines() if not line.startswith('app.jobs.'))
    content+='\n'+''.join('app.jobs.'+k+'='+str(v)+'\n' for k,v in [('scheduler','xxl'),('admin-addresses',config['ORDER_JOB_ADMIN_ADDRESSES']),('token',config['ORDER_JOB_TOKEN']),('address',address),('app-name','jzo2o-fulfillment')])
    prop.write_text(content,encoding='utf8')
    db=pymysql.connect(host=config['INFRA_HOST'],user=mysql['username'],password=str(mysql['password']),autocommit=True,cursorclass=pymysql.cursors.DictCursor)
    with db.cursor() as q:
        q.execute('SELECT id FROM `xxl_job_2.3.1`.xxl_job_group WHERE app_name=%s',('jzo2o-fulfillment',));group=q.fetchone()
        if group is None:
            q.execute('INSERT INTO `xxl_job_2.3.1`.xxl_job_group(app_name,title,address_type,address_list,update_time) VALUES(%s,%s,1,%s,NOW())',('jzo2o-fulfillment','履约订单取消与退款',address));group={'id':q.lastrowid}
        else:q.execute('UPDATE `xxl_job_2.3.1`.xxl_job_group SET address_type=1,address_list=%s,update_time=NOW() WHERE id=%s',(address,group['id']))
        result=[]
        for handler,cron,title in [('handleRefundOrders','0/5 * * * * ?','履约退款补偿'),('cancelOverTimePayOrder','0/30 * * * * ?','履约超时未支付取消'),('updateActivityStatus','0/10 * * * * ?','优惠券活动状态切换'),('processExpireCoupon','0/10 * * * * ?','已领取优惠券过期')]:
            q.execute('SELECT id FROM `xxl_job_2.3.1`.xxl_job_info WHERE job_group=%s AND executor_handler=%s',(group['id'],handler));job=q.fetchone()
            if job is None:
                q.execute('''INSERT INTO `xxl_job_2.3.1`.xxl_job_info(job_group,job_desc,add_time,update_time,author,schedule_type,schedule_conf,misfire_strategy,executor_route_strategy,executor_handler,executor_param,executor_block_strategy,executor_timeout,executor_fail_retry_count,glue_type,glue_remark,glue_updatetime,trigger_status,trigger_next_time)
                    VALUES(%s,%s,NOW(),NOW(),'local','CRON',%s,'DO_NOTHING','FIRST',%s,'','SERIAL_EXECUTION',60,1,'BEAN','chapter06',NOW(),0,0)''',(group['id'],title,cron,handler));job={'id':q.lastrowid}
            if args.enable:
                q.execute('UPDATE `xxl_job_2.3.1`.xxl_job_info SET trigger_status=1,trigger_next_time=%s,update_time=NOW() WHERE id=%s',(int(time.time()*1000)+2000,job['id']))
            result.append({'id':job['id'],'handler':handler,'enabled':args.enable})
    db.close()
    report={'group_id':group['id'],'address':address,'jobs':result}
    (ROOT/'.runtime/chapter07-jobs.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
