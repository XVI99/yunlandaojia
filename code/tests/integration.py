"""Run against dedicated fulfillment DB/vhost; no existing course rows are modified."""
import concurrent.futures
import datetime as dt
import json
from pathlib import Path
import time
import uuid

import pika
import pymysql
import requests

ROOT = Path(__file__).resolve().parents[1]
C = json.loads((ROOT / ".runtime/runtime.json").read_text())
BASE = "http://127.0.0.1:11520"
AI = "http://127.0.0.1:11521"
RESULTS = []


def headers(role="CLIENT"):
    return {"Authorization": "Bearer " + C[f"FULFILLMENT_{role}_KEY"]}


def call(method, path, role="CLIENT", **kwargs):
    response = requests.request(method, BASE + path, headers=headers(role), timeout=15, **kwargs)
    if response.status_code >= 400:
        raise AssertionError((path, response.status_code, response.text[:500]))
    return response.json()


def wait(predicate, timeout=25):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        value = predicate()
        if value:
            return value
        time.sleep(.2)
    raise AssertionError("condition did not become true")


def booking(serve):
    return {"userId": 9200001, "serveId": serve, "requestKey": str(uuid.uuid4()),
            "appointmentAt": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).isoformat()}


def evidence(order):
    return call("GET", f"/internal/orders/{order}/evidence", "ADMIN")


def record(name, details, started):
    RESULTS.append({"test": name, "passed": True, "duration_seconds": round(time.monotonic()-started, 3), **details})
    print(name, "PASS", flush=True)


def main():
    serve = call("GET", "/api/catalog?city=010")[0]["id"]
    start = time.monotonic()
    body = booking(serve)
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        rows = list(pool.map(lambda _: call("POST", "/api/orders", json=body), range(24)))
    assert len({row["id"] for row in rows}) == 1
    order = rows[0]["id"]
    wait(lambda: evidence(order)["order"]["status"] == "READY")
    changed = dict(body, serveId=serve + 1)
    assert requests.post(BASE+"/api/orders", headers=headers(), json=changed).status_code == 409
    record("booking_idempotency", {"requests": 24, "unique_orders": 1, "conflicting_key_status": 409}, start)

    start = time.monotonic()
    def accept(actor):
        return requests.post(BASE+f"/api/orders/{order}/accept?actorId={actor}", headers=headers(), timeout=15).status_code
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        statuses = list(pool.map(accept, range(9300001,9300021)))
    assert statuses.count(200) == 1 and statuses.count(409) == 19
    assigned = evidence(order)["order"]
    call("POST", f"/api/orders/{order}/start?actorId={assigned['provider_id']}")
    call("POST", f"/api/orders/{order}/complete?actorId={assigned['provider_id']}")
    record("single_provider_fulfillment", {"competing_providers": 20, "successful_accepts": 1, "final_status": evidence(order)["order"]["status"]}, start)

    start = time.monotonic()
    event = evidence(order)["events"][0]
    connection = pika.BlockingConnection(pika.ConnectionParameters(C["INFRA_HOST"], virtual_host="/yunlan-fulfillment", credentials=pika.PlainCredentials(C["FULFILLMENT_MQ_USER"], C["FULFILLMENT_MQ_PASSWORD"])))
    channel = connection.channel()
    for _ in range(20):
        channel.basic_publish(exchange="yunlan.fulfillment", routing_key="created", body=json.dumps({"eventId":event["id"],"orderId":order,"type":"ORDER_CREATED"}))
    connection.close()
    time.sleep(2)
    data=evidence(order)
    assert len(data["consumed"]) == len(data["fulfillment"]) == 1 and data["order"]["status"] == "COMPLETED"
    record("duplicate_delivery", {"redeliveries":20, "fulfillment_records":1, "final_status":"COMPLETED"}, start)

    start=time.monotonic()
    before=evidence(order)['order']
    archived=call('POST',f'/internal/orders/{order}/archive','ADMIN')
    assert archived['status']=='ARCHIVED'
    after=call('GET',f"/api/orders/{order}?userId={before['user_id']}")
    assert after['id']==before['id'] and after['status']=='COMPLETED' and after['total_cents']==before['total_cents']
    retried=call('POST','/api/orders',json=body)
    assert retried['id']==order
    assert call('POST',f'/internal/orders/{order}/archive','ADMIN')['status']=='ALREADY_ARCHIVED'
    record('tidb_archive',{'read_back_verified':True,'booking_idempotency_preserved':True,'hot_row_archived':True},start)

    start=time.monotonic()
    routed=[]
    db=pymysql.connect(host=C['INFRA_HOST'],user=C['FULFILLMENT_DB_USER'],password=C['FULFILLMENT_DB_PASSWORD'],database='jzo2o-fulfillment',autocommit=True)
    try:
        for user in [9700000,9700001,9700002]:
            created=call('POST','/api/orders',json=dict(booking(serve),userId=user))
            shard=user%3
            with db.cursor() as cursor:
                cursor.execute(f'SELECT COUNT(*) FROM f_orders_{shard} WHERE id=%s',(created['id'],))
                assert cursor.fetchone()[0]==1
            routed.append(shard)
    finally:db.close()
    assert len(set(routed))==3
    record('sharding_route',{'physical_tables':3,'verified_routes':routed,'databases':1},start)

    start = time.monotonic()
    activity = call("POST", "/internal/coupons?stock=100", "ADMIN")["activityId"]
    users = [9400000+i%250 for i in range(500)]
    def claim(user):
        r=requests.post(BASE+f"/api/coupons/{activity}/claim?userId={user}",headers=headers(),timeout=20)
        return user,r.status_code
    with concurrent.futures.ThreadPoolExecutor(max_workers=100) as pool:
        results=list(pool.map(claim,users))
    accepted=[u for u,s in results if s==202]
    assert len(accepted)==len(set(accepted))==100
    wait(lambda: all(call("GET",f"/api/coupons/{activity}/receipt?userId={u}")["status"]=="PERSISTED" for u in accepted),timeout=30)
    stats=call("GET","/internal/metrics","ADMIN")
    row=next(x for x in stats["couponActivities"] if x["id"]==activity)
    assert row["remaining"]==0
    record("coupon_concurrency", {"requests":500,"workers":100,"stock":100,"accepted":len(accepted),"duplicate_receipts":0,"remaining":0,"throttled_requests":sum(s==429 for _,s in results)},start)

    start=time.monotonic()
    activity=call('POST','/internal/coupons?stock=1','ADMIN')['activityId']
    call('PUT',f'/internal/experiments/coupons/{activity}?enabled=true','ADMIN')
    call('POST',f'/api/coupons/{activity}/claim?userId=9500001')
    wait(lambda:bool(call('GET',f'/internal/coupons/{activity}/failures','ADMIN')),timeout=20)
    assert call('GET',f'/api/coupons/{activity}/receipt?userId=9500001')['status']=='NOT_PERSISTED'
    call('PUT',f'/internal/experiments/coupons/{activity}?enabled=false','ADMIN')
    call('POST',f'/internal/coupons/{activity}/retry?userId=9500001','ADMIN')
    wait(lambda:call('GET',f'/api/coupons/{activity}/receipt?userId=9500001')['status']=='PERSISTED')
    record('coupon_failed_persistence',{'automatic_attempts':5,'failed_entry_retained':True,'operator_retry_persisted':True},start)

    for fault in ["PUBLISH_FAILURE","CONSUMER_FAILURE","STATE_NOT_ADVANCED"]:
        start=time.monotonic()
        order=call("POST",f"/internal/experiments/orders?fault={fault}","ADMIN",json=booking(serve))["id"]
        if fault=="PUBLISH_FAILURE":
            wait(lambda: evidence(order)["events"][0]["attempts"]>=1)
        elif fault=="CONSUMER_FAILURE":
            wait(lambda: evidence(order)["events"][0]["status"]=="SENT");time.sleep(3)
        else:
            wait(lambda: bool(evidence(order)["consumed"]))
        incident=requests.post(AI+"/incidents",headers={"Authorization":"Bearer "+C["AI_READER_KEY"]},json={"order_id":order,"mode":"rules"},timeout=30)
        assert incident.status_code==200,incident.text
        data=incident.json(); assert data["state"]["diagnosis"]["root_cause"]==fault,data
        assert data["awaiting_approval"]
        incident_id=data["incident_id"]
        denied=requests.post(AI+f"/incidents/{incident_id}/approval",headers={"Authorization":"Bearer "+C["AI_READER_KEY"]},json={"approved":True})
        assert denied.status_code==403
        call("PUT",f"/internal/faults/{order}","ADMIN",json={"type":fault,"enabled":False})
        recovered=time.monotonic()
        response=requests.post(AI+f"/incidents/{incident_id}/approval",headers={"Authorization":"Bearer "+C["AI_OPERATOR_KEY"]},json={"approved":True},timeout=30)
        assert response.status_code==200,response.text
        wait(lambda: evidence(order)["order"]["status"]=="READY")
        response=requests.post(AI+f"/incidents/{incident_id}/verify",headers={"Authorization":"Bearer "+C["AI_READER_KEY"]},timeout=30)
        assert response.json()["state"]["verification"]["recovered"] is True,response.text
        record("fault_"+fault,{"diagnosis_backend":"rules","unauthorized_approval_status":403,"recovered":True,"recovery_seconds":round(time.monotonic()-recovered,3)},start)

    assert requests.get(BASE+"/internal/metrics",headers=headers()).status_code==403
    assert requests.post(BASE+"/internal/coupons?stock=1",headers=headers("DIAGNOSTIC")).status_code==403
    output={"generated_at":dt.datetime.now(dt.timezone.utc).isoformat(),"environment":{"infra_host":C["INFRA_HOST"],"backend":"Java 11/Spring Boot, MySQL 8, RabbitMQ 3.9, Redis 6.2","diagnosis":"LangGraph + MCP; deterministic rule baseline"},"results":RESULTS}
    (ROOT/".runtime/integration-results.json").write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(output,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
