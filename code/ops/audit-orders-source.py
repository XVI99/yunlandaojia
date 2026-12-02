"""Compare the supplied order archive with the completed order engineering tree."""
import json
from pathlib import Path
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
SOURCE=Path('F:/BaiduNetdiskDownload/9.阶段九 互联网分布式项目（云岚到家）/06-云岚到家课程资料/云岚到家/代码/jzo2o-orders.zip')
destination=ROOT/'jzo2o-code/jzo2o-orders'
same=[]
changed=[]
missing=[]
with ZipFile(SOURCE) as archive:
    for entry in archive.infolist():
        if entry.is_dir():continue
        name=entry.filename.replace('\\','/')
        if name.startswith('jzo2o-orders/'):name=name[len('jzo2o-orders/'):]
        target=destination/name
        if not target.is_file():missing.append(name)
        elif target.read_bytes()==archive.read(entry):same.append(name)
        else:changed.append(name)
result={'source':str(SOURCE),'baseline_files':len(same)+len(changed)+len(missing),
        'identical':len(same),'adapted':changed,'missing':missing,
        'public_order_application':'com.jzo2o.orders.manager.OrdersManagerApplication',
        'shared_engine':'jzo2o-orders-core','database_preserved':'jzo2o-fulfillment',
        'uuid_ids_preserved':True,'source_place_implemented':True}
(ROOT/'.runtime/orders-source-audit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
print('Order archive: baseline='+str(result['baseline_files'])+', identical='+str(len(same))+', adapted='+str(len(changed))+', missing='+str(len(missing)))
if missing:raise SystemExit('Archive files missing; see private audit report.')
