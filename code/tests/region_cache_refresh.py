"""Verify the real gateway and Redis eviction; restore pre-existing cache bytes/TTLs afterwards."""
import datetime as dt
import json
import time
from pathlib import Path

import pymysql
import redis
import requests
import yaml
from business_flow import C, token

ROOT = Path(__file__).resolve().parents[1]


def main():
    backup = json.loads((ROOT / '.runtime/nacos-config-backup.json').read_text(encoding='utf-8-sig'))
    settings = next(yaml.safe_load(row['content'])['spring']['redis'] for row in backup['pageItems']
                    if row['dataId'] == 'shared-redis-cluster.yaml')
    cache = redis.Redis(host=settings['host'], port=settings['port'], password=settings['password'],
                        db=settings.get('database', 0), socket_timeout=5)
    db = pymysql.connect(host=C['INFRA_HOST'], user=C['FULFILLMENT_DB_USER'],
                         password=C['FULFILLMENT_DB_PASSWORD'], database='jzo2o-foundations')
    with db.cursor() as cursor:
        cursor.execute('SELECT id FROM region ORDER BY id LIMIT 1')
        region = cursor.fetchone()[0]
    db.close()
    other = 8999999999999999999
    names = ['JZ_CACHE:SERVE_ICON', 'JZ_CACHE:HOT_SERVE', 'JZ_CACHE:SERVE_TYPE']
    removed = ['JZ_CACHE::ACTIVE_REGIONS'] + [f'{name}::{region}' for name in names]
    retained = [f'{name}::{other}' for name in names] + [f'JZ_CACHE:SERVE_ITEM::{other}']
    saved = {key: (cache.get(key), cache.pttl(key), time.monotonic()) for key in removed + retained}
    headers = {'Authorization': token(1, 4)}
    base = 'http://127.0.0.1:11500/foundations/operation/region/refreshRegionRelateCaches/'
    # A listening HTTP port can precede Nacos/load-balancer registration after a restart.
    deadline=time.monotonic()+45
    while True:
        ready=requests.get('http://127.0.0.1:11500/foundations/operation/region/activeRegionList',headers=headers,timeout=10)
        if ready.status_code==200 and ready.json().get('code')==200:
            break
        assert time.monotonic()<deadline, 'foundations gateway route did not become ready'
        time.sleep(.5)
    try:
        for key in removed + retained:
            cache.set(key, b'"cache-refresh-verification"', ex=120)
        response=requests.put(base+str(region),headers={'Authorization':token(9911001,1)},timeout=20)
        assert response.status_code!=200 or response.json()['code']!=200
        assert all(cache.exists(key) for key in removed), 'customer was allowed to evict'
        response = requests.put(base + str(region), headers=headers, timeout=20)
        response.raise_for_status()
        assert response.json()['code'] == 200, 'refresh failed'
        assert all(not cache.exists(key) for key in removed), 'target entries not evicted'
        assert all(cache.exists(key) for key in retained), 'unrelated entry was evicted'
        response = requests.put(base + str(region), headers=headers, timeout=20)
        assert response.status_code == 200 and response.json()['code'] == 200
        for key in removed:
            cache.set(key, b'"invalid-region-must-not-evict"', ex=120)
        response = requests.put(base + str(other), headers=headers, timeout=20)
        assert response.status_code != 200 or response.json()['code'] != 200
        assert all(cache.exists(key) for key in removed), 'invalid ID evicted valid caches'
        # Remove the synthetic value before exercising the real lazy loader.
        cache.delete(f'JZ_CACHE:SERVE_ICON::{region}')
        fresh = requests.get('http://127.0.0.1:11500/foundations/customer/serve/firstPageServeList',
                             params={'regionId': region}, headers={'Authorization': token(9911001, 1)}, timeout=20)
        fresh.raise_for_status()
        assert fresh.json()['code'] == 200 and isinstance(fresh.json()['data'], list)
        assert cache.exists(f'JZ_CACHE:SERVE_ICON::{region}'), 'read did not rebuild cache'
        report = {'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(),
                  'live_gateway_and_redis': True, 'four_target_entries_evicted': True,
                  'customer_cannot_refresh': True,
                  'other_regions_and_items_preserved': True, 'repeat_refresh': True,
                  'invalid_region_no_eviction': True, 'home_cache_rebuilt_on_read': True}
        (ROOT / '.runtime/region-cache-results.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report, indent=2))
    finally:
        for key, (value, ttl, started) in saved.items():
            if value is None:
                cache.delete(key)
            elif ttl == -1:
                cache.set(key, value)
            else:
                remaining = ttl - int((time.monotonic() - started) * 1000)
                if remaining > 0:
                    cache.set(key, value, px=remaining)
                else:
                    cache.delete(key)


if __name__ == '__main__':
    main()
