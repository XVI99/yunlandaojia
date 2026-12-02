"""The console can be healthy while its business-evidence dependency is unavailable."""
import httpx
from fastapi.testclient import TestClient
from agent import app as api


def test_missing_business_backend_is_explicit_without_hiding_console(monkeypatch):
    def unavailable(*args, **kwargs):
        raise httpx.ConnectError('unavailable')
    monkeypatch.setattr(api.httpx, 'get', unavailable)
    client = TestClient(api.app)
    assert client.get('/health').json()['status'] == 'UP'
    availability = client.get('/availability').json()
    assert availability['business_evidence_available'] is False
    assert availability['course_orders_supported'] is False
    assert client.get('/').status_code == 200
    client.close()


def test_available_course_backend_advertises_numeric_readonly_support(monkeypatch):
    monkeypatch.setattr(api.httpx, 'get', lambda *args, **kwargs: httpx.Response(200, json={'status': 'UP', 'schema': 'course-v1'}))
    client = TestClient(api.app)
    availability = client.get('/availability').json()
    assert availability['business_evidence_available'] is True
    assert availability['order_id_format'] == 'Long'
    assert availability['course_orders_supported'] is True
    assert availability['recovery_supported'] is False
    client.close()
