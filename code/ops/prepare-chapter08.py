"""Non-destructive schema preparation for canonical course coupon claims."""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql,yaml,redis

def main():
    c=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf8'))
    backup=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
    a=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in backup['pageItems'] if x['dataId']=='shared-mysql.yaml')
    with pymysql.connect(host=c['INFRA_HOST'],user=a['username'],password=str(a['password']),autocommit=True) as db:
        with db.cursor() as q:
            # Supplied seed data already contains repeated claims. Preserve it and introduce
            # a separate receipt constraint for all new claims, rather than deleting history.
            q.execute('''CREATE TABLE IF NOT EXISTS `jzo2o-market`.coupon_claim_receipt(
                activity_id BIGINT NOT NULL,user_id BIGINT NOT NULL,coupon_id BIGINT NOT NULL,
                PRIMARY KEY(activity_id,user_id),UNIQUE KEY uk_claim_coupon(coupon_id)) ENGINE=InnoDB''')
            q.execute('''INSERT IGNORE INTO `jzo2o-market`.coupon_claim_receipt(activity_id,user_id,coupon_id)
                SELECT activity_id,user_id,MIN(id) FROM `jzo2o-market`.coupon GROUP BY activity_id,user_id''')
            q.execute("GRANT SELECT,INSERT,UPDATE,DELETE ON `jzo2o-market`.coupon_claim_receipt TO %s@'%%'",(c['MARKET_DB_USER'],))
    r=redis.Redis(host=c['INFRA_HOST'],port=int(c.get('REDIS_PORT',6380)),password=c['REDIS_PASSWORD'],db=8,decode_responses=True)
    recovered=0
    for key in r.scan_iter('course:coupon:{*}:pending'):
        activity=key.split('{',1)[1].split('}',1)[0]
        if activity.isdecimal() and r.hlen(key):r.sadd('course:coupon:active',activity);recovered+=1
    print('Prepared unique coupon receipt constraint and pending activity index; users are queried through CommonUserApi.')
    print('Recovered pending activities:',recovered)

if __name__=='__main__':main()
