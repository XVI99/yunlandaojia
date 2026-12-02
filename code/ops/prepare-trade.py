"""Configure the supplied trade module without replacing merchant or transaction rows."""
import json
import pathlib
import secrets
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.venv-ops/Lib/site-packages'))
import pymysql
import yaml

config_path=ROOT/'.runtime/runtime.json'
config=json.loads(config_path.read_text(encoding='utf-8-sig'))
backup=json.loads((ROOT/'.runtime/nacos-config-backup.json').read_text(encoding='utf-8-sig'))
admin=next(yaml.safe_load(x['content'])['spring']['datasource'] for x in backup['pageItems'] if x['dataId']=='shared-mysql.yaml')
config.setdefault('TRADE_INTERNAL_KEY',secrets.token_urlsafe(36))
config.setdefault('TRADE_DB_USER','yunlan_trade')
config.setdefault('TRADE_DB_PASSWORD',secrets.token_urlsafe(32))
config.setdefault('TRADE_ENTERPRISE_ID',0)
config['TRADE_URL']='http://127.0.0.1:11505'
config.pop('PAYMENT_MODE',None)
db=pymysql.connect(host=config['INFRA_HOST'],user=admin['username'],password=str(admin['password']),autocommit=True)
with db.cursor() as cursor:
    cursor.execute('SHOW TABLES FROM `jzo2o-trade`')
    if not {'pay_channel','trading','refund_record'}.issubset({row[0] for row in cursor.fetchall()}):
        raise RuntimeError('The supplied trade schema is missing; no tables overwritten.')
    cursor.execute('CREATE USER IF NOT EXISTS %s@\'%%\' IDENTIFIED BY %s',(config['TRADE_DB_USER'],config['TRADE_DB_PASSWORD']))
    for table in ['pay_channel','trading','refund_record']:
        cursor.execute('GRANT SELECT,INSERT,UPDATE,DELETE ON `jzo2o-trade`.'+table+' TO %s@\'%%\'',(config['TRADE_DB_USER'],))
db.close()
config_path.write_text(json.dumps(config,indent=2,ensure_ascii=False),encoding='utf8')
def property_value(value):
    text=str(value)
    if '${' in text: raise ValueError('Unsupported placeholder in local configuration')
    return text.replace('\\','\\\\').replace('\r','\\r').replace('\n','\\n').replace(' ','\\ ')

keys=['INFRA_HOST','TRADE_DB_USER','TRADE_DB_PASSWORD','TRADE_INTERNAL_KEY',
      'COURSE_REDIS_HOST','COURSE_REDIS_PORT','COURSE_REDIS_PASSWORD',
      'FULFILLMENT_MQ_USER','FULFILLMENT_MQ_PASSWORD']
values={key:config[key] for key in keys}
values.update({key:str(config.get(key,False)).lower() for key in
               ['TRADE_PAYMENTS_ENABLED','TRADE_SANDBOX_ONLY','TRADE_CALLBACKS_ENABLED']})
values.update(NACOS_USERNAME='unused',NACOS_PASSWORD='unused',
              NACOS_ADDR=config['INFRA_HOST']+':8848',NACOS_NAMESPACE='local')
(ROOT/'.runtime/trade-local.properties').write_text('# Private generated settings; do not commit.\n'+
    ''.join(key+'='+property_value(value)+'\n' for key,value in values.items()),encoding='utf8')
# Both IDEA launches and scripts receive the dedicated credentials, never browser storage.
properties=ROOT/'.runtime/fulfillment-idea.properties'
text=properties.read_text(encoding='utf-8-sig') if properties.exists() else ''
lines=[x for x in text.splitlines() if not x.startswith(('app.trade-url=','app.trade-key=','app.trade-enterprise-id='))]
lines+=['app.trade-url='+config['TRADE_URL'],'app.trade-key='+config['TRADE_INTERNAL_KEY'],
        'app.trade-enterprise-id='+str(config['TRADE_ENTERPRISE_ID'])]
properties.write_text('\n'.join(lines)+'\n',encoding='utf8')
print('Supplied TradeApplication configured on 11505; merchant and transaction rows retained.')
print('Merchant settings retained. Payment flags synchronized for scripts and IDEA.')
