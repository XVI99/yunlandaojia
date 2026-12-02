"""Prepare transactional aliases for the colocated MySQL marketing/order services."""
import datetime as dt, json, shutil, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql, yaml

def main():
    c=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf8'))
    b=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
    a=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in b['pageItems'] if x['dataId']=='shared-mysql.yaml')
    backup=ROOT/'.runtime'/('market-integration-backup-'+dt.datetime.now().strftime('%Y%m%d-%H%M%S'))
    backup.mkdir()
    for relative in ['jzo2o-code/jzo2o-fulfillment/src','jzo2o-code/jzo2o-market/src',
                     'jzo2o-code/jzo2o-gateway/src/main/resources/bootstrap.yml','ops/start-project.ps1']:
        source=ROOT/relative;dest=backup/relative
        if source.is_dir():shutil.copytree(source,dest)
        else:dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dest)
    with pymysql.connect(host=c['INFRA_HOST'],user=a['username'],password=str(a['password']),autocommit=True) as db:
        with db.cursor() as q:
            q.execute("""CREATE TABLE IF NOT EXISTS `jzo2o-market`.coupon_reservation(
                coupon_id BIGINT PRIMARY KEY, activity_id BIGINT NOT NULL, user_id BIGINT NOT NULL,
                order_id VARCHAR(36) NOT NULL, status VARCHAR(16) NOT NULL,
                discount_cents BIGINT NOT NULL, created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL, UNIQUE KEY uk_reservation_order(order_id)) ENGINE=InnoDB""")
            q.execute("""SELECT DATA_TYPE FROM information_schema.columns WHERE table_schema='jzo2o-market'
                         AND table_name='coupon_write_off' AND column_name='orders_id'""")
            if q.fetchone()[0] != 'varchar':
                q.execute('ALTER TABLE `jzo2o-market`.coupon_write_off MODIFY orders_id VARCHAR(50) NOT NULL')
            aliases={'f_market_activity':'activity','f_market_coupon':'coupon','f_market_write_off':'coupon_write_off',
                     'f_market_use_back':'coupon_use_back','f_market_reservation':'coupon_reservation'}
            for alias,table in aliases.items():
                q.execute('SELECT TABLE_TYPE FROM information_schema.tables WHERE table_schema=%s AND table_name=%s',('jzo2o-fulfillment',alias))
                existing=q.fetchone()
                if existing and existing[0]!='VIEW':raise RuntimeError('Refuse to replace existing table: '+alias)
                q.execute('CREATE OR REPLACE SQL SECURITY INVOKER VIEW `jzo2o-fulfillment`.`'+alias+'` AS SELECT * FROM `jzo2o-market`.`'+table+'`')
                rights='SELECT,UPDATE' if table=='activity' else 'SELECT,INSERT,UPDATE,DELETE'
                for schema,target in [('jzo2o-fulfillment',alias),('jzo2o-market',table)]:
                    q.execute('GRANT '+rights+' ON `'+schema+'`.`'+target+"` TO %s@'%%'",(c['FULFILLMENT_DB_USER'],))
            q.execute('GRANT SELECT,INSERT,UPDATE,DELETE ON `jzo2o-market`.coupon_reservation TO %s@\'%%\'',(c['MARKET_DB_USER'],))
    print('Prepared five updatable aliases over the same marketing records; no data copied or deleted.')
    print('Source backup:',backup.name)

if __name__=='__main__':main()
