from datetime import datetime, timezone

from simulator.scenarios import SCENARIOS, _chain

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)


def test_failing_event_can_carry_payload_and_error_detail():
    events = _chain(
        "ORD-9001", 9001, NOW, 1,
        ("oms", 422, 200, "Address validation failed"),
        payload={"street_address": "  62   Mount Road "},
        error_detail={"field": "street_address", "rule": "test rule", "message": "test"},
    )
    assert events[0].payload is None
    assert events[0].error_detail is None
    assert events[-1].payload == {"street_address": "  62   Mount Road "}
    assert events[-1].error_detail.field == "street_address"


def test_existing_scenarios_are_unchanged():
    for name, (label, build) in SCENARIOS.items():
        if name == "validation_reject":
            continue
        for event in build("ORD-9002", 9002, NOW):
            assert event.payload is None
            assert event.error_detail is None