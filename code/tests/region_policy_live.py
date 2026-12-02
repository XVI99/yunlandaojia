"""Exercise regional policy against live DB/MQ. Temporarily edit one city's policy, restore in finally.

Use only in the local laboratory with no concurrent policy-editing session. Orders/providers are isolated fixtures.
"""
import concurrent.futures
import datetime as dt
import json
import os
from pathlib import Path
import time
import uuid

import pymysql
from business_flow import C, api, admin, wait

ROOT = Path(__file__).resolve().parents[1]


def main():
    root = pymysql.connect(host=C['INFRA_HOST'], user='root', password=os.environ['YUNLAN_MYSQL_ROOT_PASSWORD'],
                           autocommit=True, cursorclass=pymysql.cursors.DictCursor)
    with root.cursor() as cur:
        cur.execute("SET time_zone = '+00:00'")
        cur.execute("SELECT * FROM `jzo2o-foundations`.config_region WHERE city_code='010'")
        saved = cur.fetchone()
    assert saved
    marker = str(uuid.uuid4()); worker = int(time.time()*1000); agency = worker+1; worker2 = worker+2
    user = worker+3; ids = []; report = {}; lon, lat = 118.0, 41.2
    serve = int(admin('GET', '/api/catalog?city=010')[0]['id'])

    def sql(text, params=()):
        with root.cursor() as cur:
            cur.execute(text, params)
            return cur.fetchall()

    def setting(**fields):
        sql('UPDATE `jzo2o-foundations`.config_region SET '+','.join('`'+key+'`=%s' for key in fields)+' WHERE id=%s',
            tuple(fields.values())+(saved['id'],))

    def profile(id, role, **fields):
        return admin('POST', f'/internal/business/providers/{id}?type={role}',
                     json=dict(cityCode='010', serveIds=[str(serve)], lon=lon, lat=lat, **fields))

    def order(hours=4, order_lon=lon):
        body = dict(userId=user,serveId=serve,requestKey=str(uuid.uuid4()),
                    appointmentAt=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=hours)).isoformat(),
                    lon=order_lon,lat=lat)
        id = admin('POST','/api/orders',json=body)['id'];ids.append(id)
        wait(lambda:admin('GET',f'/internal/orders/{id}/evidence')['order']['status']=='READY')
        return id

    def contains(id, provider=worker, role=2, offers=False):
        path='/orders-dispatch/'+('agency/queryForPage' if role==3 else 'worker/queryForList') if offers else '/orders-seize/'+('agency' if role==3 else 'worker')
        return any(row['id']==id for row in api('GET',path,provider,role)['list'])

    def accept(id, provider=worker, role=2, expected=200):
        return api('POST','/orders-seize/'+('agency' if role==3 else 'worker'),provider,role,expected=expected,json={'id':id})

    def finish(id, provider=worker, role=2):
        prefix='/orders-manager/'+('agency' if role==3 else 'worker')
        if role==3:
            sql("INSERT INTO `jzo2o-fulfillment`.f_agency_staff(id,institution_id,name) VALUES(%s,%s,'policy-fixture')",(provider+100,provider))
            api('POST',prefix+'/allocation',provider,role,json={'id':id,'institutionStaffId':provider+100})
        api('POST',prefix+'/start',provider,role,json={'id':id});api('POST',prefix+'/finish',provider,role,json={'id':id})

    try:
        profile(worker,2);profile(agency,3)
        rows=sql('SELECT provider_type,capacity,radius_km FROM `jzo2o-fulfillment`.f_provider_profiles WHERE provider_id IN (%s,%s)',(worker,agency))
        assert {r['provider_type']:(r['capacity'],int(r['radius_km'])) for r in rows}=={2:(saved['staff_receive_order_max'],saved['staff_serve_radius']),3:(saved['institution_receive_order_max'],saved['institution_serve_radius'])}
        report['worker_and_agency_defaults_from_course_policy']=True
        setting(staff_receive_order_max=1,institution_receive_order_max=1,staff_serve_radius=5,institution_serve_radius=20,
                diversion_interval=120,seize_timeout_interval=1,dispatch_per_round_interval=6,dispatch_strategy=1)
        far=order(order_lon=lon+0.12)  # ~10km: outside worker radius, inside agency radius.
        assert not contains(far) and contains(far,agency,3)
        accept(far,expected=409)
        report['live_worker_and_agency_radius_limits']=True
        one,two=order(),order()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            results=list(executor.map(lambda id: _accept_status(id,worker,2),[one,two]))
        assert sorted(results)==[200,409]
        winner=one if results[0]==200 else two;finish(winner)
        report['live_worker_limit_and_concurrent_acceptance']=True
        accept(far,agency,3);another=order();accept(another,agency,3,expected=409);finish(far,agency,3)
        report['live_agency_limit']=True
        direct=order(hours=1)
        assert not contains(direct)
        wait(lambda:bool(sql("SELECT * FROM `jzo2o-fulfillment`.f_dispatch_rounds WHERE order_id=%s",(direct,))),timeout=25)
        offers=sql("SELECT provider_id FROM `jzo2o-fulfillment`.f_dispatch_offers WHERE order_id=%s AND status='OFFERED'",(direct,));assert len(offers)==1
        report['diversion_interval_routes_near_orders_to_dispatch']=True
        round_row=sql('SELECT * FROM `jzo2o-fulfillment`.f_dispatch_rounds WHERE order_id=%s',(direct,))[0]
        sql('UPDATE `jzo2o-fulfillment`.f_dispatch_rounds SET next_round_at=DATE_ADD(NOW(),INTERVAL 60 SECOND) WHERE order_id=%s',(direct,))
        time.sleep(6)
        assert sql('SELECT round_no FROM `jzo2o-fulfillment`.f_dispatch_rounds WHERE order_id=%s',(direct,))[0]['round_no']==round_row['round_no']
        sql('UPDATE `jzo2o-fulfillment`.f_dispatch_rounds SET next_round_at=DATE_SUB(NOW(),INTERVAL 1 SECOND) WHERE order_id=%s',(direct,))
        wait(lambda:sql('SELECT round_no FROM `jzo2o-fulfillment`.f_dispatch_rounds WHERE order_id=%s',(direct,))[0]['round_no']>round_row['round_no'],timeout=20)
        report['persisted_round_deadline_and_expiry_rotation']=True
        timed=order()
        assert contains(timed)
        assert not sql('SELECT * FROM `jzo2o-fulfillment`.f_dispatch_rounds WHERE order_id=%s',(timed,))
        # Simulate elapsed paid/seizure time without waiting a minute or changing the host clock.
        sql('UPDATE `jzo2o-fulfillment`.f_fulfillment SET created_at=DATE_SUB(NOW(),INTERVAL 2 MINUTE) WHERE order_id=%s',(timed,))
        wait(lambda:bool(sql('SELECT * FROM `jzo2o-fulfillment`.f_dispatch_rounds WHERE order_id=%s',(timed,))),timeout=20)
        assert contains(timed)
        report['seizure_timeout_enables_dispatch_without_removing_seizure']=True
        # Change the region limit again; an already-saved profile must obey the new value immediately.
        setting(staff_receive_order_max=2)
        third,fourth=order(),order();accept(third);accept(fourth)
        report['policy_changes_apply_without_service_restart']=True
        finish(third);finish(fourth)
        report.update(generated_at=dt.datetime.now(dt.timezone.utc).isoformat(),
                      course_policy_restored=True,fixture=marker)
    finally:
        keys=['staff_receive_order_max','institution_receive_order_max','staff_serve_radius','institution_serve_radius',
              'diversion_interval','seize_timeout_interval','dispatch_per_round_interval','dispatch_strategy']
        setting(**{key:saved[key] for key in keys})
        sql('UPDATE `jzo2o-fulfillment`.f_provider_profiles SET enabled=0 WHERE provider_id IN (%s,%s,%s)',(worker,agency,worker2))
        for id in ids:
            row=admin('GET',f'/internal/orders/{id}/evidence')['order']
            if row['status']=='READY':
                api('PUT','/orders-manager/consumer/orders/cancel',user,1,json={'id':id,'cancelReason':'regional-policy fixture cleanup'})
        root.close()
    (ROOT/'.runtime/region-policy-results.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


def _accept_status(id,provider,role):
    import requests
    from business_flow import token, BASE
    return requests.post(BASE+'/orders-seize/worker',headers={'Authorization':token(provider,role)},json={'id':id},timeout=25).status_code


if __name__=='__main__':main()
