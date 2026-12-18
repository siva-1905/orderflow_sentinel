from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def test_metrics_response_has_no_stale_stub_note():
    body = client.get("/metrics/summary").json()
    assert "note" not in body