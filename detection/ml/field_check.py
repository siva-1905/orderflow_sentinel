"""Shadow check of the field matcher on the validation_reject scenario. SIMULATED DATA.

Run from the project root:   python -m detection.ml.field_check

It runs the detector on the sample events, builds the matcher input from the
validation_reject event (its error_detail and payload), asks the matcher for a fix,
and compares the answer with the runbook's fix and with a lookup keyed on
(failure type, service, field). Nothing is applied and nothing is written.
"""
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from detection.ml.field_matcher import MIN_CONFIDENCE, load_whitelist, suggest

SAMPLE = Path(__file__).resolve().parent.parent / "sample_events.json"


def failure_from(incident: dict, raw_event: dict) -> Optional[dict]:
    """Matcher input for one incident, from the event's error_detail and payload."""
    detail = raw_event.get("error_detail") or {}
    field = detail.get("field")
    if not field:
        return None
    payload = raw_event.get("payload") or {}
    return {
        "failure_type": incident["failure_type"],
        "service": incident["failing_service"],
        "field": field,
        "bad_value": payload.get(field),
        "rule": detail.get("rule"),
        "message": detail.get("message"),
    }


def run_report(raw_events: List[dict], incidents: List[dict], whitelist: Dict[str, str], source: str) -> str:
    lines = [
        "SIMULATED DATA. Shadow mode: the matcher suggests, the runbook applies the fix.",
        f"Whitelist source: {source}",
        f"min_confidence {MIN_CONFIDENCE} is provisional and unused (nothing acts on the confidence).",
        "",
    ]
    by_order = {e["order_id"]: e for e in raw_events if e.get("error_detail")}
    case = next((i for i in incidents if i["failure_type"] == "validation_reject" and i["order_id"] in by_order), None)
    if case is None:
        return "\n".join(lines + ["No validation_reject incident with an error_detail was found in the sample events."])

    failure = failure_from(case, by_order[case["order_id"]])
    suggestion = suggest(failure, whitelist)
    runbook = next((fix for fix, f in whitelist.items() if f == failure["field"]), None)
    lookup = {(failure["failure_type"], failure["service"], failure["field"]): runbook}
    lookup_fix = lookup.get((failure["failure_type"], failure["service"], failure["field"]))

    got = suggestion["fix"] if suggestion else None
    lines += [
        f"Scenario: validation_reject ({case['order_id']})",
        f"  matcher input : {json.dumps(failure)}",
        f"  matcher output: {json.dumps(suggestion)}",
        f"  runbook fix for the failing field : {runbook}  -> matcher agrees: {'yes' if got == runbook else 'NO'}",
        f"  lookup (type, service, field)     : {lookup_fix}  -> lookup agrees: {'yes' if lookup_fix == runbook else 'NO'}",
        "  saved fixes keyed on (type, service): none offline, so a person would handle it today",
        "",
        "Result: TIE" if got == lookup_fix else "Result: the matcher and the lookup DIFFER",
        "  The whitelist holds one fix, so the matcher and the lookup cannot disagree. The lookup is built",
        "  from the same whitelist, so the tie is by construction. No proven benefit yet.",
        "  To test a benefit we need several fixes for the same failure and held-out failures.",
        "",
        "Probes (no whitelisted fix, so no suggestion is expected)",
    ]
    probes = [
        ("street_address field", {"failure_type": "validation_reject", "service": "oms", "field": "street_address", "bad_value": "x"}),
        ("state field", {"failure_type": "validation_reject", "service": "oms", "field": "state", "bad_value": "x"}),
        ("no failing field", {"failure_type": "gateway_timeout", "service": "provisioning", "field": None, "bad_value": None}),
        ("payment service", {"failure_type": "validation_reject", "service": "payment", "field": "pincode", "bad_value": "x"}),
    ]
    for name, probe in probes:
        out = suggest(probe, whitelist)
        lines.append(f"  {name:22} -> {json.dumps(out)}  {'ok' if out is None else 'UNEXPECTED'}")
    return "\n".join(lines)


def main() -> None:
    from contracts.models import OrderEvent
    from detection.detector import detect_all

    raw = json.loads(SAMPLE.read_text(encoding="utf-8"))
    events = [OrderEvent.model_validate(e) for e in raw]
    incidents = [
        {"order_id": i.order_id, "failure_type": i.failure_type.value, "failing_service": i.failing_service.value}
        for i in detect_all(events, now=datetime(2026, 12, 2, tzinfo=timezone.utc))
    ]
    whitelist, source = load_whitelist()
    print(run_report(raw, incidents, whitelist, source))


if __name__ == "__main__":
    main()