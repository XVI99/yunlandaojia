"""Allow the marketing record view to read only the required customer profile columns."""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql
import yaml
config=json.loads((ROOT/'.runtime/runtime.json').read_text(encoding='utf8'))
backup=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf8'))
mysql=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in backup['pageItems'] if x['dataId']=='shared-mysql.yaml')
with pymysql.connect(host=config['INFRA_HOST'],user=mysql['username'],password=str(mysql['password']),autocommit=True) as db:
    with db.cursor() as q:
        q.execute("GRANT SELECT(id,nickname,phone,is_deleted) ON `jzo2o-customer`.common_user TO 'yunlan_app'@'%'")
print('Coupon claim records can read customer id, nickname, phone and deletion status. No customer writes granted.')
