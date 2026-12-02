"""Isolated browser fixtures; credentials are written privately, never printed."""
import importlib.util
import json
import pathlib
import sys
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('ch07',ROOT/'tests/chapter07_live.py')
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
path=ROOT/'.runtime/chapter07-browser-fixtures.json'
if sys.argv[1]=='create':
    c.t.SERVE=c.t.sql("SELECT s.id FROM `jzo2o-foundations`.serve s JOIN `jzo2o-foundations`.serve_item i ON s.serve_item_id=i.id JOIN `jzo2o-foundations`.region r ON r.id=s.region_id WHERE s.sale_status=2 AND i.active_status=2 AND r.active_status=2 LIMIT 1")[0]['id']
    active=c.create(name='第七章页面验收-进行中',totalNum=20)
    pending=c.create(name='第七章页面验收-待生效',totalNum=10,distributeStartTime=c.fmt(3600))
    f=c.order(active,pay=True)
    for i in range(11):c.t.payload(c.claim(active,c.t.BASE+40+i))
    assert c.t.wait(lambda:c.count(active)==12)
    user=c.t.BASE+40
    fixture={'activities':c.activities,'orders':c.t.fixtures,'user':user,'serve':c.t.SERVE,'createdName':'第七章页面新增-'+str(c.t.BASE)[-5:]}
    path.write_text(json.dumps(fixture),encoding='utf8')
    for role,port,key,actor in [('operation',3000,'xzb',1),('consumer',5175,'token',user)]:
        state={'cookies':[],'origins':[{'origin':'http://127.0.0.1:'+str(port),'localStorage':[{'name':key,'value':c.t.jwt(actor,4 if role=='operation' else 1)}]}]}
        (ROOT/('.runtime/chapter07-'+role+'-state.json')).write_text(json.dumps(state),encoding='utf8')
    print(json.dumps({'active':active,'pending':pending,'received':12,'used':1,'createdName':fixture['createdName']},ensure_ascii=False))
else:
    f=json.loads(path.read_text(encoding='utf8'));c.t.fixtures.extend(f['orders']);c.t.SERVE=f['serve'];c.t.cleanup()
    ids=set(f['activities']);ids.update(x['id'] for x in c.t.sql('SELECT a.id FROM f_coupon_activity a JOIN f_activity_details d ON d.activity_id=a.id WHERE d.name=%s',(f['createdName'],)))
    for id in ids:
        for table,col in [('f_coupon_usage','activity_id'),('f_coupon_validity','activity_id'),('f_coupon_claim','activity_id'),('f_activity_rules','activity_id'),('f_activity_details','activity_id'),('f_coupon_activity','id')]:c.t.sql('DELETE FROM '+table+' WHERE '+col+'=%s',(id,))
        keys=list(c.rc.scan_iter('fulfillment:coupon:{'+id+'}:*'))
        if keys:c.rc.delete(*keys)
    for file in [path,ROOT/'.runtime/chapter07-operation-state.json',ROOT/'.runtime/chapter07-consumer-state.json']:file.unlink(missing_ok=True)
    print('Isolated browser orders, activities and credentials removed.')
c.rc.close();c.t.DB.close()
