"""Read marketing schema and counts without exposing configuration or user records."""
import json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql, yaml
c=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf8'))
b=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
a=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in b['pageItems'] if x['dataId']=='shared-mysql.yaml')
with pymysql.connect(host=c['INFRA_HOST'],user=a['username'],password=str(a['password']),autocommit=True) as db:
    with db.cursor() as q:
        q.execute('SHOW TABLES FROM `jzo2o-market`')
        tables=[r[0] for r in q.fetchall()]
        for table in tables:
            if table not in ('activity','coupon','coupon_write_off','coupon_use_back'): continue
            q.execute('SHOW CREATE TABLE `jzo2o-market`.`'+table+'`')
            print(q.fetchone()[1])
            q.execute('SELECT COUNT(*) FROM `jzo2o-market`.`'+table+'`')
            print('row_count:',q.fetchone()[0])
