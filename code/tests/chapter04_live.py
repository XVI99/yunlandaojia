"""第四章真实链路验收：隔离数据、真实网关/Canal/MQ/ES、定点故障与清理。

运行：python tests/chapter04_live.py。凭证只从本地私有配置读取，不打印。
仅本地开发环境执行；触发器只拒绝本次测试实体的特定写入。
"""
import base64
import datetime as dt
import hashlib
import hmac
import json
import pathlib
import secrets
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '.venv-ops/Lib/site-packages'))
import pymysql
import requests
import yaml

sys.stdout.reconfigure(encoding='utf-8')
C = json.loads((ROOT / '.runtime/runtime.json').read_text(encoding='utf-8'))
B = json.loads((ROOT / '.runtime/nacos-config-backup.json').read_text(encoding='utf-8'))
DS = next(yaml.safe_load(x['content'])['spring']['datasource'] for x in B['pageItems'] if x['dataId'] == 'shared-mysql.yaml')
DB = pymysql.connect(host=C['INFRA_HOST'], user=DS['username'], password=str(DS['password']), autocommit=True, cursorclass=pymysql.cursors.DictCursor)
BASE = 7_700_000_000_000_000_000 + secrets.randbelow(1_000_000_000)
REG, REG2, TYPE, ITEM, ITEM2, SERVE, SERVE2, SERVE3, ADDRESS = [BASE+i for i in range(9)]
USER = 9_000_000_000 + secrets.randbelow(100_000_000)
CITY, CITY2 = '91'+str(secrets.randbelow(10000)).zfill(4), '92'+str(secrets.randbelow(10000)).zfill(4)
TAG = 'chapter04-'+str(BASE)
TRIGGER_SEARCH, TRIGGER_ORDER = 'ch04_search_'+str(BASE), 'ch04_order_'+str(BASE)
ES = 'http://'+C['INFRA_HOST']+':9200/yunlan_services_v2'
report = {'generated_at':dt.datetime.now(dt.timezone.utc).isoformat(), 'checks':[], 'scope':'isolated local integration'}


def sql(statement, args=()):
    with DB.cursor() as cursor:
        cursor.execute(statement, args)
        return cursor.fetchall() if cursor.description else cursor.rowcount


def check(name, passed, **details):
    result = {'name':name, 'passed':bool(passed), **details}
    report['checks'].append(result)
    print(json.dumps(result, ensure_ascii=False), flush=True)
    if not passed:
        raise AssertionError(name)


def jwt(role=1, user=None):
    user = (1 if role == 4 else USER) if user is None else user
    enc = lambda x: base64.urlsafe_b64encode(json.dumps(x).encode()).decode().rstrip('=')
    body = enc({'alg':'HS256','typ':'JWT'})+'.'+enc({'user':{'id':user,'userType':role,'name':base64.b64encode(b'chapter04').decode()},'exp':int(time.time())+3600})
    key = C['COURSE_OPERATION_JWT_KEY' if role == 4 else 'COURSE_CUSTOMER_JWT_KEY']
    return body+'.'+base64.urlsafe_b64encode(hmac.new(key.encode(),body.encode(),hashlib.sha256).digest()).decode().rstrip('=')


def api(method, path, role=1, user=None, **kwargs):
    response = requests.request(method, 'http://127.0.0.1:11500'+path,
        headers={'Authorization':jwt(role,user), 'X-User-Type':str(role)}, timeout=20, **kwargs)
    data = response.json()
    for _ in range(3):
        if isinstance(data,dict) and data.get('code') == 200 and isinstance(data.get('data'),dict) and 'code' in data['data']:
            data = data['data']
        else:
            break
    return response.status_code, data


def success(data):
    return isinstance(data,dict) and data.get('code') == 200


def search(city=CITY, **extra):
    _, data = api('GET','/foundations/customer/serve/search',params={'cityCode':city,**extra})
    if not success(data) or not isinstance(data.get('data'),list):
        raise AssertionError('search response contract')
    return data['data']


def wait(predicate, seconds=25):
    deadline = time.monotonic()+seconds
    while time.monotonic()<deadline:
        if predicate():
            return True
        time.sleep(.3)
    return False


def document(id=SERVE):
    r = requests.get(ES+'/_doc/'+str(id),timeout=5)
    return r.json().get('_source',{}) if r.status_code==200 else {}


def internal(port, path, user=USER):
    info = base64.b64encode(json.dumps({'id':user,'userType':1}).encode()).decode()
    return requests.get('http://127.0.0.1:'+str(port)+path,headers={'USER-INFO':info},timeout=10)


def cleanup():
    sql('DROP TRIGGER IF EXISTS `jzo2o-fulfillment`.`'+TRIGGER_SEARCH+'`')
    sql('DROP TRIGGER IF EXISTS `jzo2o-fulfillment`.`'+TRIGGER_ORDER+'`')
    orders = sql('SELECT order_id FROM `jzo2o-fulfillment`.f_order_requests WHERE user_id=%s',(USER,))
    for row in orders:
        id = row['order_id']
        for table, field in [('f_order_details','order_id'),('f_order_requests','order_id'),('f_outbox','order_id')]:
            sql('DELETE FROM `jzo2o-fulfillment`.'+table+' WHERE '+field+'=%s',(id,))
        for table in ['f_orders','f_orders_0','f_orders_1','f_orders_2']:
            sql('DELETE FROM `jzo2o-fulfillment`.'+table+' WHERE id=%s AND user_id=%s',(id,USER))
    for id in [SERVE,SERVE2,SERVE3]:
        # Retain a tombstone until Canal has applied it; deleting the projection afterwards is safe.
        tombstone = json.dumps({'id':str(id),'deleted':True},separators=(',',':'))
        sql('UPDATE `jzo2o-fulfillment`.f_search_sync SET doc_json=%s,checksum=%s,revision=revision+1 WHERE doc_id=%s',
            (tombstone,hashlib.sha256(tombstone.encode()).hexdigest(),str(id)))
    existing=[str(x['doc_id']) for x in sql('SELECT doc_id FROM `jzo2o-fulfillment`.f_search_sync WHERE doc_id IN (%s,%s,%s)',(str(SERVE),str(SERVE2),str(SERVE3)))]
    if existing:
        check('cleanup_search_tombstones_applied',wait(lambda:all(document(id).get('deleted') is True for id in existing)))
    for id in [SERVE,SERVE2,SERVE3]:
        sql('DELETE FROM `jzo2o-fulfillment`.f_search_sync WHERE doc_id=%s',(str(id),))
        deleted=requests.delete(ES+'/_doc/'+str(id),timeout=5)
        if deleted.status_code not in (200,404):
            deleted.raise_for_status()
    sql('DELETE FROM `jzo2o-foundations`.serve WHERE id IN (%s,%s,%s)',(SERVE,SERVE2,SERVE3))
    sql('DELETE FROM `jzo2o-foundations`.serve_item WHERE id IN (%s,%s)',(ITEM,ITEM2))
    sql('DELETE FROM `jzo2o-foundations`.serve_type WHERE id=%s',(TYPE,))
    sql('DELETE FROM `jzo2o-foundations`.region WHERE id IN (%s,%s)',(REG,REG2))
    sql('DELETE FROM `jzo2o-customer`.address_book WHERE id=%s AND user_id=%s',(ADDRESS,USER))
    import redis
    rc=redis.Redis(host=C['COURSE_REDIS_HOST'],port=int(C['COURSE_REDIS_PORT']),password=C['COURSE_REDIS_PASSWORD'])
    rc.delete(*[f'JZ_CACHE:{name}::{id}' for name in ['HOT_SERVE','SERVE_ICON','SERVE_TYPE'] for id in [REG,REG2]],f'JZ_CACHE:SERVE_ITEM::{ITEM}',f'JZ_CACHE:SERVE_ITEM::{ITEM2}')
    rc.close()
    remaining=sql('SELECT COUNT(*) AS n FROM `jzo2o-foundations`.region WHERE id IN (%s,%s)',(REG,REG2))[0]['n']
    report['fixtures_cleaned'] = remaining == 0


try:
    check('services_ready', wait(lambda:requests.get('http://127.0.0.1:11520/actuator/health',timeout=3).status_code==200))
    sql('INSERT INTO `jzo2o-foundations`.serve_type(id,code,name,serve_type_icon,img,active_status,sort_num,create_time,update_time) VALUES(%s,%s,%s,\'\',\'\',2,1,NOW(),NOW())',(TYPE,TAG,'第四章联调家庭服务'))
    for id,city in [(REG,CITY),(REG2,CITY2)]:
        sql('INSERT INTO `jzo2o-foundations`.region(id,city_code,name,active_status,sort_num,create_time,update_time) VALUES(%s,%s,%s,2,99999,NOW(),NOW())',(id,city,'第四章联调区域'))
    for id,sort in [(ITEM,20),(ITEM2,10)]:
        sql('INSERT INTO `jzo2o-foundations`.serve_item(id,code,serve_type_id,name,serve_item_icon,img,description,detail_img,unit,reference_price,active_status,sort_num,create_time,update_time) VALUES(%s,%s,%s,%s,\'\',\'\',\'\',\'\',1,60,2,%s,NOW(),NOW())',(id,TAG+str(sort),TYPE,'第四章联调日常保洁'+str(sort),sort))
    for id,item,region,city in [(SERVE,ITEM,REG,CITY),(SERVE2,ITEM2,REG,CITY),(SERVE3,ITEM,REG2,CITY2)]:
        sql('INSERT INTO `jzo2o-foundations`.serve(id,serve_item_id,region_id,city_code,sale_status,price,is_hot,create_time,update_time) VALUES(%s,%s,%s,%s,0,60,0,NOW(),NOW())',(id,item,region,city))
    sql('INSERT INTO `jzo2o-customer`.address_book(id,user_id,name,phone,province,city,county,address,lon,lat,is_default,is_deleted,create_time,update_time) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,116.4,39.9,1,0,NOW(),NOW())',(ADDRESS,USER,'联调用户','13000000000','测试省','测试市','测试区','第四章隔离测试地址'))
    check('draft_services_not_searchable',not search())
    for id in [SERVE,SERVE2,SERVE3]:
        _, result=api('PUT',f'/foundations/operation/serve/onSale/{id}',role=4)
        check('on_sale_'+str(id-SERVE),success(result))
    check('canal_mq_es_received_on_sale',wait(lambda:len(search())==2))
    rows=search()
    check('city_isolation_and_sort', [x['id'] for x in rows]==[str(SERVE2),str(SERVE)])
    check('chinese_keyword_search',len(search(keyword='保洁'))==2)
    check('category_filter',len(search(serveTypeId=str(TYPE)))==2 and not search(serveTypeId='1'))
    status,_=api('GET','/foundations/customer/serve/search')
    check('missing_city_rejected',status==400)
    status,city_result=api('GET','/foundations/customer/serve/search',params={'cityCode':'010'})
    check('telephone_style_city_code_supported',status==200 and success(city_result))
    status,_=api('GET','/foundations/customer/serve/search',params={'cityCode':CITY,'pageSize':'abc'})
    check('invalid_pagination_rejected',status==400)
    status,page=api('GET','/foundations/customer/serve/search/page',params={'cityCode':CITY,'pageSize':1,'pageNum':2})
    check('explicit_pagination_contract',status==200 and page['data']['list'][0]['id']==str(SERVE))
    mapping=requests.get(ES+'/_mapping',timeout=5).json()['yunlan_services_v2']['mappings']['properties']
    check('ik_index_and_search_analyzers',all(mapping[k].get('analyzer')=='ik_max_word' and mapping[k].get('search_analyzer')=='ik_smart' for k in ['serveItemName','serveTypeName']))
    _,result=api('PUT',f'/foundations/operation/serve/{SERVE}',role=4,params={'price':'80.00'})
    check('price_change_committed',success(result))
    price_synced=wait(lambda:float(document().get('price',0))==80)
    if not price_synced:
        print('Price sync evidence:',sql('SELECT price FROM `jzo2o-foundations`.serve WHERE id=%s',(SERVE,)),sql('SELECT revision,doc_json FROM `jzo2o-fulfillment`.f_search_sync WHERE doc_id=%s',(str(SERVE),)),document(),flush=True)
    check('price_change_reaches_es',price_synced)
    for action,expected in [('onHot',1),('offHot',0)]:
        _,result=api('PUT',f'/foundations/operation/serve/{action}/{SERVE}',role=4)
        check(action+'_reaches_es',success(result) and wait(lambda:document().get('isHot')==expected))
    _,result=api('PUT',f'/foundations/operation/serve-item/{ITEM}',role=4,json={'name':'第四章联调深度保洁','sortNum':5,'unit':1})
    check('item_change_updates_all_regions',success(result) and wait(lambda:all(document(id).get('serveItemName')=='第四章联调深度保洁' for id in [SERVE,SERVE3])))
    check('updated_sort_applied',wait(lambda:search()[0]['id']==str(SERVE)))
    _,result=api('PUT',f'/foundations/operation/serve-type/{TYPE}',role=4,json={'name':'第四章联调居家服务','sortNum':2})
    check('category_change_updates_all_documents',success(result) and wait(lambda:all(document(id).get('serveTypeName')=='第四章联调居家服务' for id in [SERVE,SERVE2,SERVE3])))
    # Database failure after the business update must roll back both source and projection.
    revision=sql('SELECT revision FROM `jzo2o-fulfillment`.f_search_sync WHERE doc_id=%s',(str(SERVE),))[0]['revision']
    sql('CREATE TRIGGER `jzo2o-fulfillment`.`'+TRIGGER_SEARCH+'` BEFORE UPDATE ON `jzo2o-fulfillment`.f_search_sync FOR EACH ROW BEGIN IF NEW.doc_id=\''+str(SERVE)+'\' AND JSON_UNQUOTE(JSON_EXTRACT(NEW.doc_json,\'$.price\'))=\'77.77\' THEN SIGNAL SQLSTATE \'45000\' SET MESSAGE_TEXT=\'chapter04 isolated projection failure\'; END IF; END')
    _,result=api('PUT',f'/foundations/operation/serve/{SERVE}',role=4,params={'price':'77.77'})
    current=sql('SELECT price FROM `jzo2o-foundations`.serve WHERE id=%s',(SERVE,))[0]['price']
    now_revision=sql('SELECT revision FROM `jzo2o-fulfillment`.f_search_sync WHERE doc_id=%s',(str(SERVE),))[0]['revision']
    check('source_and_projection_rollback_together',not success(result) and float(current)==80 and now_revision==revision)
    sql('DROP TRIGGER `jzo2o-fulfillment`.`'+TRIGGER_SEARCH+'`')
    service=internal(11509,f'/foundations/inner/serve/{SERVE}').json()
    check('internal_service_detail',str(service.get('id'))==str(SERVE) and service.get('serveTypeName')=='第四章联调居家服务')
    address=internal(11502,f'/customer/inner/address-book/{ADDRESS}').json()
    check('internal_address_detail',str(address.get('id'))==str(ADDRESS))
    denied=internal(11502,f'/customer/inner/address-book/{ADDRESS}',USER+1)
    check('internal_address_ownership',denied.status_code!=200 or str(denied.json().get('id'))!=str(ADDRESS))
    appointment=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(days=2)).astimezone(dt.timezone(dt.timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S')
    booking={'serveId':str(SERVE),'addressBookId':str(ADDRESS),'purNum':2,'serveStartTime':appointment}
    _,result=api('POST','/orders-manager/consumer/orders/place',json=booking)
    check('booking_succeeds',success(result))
    order=result['data']['id']
    _,again=api('POST','/orders-manager/consumer/orders/place',json=booking)
    check('booking_idempotency',success(again) and again['data']['id']==order)
    _,detail=api('GET','/orders-manager/consumer/orders/'+order)
    value=detail['data']
    check('booking_snapshots_quantity_amount_and_address',float(value['totalAmount'])==160 and value['purNum']==2 and value['ordersStatus']==0 and value.get('serveTypeName')=='第四章联调居家服务' and value.get('serveAddress')=='第四章隔离测试地址')
    check('appointment_time_round_trip',value['serveStartTime']==appointment)
    created=dt.datetime.strptime(value['createTime'],'%Y-%m-%d %H:%M:%S').replace(tzinfo=dt.timezone(dt.timedelta(hours=8)))
    # 创建时间来自 MySQL；使用同一数据库时钟核对，避免把宿主机/虚拟机时钟差当成时区错误。
    database_now=sql('SELECT UTC_TIMESTAMP() AS current_utc')[0]['current_utc'].replace(tzinfo=dt.timezone.utc)
    check('creation_time_matches_database_utc',abs((database_now-created).total_seconds())<10)
    # Force a later write in the order transaction to fail, then inspect all physical order tables.
    sql('CREATE TRIGGER `jzo2o-fulfillment`.`'+TRIGGER_ORDER+'` BEFORE INSERT ON `jzo2o-fulfillment`.f_order_details FOR EACH ROW BEGIN IF JSON_UNQUOTE(JSON_EXTRACT(NEW.address_json,\'$.id\'))=\''+str(ADDRESS)+'\' THEN SIGNAL SQLSTATE \'45000\' SET MESSAGE_TEXT=\'chapter04 isolated order failure\'; END IF; END')
    before=sql('SELECT COUNT(*) AS n FROM `jzo2o-fulfillment`.f_order_requests WHERE user_id=%s',(USER,))[0]['n']
    _,failed=api('POST','/orders-manager/consumer/orders/place',json={**booking,'purNum':3})
    after=sql('SELECT COUNT(*) AS n FROM `jzo2o-fulfillment`.f_order_requests WHERE user_id=%s',(USER,))[0]['n']
    total=sum(sql('SELECT COUNT(*) AS n FROM `jzo2o-fulfillment`.'+t+' WHERE user_id=%s',(USER,))[0]['n'] for t in ['f_orders_0','f_orders_1','f_orders_2'])
    check('order_failure_rolls_back_order_and_request',not success(failed) and before==after==total==1)
    sql('DROP TRIGGER `jzo2o-fulfillment`.`'+TRIGGER_ORDER+'`')
    _,result=api('POST','/orders-manager/consumer/orders/place',user=USER+1,json=booking)
    check('booking_rejects_other_users_address',not success(result))
    _,result=api('PUT',f'/foundations/operation/serve/offSale/{SERVE}',role=4)
    check('off_sale_disappears_from_search',success(result) and wait(lambda:all(x['id']!=str(SERVE) for x in search())))
    _,result=api('POST','/orders-manager/consumer/orders/place',json={**booking,'purNum':4})
    check('booking_rejects_off_sale_service',not success(result))
except Exception as error:
    report['failure_type']=type(error).__name__
    print('Verification failed:',type(error).__name__,str(error),flush=True)
finally:
    try:
        cleanup()
    except Exception as error:
        report['cleanup_error_type']=type(error).__name__
        print('Cleanup failed:',type(error).__name__,flush=True)
    DB.close()
    report['all_passed']=bool(report['checks']) and all(x['passed'] for x in report['checks']) and report.get('fixtures_cleaned',False) and 'failure_type' not in report
    (ROOT/'.runtime/chapter04-live-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('All checks passed:',report['all_passed'],flush=True)
sys.exit(0 if report['all_passed'] else 1)
