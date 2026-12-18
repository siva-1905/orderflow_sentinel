from fastapi.testclient import TestClient

from backend.app.db import repository
from backend.app.db.database import SessionLocal
from backend.app.main import app

client = TestClient(app)

ERROR_DETAIL = {
    "field": "street_address",
    "rule": "non-empty string",
    "message": "Address failed validation",
}
PAYLOAD = {"street_address": None, "city": "Chennai"}


def event(event_id, **extra):
    body = {
        "event_id": event_id,
        "order_id": "ORD-5001",
        "service": "oms",
        "status_code": 422,
        "latency_ms": 210,
        "error_message": "Address failed validation",
        "timestamp": "2026-12-18T10:00:00+00:00",
    }
    body.update(extra)
    return body


def test_payload_and_error_detail_are_returned():
    sent = client.post("/events", json=event("EVT-5001", payload=PAYLOAD, error_detail=ERROR_DETAIL))
    assert sent.status_code == 201
    stored = client.get("/events", params={"order_id": "ORD-5001"}).json()
    assert stored[0]["payload"] == PAYLOAD
    assert stored[0]["error_detail"] == ERROR_DETAIL


def test_event_data_is_really_in_the_database():
    client.post("/events", json=event("EVT-5002", payload=PAYLOAD, error_detail=ERROR_DETAIL))
    with SessionLocal() as db:  # a brand-new session, not the request's
        row = repository.list_events(db)[0]
    assert row.payload == PAYLOAD
    assert row.error_detail["field"] == "street_address"


def test_old_style_event_still_works():
    assert client.post("/events", json=event("EVT-5003")).status_code == 201
    stored = client.get("/events", params={"order_id": "ORD-5001"}).json()
    assert stored[0]["payload"] is None
    assert stored[0]["error_detail"] is None


def test_error_detail_needs_a_field_name():
    response = client.post("/events", json=event("EVT-5004", error_detail={"rule": "non-empty string"}))
    assert response.status_code == 422


def test_timeline_carries_the_new_fields():
    client.post("/events", json=event("EVT-5005", payload=PAYLOAD, error_detail=ERROR_DETAIL))
    timeline = client.get("/orders/ORD-5001/timeline").json()
    assert timeline["events"][0]["error_detail"]["field"] == "street_address"