"""Persistence/authorization checks for original-client completion, hiding, cancellation and export."""
import io,json,zipfile
from pathlib import Path
import requests
from business_flow import api,token,USER,OTHER,WORKER,C
BASE='http://127.0.0.1:11520'
def main():
    rows=api('GET','/orders-history/consumer/orders/list')['list'];order=next(x for x in rows if x['ordersStatus']==500 and str(x['serveProviderId'])==str(WORKER));id=order['id']
    api('DELETE',f'/orders-manager/worker/serve/{id}',WORKER,2)
    hidden=api('GET','/orders-history/worker/orders/list',WORKER,2)['list'];assert not any(x['id']==id for x in hidden)
    assert api('GET',f'/orders-history/consumer/orders/{id}')['orderInfo']['id']==id
    api('PUT',f'/orders-manager/consumer/orders/hide/{id}',OTHER,expected=403)
    active=api('GET','/orders-manager/operation/orders/page',1,4)['list'];cancelled=next(x for x in active if x['ordersStatus']==700)
    audit=api('GET',f"/orders-manager/operation/orders/aggregation/{cancelled['id']}",1,4)
    assert audit['ordersCancelInfo']['cancelReason'] and audit['ordersRefundInfo']['status']=='SUCCESS'
    headers={'Authorization':token(1,4)}
    response=requests.get(BASE+'/orders-history/operation/orders-statistics/downloadStatistics',headers=headers,timeout=20);response.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(response.content)) as z:assert 'xl/worksheets/sheet1.xml' in z.namelist();assert b'SIMULATOR' in z.read('xl/worksheets/sheet1.xml')
    first=api('GET','/orders-history/operation/orders/page',1,4,params={'pageNo':1,'pageSize':2})
    second=api('GET','/orders-history/operation/orders/page',1,4,params={'pageNo':2,'pageSize':2})
    assert len(first['list'])==len(second['list'])==2 and not ({x['id'] for x in first['list']}&{x['id'] for x in second['list']})
    future=api('GET','/orders-history/operation/orders/page',1,4,params={'minSortTime':'2099-01-01 00:00:00','maxSortTime':'2099-12-31 23:59:59'})
    assert future['total']==0
    api('GET','/orders-history/operation/orders/page',1,4,expected=400,params={'minSortTime':'bad-date'})
    result={'actor_scoped_persistent_hiding':True,'consumer_history_preserved':True,'cancel_and_refund_audit':True,'xlsx_export':True,'history_pagination_disjoint':True,'history_date_filters':True}
    Path('.runtime/business-edge-results.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
if __name__=='__main__':main()
