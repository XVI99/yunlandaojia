"""Prepare Chapter 10's existing numeric course schema; no UUID compatibility routing."""
import json
import socket
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql
import yaml
sys.stdout.reconfigure(encoding='utf8')
C=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf-8-sig'))
B=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
A=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in B['pageItems'] if x['dataId']=='shared-mysql.yaml')
DB=pymysql.connect(host=C['INFRA_HOST'],user=A['username'],password=str(A['password']),autocommit=True,cursorclass=pymysql.cursors.DictCursor)
def sql(query,args=()):
    with DB.cursor() as q:q.execute(query,args);return q.fetchall() if q.description else q.rowcount
def main():
    for port in (11504,11520):
        with socket.socket() as connection:
            if connection.connect_ex(('127.0.0.1',port))==0:raise RuntimeError('Stop order applications before schema preparation')
    for i in range(3):
        schema='jzo2o-orders-'+str(i)
        sql('CREATE TABLE IF NOT EXISTS `'+schema+"`.orders_submission (id BIGINT PRIMARY KEY,user_id BIGINT NOT NULL,request_key VARCHAR(80) NOT NULL,fingerprint CHAR(64) NOT NULL,coupon_id BIGINT NULL,created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,UNIQUE KEY uk_request(user_id,request_key)) ENGINE=InnoDB")
        for j in range(3):
            for index,cols in [('query_index_0',['orders_status','user_id','display','sort_by']),('query_index_1',['user_id','display','sort_by'])]:
                actual=[x['COLUMN_NAME'] for x in sql('SELECT COLUMN_NAME FROM information_schema.statistics WHERE table_schema=%s AND table_name=%s AND index_name=%s ORDER BY seq_in_index',(schema,'orders_'+str(j),index))]
                if actual!=cols:
                    if actual:sql('ALTER TABLE `'+schema+'`.orders_'+str(j)+' DROP INDEX '+index)
                    sql('CREATE INDEX '+index+' ON `'+schema+'`.orders_'+str(j)+' ('+','.join(cols[:-1])+',sort_by DESC)')
            if not sql('SELECT COUNT(*) n FROM information_schema.statistics WHERE table_schema=%s AND table_name=%s AND index_name=%s',(schema,'biz_snapshot_'+str(j),'ix_latest'))[0]['n']:
                sql('CREATE INDEX ix_latest ON `'+schema+'`.biz_snapshot_'+str(j)+' (state_machine_name,biz_id,state,create_time DESC,id DESC)')
    C['COURSE_ORDERS_DB_USER']=A['username'];C['COURSE_ORDERS_DB_PASSWORD']=str(A['password'])
    (ROOT/'.runtime/runtime.json').write_text(json.dumps(C,ensure_ascii=False,indent=2),encoding='utf8')
    p=ROOT/'.runtime/fulfillment-idea.properties';text=p.read_text(encoding='utf8');text='\n'.join(x for x in text.splitlines() if not x.startswith(('app.orders-db-user=','app.orders-db-password=')))
    p.write_text(text+'\napp.orders-db-user='+A['username']+'\napp.orders-db-password='+str(A['password'])+'\n',encoding='utf8')
    print('Prepared the original three course databases, nine order-table index pairs, and snapshot lookup indexes. Credentials remain private.')
if __name__=='__main__':
    try:main()
    finally:DB.close()
