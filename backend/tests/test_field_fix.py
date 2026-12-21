from fastapi.testclient import TestClient

from backend.app.main import app
from contracts.models import RecoveryIn

client = TestClient(app)

INCIDENT = {
    "order_id": "ORD-9301",
    "category": "order_rejection",
    "failure_type": "validation_reject",
    "failing_service": "oms",
    "evidence": ["test"],
}

DIAGNOSIS = {
    "root_cause": "test cause",
    "confidence": 0.9,
    "evidence": [],
    "risk_level": "low",
    "recommended_action": "test action",
}

FIX = {"action": "correct_pincode", "changed": {"pincode": {"before": "611024", "after": "600024"}}}

BODY = {
    "action_type": "retry",
    "attempt_number": 1,
    "automatic": False,
    "result": "success",
    "verified": False,
    "idempotency_key": "fix-test-1",
    "notes": "test",
}


def diagnosed_incident(order):
    incident_id = client.post("/incidents", json={**INCIDENT, "order_id": order}).json()["incident_id"]
    client.post(f"/incidents/{incident_id}/diagnosis", json=DIAGNOSIS)
    return incident_id


def test_recovery_model_accepts_an_optional_field_fix():
    base = {k: v for k, v in BODY.items() if k != "idempotency_key"}
    assert RecoveryIn(**base).field_fix is None
    with_fix = RecoveryIn(**base, field_fix=FIX)
    assert with_fix.field_fix.action == "correct_pincode"
    assert with_fix.field_fix.changed["pincode"].after == "600024"

def test_field_fix_is_stored_and_returned():
    incident_id = diagnosed_incident("ORD-9302")
    response = client.post(f"/incidents/{incident_id}/recovery", json={**BODY, "field_fix": FIX})
    assert response.status_code == 200
    assert response.json()["action"]["field_fix"] == FIX
    listed = client.get(f"/incidents/{incident_id}/recovery").json()
    assert listed[0]["field_fix"] == FIX


def test_same_key_returns_the_same_field_fix():
    incident_id = diagnosed_incident("ORD-9303")
    client.post(f"/incidents/{incident_id}/recovery", json={**BODY, "field_fix": FIX})
    again = client.post(f"/incidents/{incident_id}/recovery", json={**BODY, "field_fix": FIX}).json()
    assert again["duplicate"] is True
    assert again["action"]["field_fix"] == FIX


def test_recovery_without_field_fix_keeps_the_old_shape():
    incident_id = diagnosed_incident("ORD-9304")
    action = client.post(f"/incidents/{incident_id}/recovery", json=BODY).json()["action"]
    assert "field_fix" not in action