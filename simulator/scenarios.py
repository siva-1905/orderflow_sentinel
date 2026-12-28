"""Live scenario runner (Build 1 for the 14 Dec review).

One run = fresh events for one NEW order, pushed through the real pipeline:
detect -> diagnose (rca) -> route by risk -> recover -> verify.
It returns a log per stage, in the shape agreed for POST /scenarios/{name}/run.

Command line (the backend must be running on port 8000):
    python -m simulator.scenarios --list
    python -m simulator.scenarios gateway_timeout
    python -m simulator.scenarios --all
"""
import argparse
import contextlib
import io
import itertools
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional, Tuple

import httpx

from contracts.models import OrderEvent
from pipeline.loop import DEFAULT_URL, detect_step, diagnose_step
from recovery.auto_run import run_recovery_once

_counter = itertools.count(1)

# A healthy order journey: (service, normal latency in ms), in stage order.
HEALTHY = [("crm", 120), ("oms", 180), ("inventory", 150), ("payment", 900), ("provisioning", 700)]

# (service, status_code, latency_ms, error_message)
Failing = Tuple[str, int, int, str]

HUMAN_STATUSES = {"awaiting_approval", "escalated"}


def _event(order_id, n, seq, service, status, latency, error, when,
           payload=None, error_detail=None) -> OrderEvent:
    return OrderEvent(
        event_id=f"EVT-{n}-{seq}",
        order_id=order_id,
        service=service,
        status_code=status,
        latency_ms=latency,
        retry_count=0,
        error_message=error,
        timestamp=when,
        payload=payload,
        error_detail=error_detail,
    )


def _chain(order_id: str, n: int, start: datetime, healthy_stages: int,
           failing: Optional[Failing] = None,
           payload: Optional[dict] = None,
           error_detail: Optional[dict] = None) -> List[OrderEvent]:
    """Healthy events for the first stages, one second apart, then an optional failing one."""
    events: List[OrderEvent] = []
    for service, latency in HEALTHY[:healthy_stages]:
        when = start + timedelta(seconds=len(events))
        events.append(_event(order_id, n, len(events) + 1, service, 200, latency, None, when))
    if failing:
        service, status, latency, error = failing
        when = start + timedelta(seconds=len(events))
        events.append(_event(order_id, n, len(events) + 1, service, status, latency, error, when,
                             payload, error_detail))
    return events


def _gateway_timeout(order_id, n, now):
    return _chain(order_id, n, now - timedelta(seconds=10), 4,
                  ("provisioning", 504, 30000, "Gateway Timeout"))


VALIDATION_CASES = [
    {"locality": "Kodambakkam", "wrong_pincode": "611024",
     "street_address": "4, 6th Cross St, United India Colony, Kodambakkam"},
    {"locality": "T. Nagar", "wrong_pincode": "600020",
     "street_address": "12, North Usman Road, T. Nagar"},
    {"locality": "Adyar", "wrong_pincode": "600017",
     "street_address": "7, Third Avenue, Indira Nagar, Adyar"},
]
_validation_runs = itertools.count()


def _validation_reject(order_id, n, now):
    case = VALIDATION_CASES[next(_validation_runs) % len(VALIDATION_CASES)]
    return _chain(order_id, n, now - timedelta(seconds=10), 1,
                  ("oms", 422, 200, "Address validation failed"),
                  payload={
                      "street_address": case["street_address"],
                      "locality": case["locality"],
                      "city": "Chennai",
                      "state": "Tamil Nadu",
                      "pincode": case["wrong_pincode"],
                  },
                  error_detail={
                      "field": "pincode",
                      "rule": "valid pincode for locality",
                      "message": "Pincode does not match locality",
                  })


def _uncertain_payment(order_id, n, now):
    return _chain(order_id, n, now - timedelta(seconds=10), 3,
                  ("payment", 504, 30000, "Payment API timeout"))


def _order_delay(order_id, n, now):
    # No failing event. The order simply went silent 5 minutes ago, after 3 stages.
    # The SLA limit is 120 s, so detection raises sla_delay at once; nobody waits.
    return _chain(order_id, n, now - timedelta(minutes=5), 3)

def _request_timeout(order_id, n, now):
    return _chain(order_id, n, now - timedelta(seconds=10), 2,
                  ("inventory", 408, 12000, "Request timed out"))


def _server_error(order_id, n, now):
    return _chain(order_id, n, now - timedelta(seconds=10), 4,
                  ("provisioning", 500, 800, "Internal Server Error"))

SCENARIOS: Dict[str, Tuple[str, Callable]] = {
    "gateway_timeout": ("Gateway timeout (API error)", _gateway_timeout),
    "validation_reject": ("Validation reject (order rejection)", _validation_reject),
    "uncertain_payment": ("Uncertain payment (human case)", _uncertain_payment),
    "order_delay": ("Order delay (SLA)", _order_delay),
        "request_timeout": ("Request timeout (API error)", _request_timeout),
    "server_error": ("Server error (API error)", _server_error),
}


def list_scenarios() -> List[dict]:
    return [{"name": name, "label": label} for name, (label, _) in SCENARIOS.items()]


def _quiet(fn, *args):
    """Run a pipeline step and swallow what it prints."""
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


def _follow(client, url, incident_id, add) -> str:
    """Take one incident through diagnose, route, recover and verify. Returns its final status."""
    path = f"/incidents/{incident_id}"
    inc = client.get(path).json()
    add("detection", "ok", f"{inc['failure_type']} on {inc['failing_service']}")

    _quiet(diagnose_step, url)
    inc = client.get(path).json()
    if inc["status"] == "detected":
        add("diagnosis", "failed", "the incident was not diagnosed")
        return inc["status"]
    add("diagnosis", "ok", f"risk {inc.get('risk_level') or '?'}")
    add("routing", "ok", inc["status"])

    if inc["status"] == "diagnosed":
        _quiet(run_recovery_once, url)
        inc = client.get(path).json()
        attempts = client.get(f"{path}/recovery").json()
        if attempts:
            last = attempts[-1]
            ok = last.get("result") == "success"
            add("recovery", "ok" if ok else "failed",
                f"{last.get('action_type')} attempt {last.get('attempt_number')}: {last.get('result')}")
        else:
            add("recovery", "skipped", "the runner took no action; needs attention")
    elif inc["status"] == "awaiting_approval":
        add("recovery", "waiting", "waits for an operator to approve")
    else:
        add("recovery", "skipped", f"no automatic recovery for status {inc['status']}")

    status = inc["status"]
    if status == "resolved":
        add("verification", "ok", "resolved and verified")
    elif status == "recovering":
        add("verification", "waiting", "recovery recorded, not verified yet")
    elif status == "awaiting_approval":
        add("verification", "waiting", "a person decides the first time")
    else:
        add("verification", "skipped", f"incident is {status}")
    return status

def _error_block(events):
    """Names the failing field from the event's error_detail, or None if there is none."""
    for event in reversed(events):
        detail = event.error_detail
        if detail is not None:
            payload = event.payload or {}
            return {
                "failing_parameter": {
                    "name": detail.field,
                    "observed": payload.get(detail.field),
                    "rule": detail.rule,
                    "message": detail.message,
                }
            }
    return None

def _resolution_block(attempts):
    """Describes the last recovery attempt: the field correction if there was one, else the plain action."""
    if not attempts:
        return None
    last = attempts[-1]
    fix = last.get("field_fix")
    if fix:
        action, changed = fix.get("action"), fix.get("changed", {})
    else:
        action, changed = last.get("action_type"), {}
    return {"action": action, "changed": changed, "verified": bool(last.get("verified"))}

def _fault_block(events, incident, now=None):
    """Says what failed: the type, the service, and the failing call's status and latency (or the silence)."""
    now = now or datetime.now(timezone.utc)
    block = {
        "failure_type": incident.get("failure_type"),
        "service": incident.get("failing_service"),
    }
    failing = [e for e in events if e.status_code is not None and e.status_code >= 400]
    if failing:
        event = failing[-1]
        block["status_code"] = event.status_code
        block["latency_ms"] = event.latency_ms
        block["message"] = event.error_message
    elif events:
        block["silent_for_seconds"] = int((now - events[-1].timestamp).total_seconds())
    return block


def run_scenario(name: str, url: str = DEFAULT_URL) -> dict:
    """Run one scenario on a brand-new order. Raises KeyError for an unknown name."""
    if name not in SCENARIOS:
        raise KeyError(name)
    _, build = SCENARIOS[name]
    started = time.perf_counter()
    # Fresh IDs on every run, so detection's duplicate check never hides a repeat click.
    n = (time.time_ns() // 1_000_000) % 10**9 + next(_counter)
    order_id = f"ORD-{n}"
    events = build(order_id, n, datetime.now(timezone.utc))

    stages: List[dict] = []

    def add(stage, status, summary):
        stages.append({"stage": stage, "status": status, "summary": summary})
    incident_id = None
    attempts = []
    incident = None
    final_status = "not_detected"
    try:
        with httpx.Client(base_url=url, timeout=30) as client:
            created = _quiet(detect_step, client, events)
            add("events", "ok", f"{len(events)} events posted")
            if created:
                incident_id = created[0]
                final_status = _follow(client, url, incident_id, add)
                recovery_response = client.get(f"/incidents/{incident_id}/recovery")
                recovery_response.raise_for_status()
                attempts = recovery_response.json()
                incident_response = client.get(f"/incidents/{incident_id}")
                incident_response.raise_for_status()
                incident = incident_response.json()
            else:
                add("detection", "failed", "no incident was created")
    except httpx.ConnectError:
        raise
    except Exception as err:  # report the failure in the log instead of crashing the run
        add("pipeline", "failed", f"{type(err).__name__}: {err}")
        final_status = "error"

    result = {
        "run_id": f"RUN-{n}",
        "scenario": name,
        "order_id": order_id,
        "incident_id": incident_id,
        "final_status": final_status,
        "needs_human": final_status in HUMAN_STATUSES,
        "duration_ms": int((time.perf_counter() - started) * 1000),
        "stages": stages,
    }
    error = _error_block(events)
    if error is not None:
        result["error"] = error
    resolution = _resolution_block(attempts)
    if resolution is not None:
        result["resolution"] = resolution
    if incident is not None:
        result["fault"] = _fault_block(events, incident)
    return result


def _print_run(result: dict) -> None:
    print(f"\n{result['scenario']}  order {result['order_id']}  incident {result['incident_id']}")
    for s in result["stages"]:
        print(f"  [{s['status']:<7}] {s['stage']:<12} {s['summary']}")
    print(f"  final: {result['final_status']}   needs_human: {result['needs_human']}   "
          f"({result['duration_ms']} ms)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a live OrderFlow Sentinel scenario")
    parser.add_argument("name", nargs="?", choices=list(SCENARIOS))
    parser.add_argument("--all", action="store_true", help="run all four scenarios")
    parser.add_argument("--list", action="store_true", help="list the scenarios")
    parser.add_argument("--url", default=DEFAULT_URL)
    args = parser.parse_args()

    if args.list:
        for item in list_scenarios():
            print(f"{item['name']:<20} {item['label']}")
        return
    names = list(SCENARIOS) if args.all else ([args.name] if args.name else [])
    if not names:
        parser.error("give a scenario name, or use --all or --list")
    try:
        for name in names:
            _print_run(run_scenario(name, args.url))
    except httpx.ConnectError:
        print(f"Could not reach the backend at {args.url}. Is uvicorn running?")
        sys.exit(1)


if __name__ == "__main__":
    main()