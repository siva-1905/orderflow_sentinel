from datetime import datetime, timezone

from recovery.field_fix import apply_field_fix
from simulator.scenarios import SCENARIOS, _error_block

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
CASES = {"Kodambakkam": "611024", "T. Nagar": "600020", "Adyar": "600017"}
FIXED = {"Kodambakkam": "600024", "T. Nagar": "600017", "Adyar": "600020"}

def build(n=9201):
    return SCENARIOS["validation_reject"][1](f"ORD-{n}", n, NOW)


def test_every_case_carries_a_locality_with_its_approved_wrong_pincode():
    for _ in range(6):
        failing = build()[-1]
        payload = failing.payload
        assert payload["pincode"] == CASES[payload["locality"]]
        assert payload["city"] == "Chennai" and payload["state"] == "Tamil Nadu"
        assert failing.error_detail.field == "pincode"
        assert failing.error_detail.rule == "valid pincode for locality"
        assert failing.error_detail.message == "Pincode does not match locality"


def test_healthy_events_carry_no_payload_or_error_detail():
    assert all(e.payload is None and e.error_detail is None for e in build()[:-1])


def test_three_consecutive_runs_use_three_different_localities():
    localities = [build()[-1].payload["locality"] for _ in range(3)]
    assert sorted(localities) == sorted(CASES)


def test_error_block_names_the_wrong_pincode_of_the_case():
    events = build()
    assert _error_block(events)["failing_parameter"] == {
        "name": "pincode",
        "observed": events[-1].payload["pincode"],
        "rule": "valid pincode for locality",
        "message": "Pincode does not match locality",
    }


def test_recovery_accepts_every_case():
    for _ in range(3):
        payload = build()[-1].payload
        fix = apply_field_fix(payload, action="correct_pincode", field="pincode")
        assert fix["changed"]["pincode"]["before"] == payload["pincode"]
        assert fix["changed"]["pincode"]["after"] == FIXED[payload["locality"]]