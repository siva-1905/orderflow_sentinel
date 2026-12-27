from datetime import datetime, timezone

from simulator.scenarios import SCENARIOS, _fault_block

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)


def build(name):
    return SCENARIOS[name][1]("ORD-9401", 9401, NOW)


def test_gateway_timeout_fault_has_status_and_latency():
    incident = {"failure_type": "gateway_timeout", "failing_service": "provisioning"}
    assert _fault_block(build("gateway_timeout"), incident, now=NOW) == {
        "failure_type": "gateway_timeout",
        "service": "provisioning",
        "status_code": 504,
        "latency_ms": 30000,
        "message": "Gateway Timeout",
    }


def test_order_delay_fault_reports_how_long_the_order_was_silent():
    incident = {"failure_type": "sla_delay", "failing_service": "payment"}
    assert _fault_block(build("order_delay"), incident, now=NOW) == {
        "failure_type": "sla_delay",
        "service": "payment",
        "silent_for_seconds": 298,
    }


def test_every_failing_scenario_reports_status_latency_and_message():
    incident = {"failure_type": "x", "failing_service": "y"}
    for name in SCENARIOS:
        if name == "order_delay":
            continue
        block = _fault_block(build(name), incident, now=NOW)
        assert block["status_code"] >= 400
        assert block["latency_ms"] > 0
        assert block["message"]