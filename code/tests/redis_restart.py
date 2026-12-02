"""Restart only the newly provisioned persistent Redis, retaining all data and mounts."""
import json
import os
from pathlib import Path
import time
import requests
import redis
import paramiko

ROOT=Path(__file__).resolve().parents[1]
C=json.loads((ROOT/'.runtime/runtime.json').read_text())
BASE='http://127.0.0.1:11520'


def call(method,path,admin=False,**kwargs):
    role='ADMIN' if admin else 'CLIENT'
    r=requests.request(method,BASE+path,headers={'Authorization':'Bearer '+C[f'FULFILLMENT_{role}_KEY']},timeout=10,**kwargs)
    r.raise_for_status();return r.json()


def main():
    activity=call('POST','/internal/coupons?stock=1',True)['activityId'];user=9800001
    call('PUT',f'/internal/experiments/coupons/{activity}?enabled=true',True)
    call('POST',f'/api/coupons/{activity}/claim?userId={user}')
    r=redis.Redis(host=C['INFRA_HOST'],port=int(C['REDIS_PORT']),password=C['REDIS_PASSWORD'],db=8,socket_timeout=3)
    key=f'fulfillment:coupon:{{{activity}}}:'
    assert r.hget(key+'pending',str(user)) is not None
    assert r.info('persistence')['aof_enabled']==1
    ssh=paramiko.SSHClient();ssh.load_system_host_keys()
    ssh.connect(C['INFRA_HOST'],username='root',password=os.environ['YUNLAN_VM_PASSWORD'],look_for_keys=False,allow_agent=False)
    _,stdout,stderr=ssh.exec_command('docker restart yunlan-redis',timeout=20)
    if stdout.channel.recv_exit_status()!=0:raise RuntimeError(stderr.read().decode())
    ssh.close()
    until=time.monotonic()+20
    while time.monotonic()<until:
        try:
            if r.ping():break
        except redis.RedisError:time.sleep(.2)
    assert r.sismember(key+'users',str(user))
    assert r.get(key+'stock')==b'0'
    assert r.hget(key+'pending',str(user)) is not None or r.hget(key+'dead',str(user)) is not None
    call('PUT',f'/internal/experiments/coupons/{activity}?enabled=false',True)
    if r.hget(key+'dead',str(user)) is not None:call('POST',f'/internal/coupons/{activity}/retry?userId={user}',True)
    while time.monotonic()<until:
        if call('GET',f'/api/coupons/{activity}/receipt?userId={user}')['status']=='PERSISTED':break
        time.sleep(.2)
    else:raise RuntimeError('receipt was not persisted after Redis recovery')
    response=requests.post(BASE+f'/api/coupons/{activity}/claim?userId={user}',headers={'Authorization':'Bearer '+C['FULFILLMENT_CLIENT_KEY']})
    assert response.status_code==409
    result={'test':'isolated_redis_restart','passed':True,'aof_enabled':True,'accepted_claim_retained':True,'receipt_persisted':True,'duplicate_claim_status':409}
    (ROOT/'.runtime/redis-restart-results.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
