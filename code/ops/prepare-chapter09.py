"""Prepare coupon AT transaction metadata and local credentials; preserve all business rows."""
import json,secrets,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql,yaml

def properties(path,values):
    existing=path.read_text(encoding='utf-8-sig').splitlines() if path.exists() else []
    names=set(values)
    existing=[line for line in existing if line.split('=',1)[0] not in names]
    existing.extend(key+'='+str(value).lower() if isinstance(value,bool) else key+'='+str(value)
                    for key,value in values.items())
    path.write_text('\n'.join(existing)+'\n',encoding='utf-8')

def main():
    config=ROOT/'.runtime/runtime.json';c=json.loads(config.read_text(encoding='utf-8-sig'))
    c.setdefault('MARKET_INTERNAL_KEY',secrets.token_urlsafe(36))
    c.update(COUPON_SEATA_ENABLED=True,REMOTE_COUPONS=True,SEATA_SERVER=c['INFRA_HOST']+':8091')
    backup=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf-8-sig'))
    a=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in backup['pageItems'] if x['dataId']=='shared-mysql.yaml')
    with pymysql.connect(host=c['INFRA_HOST'],user=a['username'],password=str(a['password']),autocommit=True) as db:
        with db.cursor() as q:
            for schema,user in [('jzo2o-market',c['MARKET_DB_USER']),('jzo2o-fulfillment',c['FULFILLMENT_DB_USER'])]:
                q.execute('''CREATE TABLE IF NOT EXISTS `'''+schema+'''`.undo_log (
                    id BIGINT NOT NULL AUTO_INCREMENT,branch_id BIGINT NOT NULL,xid VARCHAR(128) NOT NULL,
                    context VARCHAR(128) NOT NULL,rollback_info LONGBLOB NOT NULL,log_status INT NOT NULL,
                    log_created DATETIME(6) NOT NULL,log_modified DATETIME(6) NOT NULL,
                    PRIMARY KEY(id),UNIQUE KEY ux_undo_log(xid,branch_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')
                q.execute('GRANT SELECT,INSERT,UPDATE,DELETE ON `'+schema+"`.undo_log TO %s@'%%'",(user,))
            q.execute("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema='jzo2o-market' AND table_name='coupon_reservation' AND column_name='total_cents'")
            if not q.fetchone()[0]:q.execute('ALTER TABLE `jzo2o-market`.coupon_reservation ADD COLUMN total_cents BIGINT NULL')
            # Seata 1.5's stock TC schema allows only 36 chars in pk / 128 in row_key.
            # f_order_requests has a composite (user_id, request_key) primary key;
            # hashes and legitimate 80-character request keys exceed that default.
            # Only widen these metadata columns. Never remove global locks/sessions.
            q.execute("SELECT table_schema,column_name,character_maximum_length FROM information_schema.columns WHERE table_schema='seata' AND table_name='lock_table' AND column_name IN ('pk','row_key')")
            lock_columns=q.fetchall()
            for schema,column,length in lock_columns:
                if length is not None and length<256:
                    if column not in ('pk','row_key') or not schema.replace('_','').replace('-','').isalnum():
                        raise ValueError('Unexpected Seata lock metadata identifier')
                    q.execute('ALTER TABLE `'+schema+'`.lock_table MODIFY COLUMN `'+column+'` VARCHAR(256) '+('NOT NULL' if column=='row_key' else 'NULL'))
    config.write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding='utf-8')
    shared={k:c[k] for k in ['MARKET_INTERNAL_KEY','COUPON_SEATA_ENABLED','SEATA_SERVER']}
    properties(ROOT/'.runtime/market-local.properties',shared)
    properties(ROOT/'.runtime/fulfillment-idea.properties',dict(shared,REMOTE_COUPONS=True))
    print('Prepared Seata undo logs, order amount snapshot and private service credentials. No business rows deleted.')

if __name__=='__main__':main()
