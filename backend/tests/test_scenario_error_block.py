from datetime import datetime, timezone

from simulator.scenarios import SCENARIOS, _chain, _error_block

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)


def test_error_block_names_the_field_and_observed_value():
    events = _chain(
        "ORD-9101", 9101, NOW, 1,
        ("oms", 422, 200, "Address validation failed"),
        payload={"pincode": "611024"},
        error_detail={"field": "pincode", "rule": "test rule", "message": "test message"},
    )
    assert _error_block(events) == {
        "failing_parameter": {
            "name": "pincode",
            "observed": "611024",
            "rule": "test rule",
            "message": "test message",
        }
    }


def test_error_block_copes_with_missing_payload_rule_and_message():
    events = _chain(
        "ORD-9102", 9102, NOW, 1,
        ("oms", 422, 200, "Address validation failed"),
        error_detail={"field": "pincode"},
    )
    assert _error_block(events)["failing_parameter"] == {
        "name": "pincode", "observed": None, "rule": None, "message": None,
    }


def test_existing_scenarios_have_no_error_block():
    for name, (label, build) in SCENARIOS.items():
        if name == "validation_reject":
            continue
        assert _error_block(build("ORD-9103", 9103, NOW)) is None