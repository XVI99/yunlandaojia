from contextlib import asynccontextmanager
import secrets
import sqlite3
import threading
import uuid
import time
import base64,hmac,hashlib,json
from prometheus_client import Counter,Histogram,generate_latest,CONTENT_TYPE_LATEST
from fastapi import Response
from opentelemetry import trace
from typing import Literal

from fastapi import FastAPI, HTTPException, Header, Depends, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from agent.settings import RUNTIME, ROOT, BACKEND, secret
import httpx
from agent.workflow import build_graph, verify
from agent.audit import AuditStore

connection = sqlite3.connect(str(RUNTIME / "diagnostic-checkpoints.sqlite"), check_same_thread=False)
graph = build_graph(SqliteSaver(connection))
# One process owns this local SQLite deployment; serialize graph mutations across API threads.
graph_lock = threading.RLock()
audit = AuditStore(RUNTIME / 'diagnostic-audit.sqlite')


@asynccontextmanager
async def lifespan(app):
    yield
    connection.close()
    audit.close()


app = FastAPI(title="云岚履约故障诊断", lifespan=lifespan)
DIAGNOSES=Counter('yunlan_diagnoses_total','Diagnostic invocation outcomes',['mode','status'])
DIAGNOSIS_TIME=Histogram('yunlan_diagnosis_seconds','Diagnostic invocation duration',['mode'])


@app.get('/', include_in_schema=False)
def console():
    return FileResponse(ROOT/'agent/static/index.html')


def reader(authorization: str = Header(default="")):
    for key, role in [("AI_OPERATOR_KEY", "operator"), ("AI_READER_KEY", "reader")]:
        if secret(key) and secrets.compare_digest(authorization, "Bearer " + secret(key)):
            return role
    try:
        token=authorization.removeprefix('Bearer ');head,body,signature=token.split('.')
        decode=lambda part:base64.urlsafe_b64decode(part+'='*(-len(part)%4))
        header=json.loads(decode(head));payload=json.loads(decode(body));user=payload['user']
        key=secret('COURSE_OPERATION_JWT_KEY')
        if key and header.get('alg')=='HS256' and user['userType']==4 and payload['exp']>time.time() and hmac.compare_digest(hmac.new(key.encode(),(head+'.'+body).encode(),hashlib.sha256).digest(),decode(signature)):
            return 'operator:'+str(user['id'])
    except (ValueError,KeyError,TypeError):pass
    raise HTTPException(403, "forbidden")


def operator(role=Depends(reader)):
    if not role.startswith("operator"):
        raise HTTPException(403, "operator approval required")
    return role


class Incident(BaseModel):
    order_id: str = Field(pattern=r'^[1-9][0-9]{0,18}$')
    mode: Literal["rules", "model"] = "rules"

    @field_validator('order_id')
    @classmethod
    def order_id_range(cls, value):
        if int(value) > 9223372036854775807:
            raise ValueError('订单编号超出Long范围')
        return value


class Approval(BaseModel):
    approved: bool


def config(incident_id: str):
    uuid.UUID(incident_id)
    return {"configurable": {"thread_id": incident_id}, "recursion_limit": 12}


def snapshot(incident_id: str):
    state = graph.get_state(config(incident_id))
    if not state.values:
        raise HTTPException(404, "incident not found")
    next_nodes = list(state.next)
    awaiting_approval = 'approve' in next_nodes
    if awaiting_approval:
        task_status = 'WAITING_APPROVAL'
    elif next_nodes:
        task_status = 'INCOMPLETE'
    else:
        task_status = 'COMPLETED'
    values = state.values
    requires_review = (
        values.get('diagnosis', {}).get('root_cause') == 'UNDETERMINED'
        or values.get('model_status', {}).get('status') == 'UNAVAILABLE'
        or values.get('verification', {}).get('consistent') is False
    )
    return {
        'incident_id': incident_id,
        'state': values,
        'next': next_nodes,
        'awaiting_approval': awaiting_approval,
        'task_status': task_status,
        'resumable': bool(next_nodes) and not awaiting_approval,
        'requires_review': requires_review,
    }


def audited_run(key, role, action, work, details=None):
    # Record intent before any graph mutation. Failures preserve task ID without logging secrets.
    audit.append(key, role, action, 'REQUESTED', details)
    try:
        work()
        result = snapshot(key)
    except Exception as error:
        audit.append(key, role, action, 'FAILED', {'error_type': type(error).__name__})
        raise HTTPException(503, {'message': '任务暂未完成，请检查依赖服务后继续', 'incident_id': key}) from error
    state = result['state']
    audit.append(key, role, action, 'WAITING_APPROVAL' if result['awaiting_approval'] else 'COMPLETED',
                 {'next': result['next'], 'proposed_action': state.get('proposed_action', 'NONE'),
                  'order_id': state.get('order_id'), 'event_id': state.get('proposed_event_id', ''),
                  'task_status': result['task_status'], 'requires_review': result['requires_review'],
                  'root_cause': state.get('diagnosis', {}).get('root_cause'),
                  'grounding': state.get('grounding', {}),
                  'model_status': state.get('model_status', {}), 'recovery_status': state.get('recovery', {}).get('status'),
                  'verification': state.get('verification', {})})
    return result


@app.get("/health")
def health():
    return {"status": "UP", "default_diagnosis_backend": "rules", "checkpoint": "sqlite"}


@app.get("/availability")
def availability():
    # Console availability is separate from the legacy business-evidence dependency.
    try:
        response = httpx.get(BACKEND + "/internal/diagnostics/health", headers={'Authorization': 'Bearer ' + secret('FULFILLMENT_DIAGNOSTIC_KEY')}, timeout=1.5)
        available = response.status_code == 200 and response.json().get("status") == "UP" and response.json().get('schema') == 'course-v1'
    except (httpx.HTTPError, ValueError, AttributeError):
        available = False
    return {"business_evidence_available": available, "order_id_format": "Long",
            "course_orders_supported": available, "recovery_supported": False}


@app.post("/incidents")
def create(body: Incident, role=Depends(reader)):
    incident_id = str(uuid.uuid4())
    started=time.monotonic()
    trace.get_current_span().set_attribute('incident.id',incident_id)
    trace.get_current_span().set_attribute('order.id',str(body.order_id))
    with graph_lock:
        try:
            result = audited_run(incident_id, role, 'CREATE', lambda: graph.invoke({"incident_id": incident_id, "order_id": str(body.order_id), "mode": body.mode}, config(incident_id)), {'mode': body.mode})
        except HTTPException:
            DIAGNOSES.labels(body.mode,'failed').inc()
            raise
        finally:DIAGNOSIS_TIME.labels(body.mode).observe(time.monotonic()-started)
        DIAGNOSES.labels(body.mode,'waiting_approval' if result['awaiting_approval'] else 'completed').inc()
        return result


@app.get('/metrics')
def metrics(role=Depends(reader)):
    return Response(content=generate_latest(),media_type=CONTENT_TYPE_LATEST)


@app.get("/incidents/{incident_id}")
def get(incident_id: uuid.UUID, role=Depends(reader)):
    with graph_lock:
        return snapshot(str(incident_id))


@app.get('/incidents/{incident_id}/audit')
def audit_log(incident_id: uuid.UUID, after: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200), role=Depends(reader)):
    with graph_lock:
        snapshot(str(incident_id))
        rows = audit.list(str(incident_id), after, limit)
        return {'items': rows, 'next_after': rows[-1]['sequence'] if rows else after}


@app.post('/incidents/{incident_id}/resume')
def resume(incident_id:uuid.UUID,role=Depends(reader)):
    key=str(incident_id)
    with graph_lock:
        state=snapshot(key)
        if state['awaiting_approval']:
            raise HTTPException(409,'任务等待操作员审批，不能跳过审批节点')
        if not state['next']:
            raise HTTPException(409,'任务已结束，可重新复核业务状态')
        return audited_run(key, role, 'RESUME', lambda: graph.invoke(None, config(key)))


@app.post("/incidents/{incident_id}/approval")
def approve(incident_id: uuid.UUID, body: Approval, role=Depends(operator)):
    key = str(incident_id)
    with graph_lock:
        state = snapshot(key)
        if not state["awaiting_approval"]:
            raise HTTPException(409, "incident is not waiting for approval")
        return audited_run(key, role, 'APPROVE' if body.approved else 'DECLINE',
                           lambda: graph.invoke(Command(resume={"approved": body.approved, "actor": role}), config(key)))


@app.post("/incidents/{incident_id}/verify")
def recheck(incident_id: uuid.UUID, role=Depends(reader)):
    key = str(incident_id)
    with graph_lock:
        state = snapshot(key)
        if state["awaiting_approval"]:
            raise HTTPException(409, "approval is still pending")
        if state['next']:
            raise HTTPException(409, '任务尚未完成，请先继续处理')
        def work():
            result = verify(state['state'])
            graph.update_state(config(key), result, as_node='verify')
        return audited_run(key, role, 'VERIFY', work)
