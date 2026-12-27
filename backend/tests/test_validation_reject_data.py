from datetime import datetime, timezone

from simulator.scenarios import SCENARIOS, _error_block

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
PAYLOAD = {
    "street_address": "4, 6th Cross St, United India Colony, Kodambakkam",
    "locality": "Kodambakkam",
    "city": "Chennai",
    "state": "Tamil Nadu",
    "pincode": "611024",
}


def build():
    return SCENARIOS["validation_reject"][1]("ORD-9201", 9201, NOW)


def test_validation_reject_carries_the_pincode_fault_on_the_failing_event():
    events = build()
    failing = events[-1]
    assert failing.payload == PAYLOAD
    assert failing.error_detail.field == "pincode"
    assert failing.error_detail.rule == "valid pincode for locality"
    assert failing.error_detail.message == "Pincode does not match locality"
    assert all(e.payload is None and e.error_detail is None for e in events[:-1])


def test_validation_reject_error_block_names_the_pincode():
    assert _error_block(build()) == {
        "failing_parameter": {
            "name": "pincode",
            "observed": "611024",
            "rule": "valid pincode for locality",
            "message": "Pincode does not match locality",
        }
    }