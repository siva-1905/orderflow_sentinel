
"""Simulated downstream recovery operations.

All recovery action types currently map to the same simulated operation:
posting a successful event to the backend event stream. A real deployment
would replace this adapter with service-specific downstream integrations.
"""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from contracts.enums import RecoveryAction


def simulated_operation(
    api: Any,
    incident: dict,
    action_type: RecoveryAction,
    attempt_number: int,
    payload: Optional[dict[str, Any]] = None,
) -> dict:
    """Post one simulated successful event and return its details."""

    if attempt_number < 1:
        raise ValueError("attempt_number must be at least 1")

    if payload is not None and not isinstance(payload, dict):
        raise ValueError("payload must be a dictionary.")

    since = datetime.now(timezone.utc)

    event_timestamp = max(
        datetime.now(timezone.utc),
        since + timedelta(microseconds=1),
    )

    event = {
        "event_id": f"REC-{incident['incident_id']}-{attempt_number}",
        "order_id": incident["order_id"],
        "service": incident["failing_service"],
        "status_code": 200,
        "latency_ms": 200,
        "retry_count": attempt_number,
        "error_message": None,
        "timestamp": event_timestamp.isoformat(),
    }

    # Preserve ordinary recovery behavior when no corrected payload is given.
    # For field-fix recovery, include the corrected payload in the event.
    if payload is not None:
        event["payload"] = deepcopy(payload)

    response = api.post_event(event)

    return {
        "event": event,
        "response": response,
        "since": since,
        "action_type": action_type.value,
    }


def verify_simulated_recovery(
    api: Any,
    incident: dict,
    since: datetime,
    expected_payload: Optional[dict[str, Any]] = None,
) -> bool:
    """Verify the newest event and, when supplied, its corrected payload."""

    events = api.get_events(
        incident["order_id"],
        service=incident["failing_service"],
    )

    if not events:
        return False

    # Backend returns events in ascending timestamp order.
    latest = events[-1]

    timestamp = latest.get("timestamp")
    if not timestamp:
        return False

    if isinstance(timestamp, str):
        try:
            timestamp = datetime.fromisoformat(
                timestamp.replace("Z", "+00:00")
            )
        except ValueError:
            return False

    if not isinstance(timestamp, datetime) or timestamp.tzinfo is None:
        return False

    if timestamp <= since:
        return False

    if latest.get("status_code") != 200:
        return False

    if latest.get("latency_ms", 5000) >= 5000:
        return False

    # Field-fix recovery must prove that the corrected payload
    # reached the backend event stream.
    if expected_payload is not None:
        if latest.get("payload") != expected_payload:
            return False

    return True
