
"""Run one automatic recovery cycle for diagnosed incidents.

Downstream services are simulated through the backend event stream.
All recovery action types currently use the same simulated operation.
"""

import os
from datetime import datetime
from typing import Any, Optional

import httpx

from contracts.enums import FailureType, RecoveryAction
from recovery.api_client import RecoveryAPIClient, RecoveryAPIError
from recovery.coordinator import coordinate_recovery
from recovery.field_fix import FieldFixError, apply_field_fix
from recovery.idempotency import build_idempotency_key
from recovery.simulated_ops import (
    simulated_operation,
    verify_simulated_recovery,
)


MAX_AUTO_ATTEMPTS = 3


def _record(
    incident_id: str,
    action: str,
    result: str,
    final_status: str,
    reason: str,
) -> dict:
    """Build one consistent result record for an incident."""

    return {
        "incident_id": incident_id,
        "action": action,
        "result": result,
        "final_status": final_status,
        "reason": reason,
    }


def _error_record(
    incident_id: str,
    action: str,
    exc: RecoveryAPIError,
) -> dict:
    """Convert a final backend error into an incident result."""

    return _record(
        incident_id,
        action,
        "blocked",
        "needs_attention",
        f"Backend refused recovery: HTTP {exc.status_code}, "
        f"{exc.code}. No retry was attempted.",
    )


def _latest_payment_event(api: RecoveryAPIClient, incident: dict):
    """Return the newest payment event, if one exists."""

    events = api.get_events(
        incident["order_id"],
        service="payment",
    )

    if not events:
        return None

    return max(
        events,
        key=lambda event: (
            event.get("timestamp", ""),
            event.get("event_id", ""),
        ),
    )


def _original_failure_event(
    api: RecoveryAPIClient,
    incident: dict,
) -> Optional[dict]:
    """Find the original failing event for this incident."""

    events = api.get_events(
        incident["order_id"],
        service=incident["failing_service"],
    )

    failures = [
        event
        for event in events
        if isinstance(event, dict)
        and isinstance(event.get("status_code"), int)
        and event["status_code"] >= 400
    ]

    if not failures:
        return None

    return max(
        failures,
        key=lambda event: (
            str(event.get("timestamp") or ""),
            str(event.get("event_id") or ""),
        ),
    )


def _prepare_field_fix(
    api: RecoveryAPIClient,
    incident: dict,
    action_type: RecoveryAction,
) -> tuple[Optional[dict], Optional[dict]]:
    """Prepare an approved field correction from original event evidence.

    Returns:
        (field_fix_metadata, corrected_payload)

    For ordinary non-validation incidents, both values are None.

    Validation failures without sufficient evidence are rejected.
    """

    failure_event = _original_failure_event(api, incident)

    failure_type = str(
        incident.get("failure_type", "")
    ).lower()

    is_validation_failure = (
        "validation" in failure_type
        or (
            failure_event is not None
            and failure_event.get("status_code") == 422
        )
    )

    if not is_validation_failure:
        return None, None

    if failure_event is None:
        raise FieldFixError(
            "Validation failure event could not be found. "
            "Manual review is required."
        )

    if failure_event.get("status_code") != 422:
        raise FieldFixError(
            "Validation failure does not have the expected HTTP 422 status."
        )

    risk_level = str(
        incident.get("risk_level", "")
    ).lower()

    if risk_level not in ("low", "medium"):
        raise FieldFixError(
            "Automatic field correction requires LOW or MEDIUM risk."
        )

    if action_type != RecoveryAction.RETRY:
        raise FieldFixError(
            "Field correction is supported only with the retry action."
        )

    error_detail = failure_event.get("error_detail")

    if not isinstance(error_detail, dict):
        raise FieldFixError(
            "Validation event is missing error_detail. "
            "Manual review is required."
        )

    failing_field = error_detail.get("field")

    if failing_field != "pincode":
        raise FieldFixError(
            "The failing field is not the approved pincode field. "
            "Manual review is required."
        )

    original_payload = failure_event.get("payload")

    if not isinstance(original_payload, dict):
        raise FieldFixError(
            "Validation event is missing its request payload. "
            "Manual review is required."
        )

    correction = apply_field_fix(
        original_payload,
        action="correct_pincode",
        field=failing_field,
    )

    # Store only the action and before/after changes.
    # Do not store the complete request payload in recovery metadata.
    field_fix_metadata = {
        "action": correction["action"],
        "changed": correction["changed"],
    }

    corrected_payload = correction["payload"]

    return field_fix_metadata, corrected_payload


def _run_incident(
    api: RecoveryAPIClient,
    incident: dict,
) -> dict:
    """Run automatic recovery attempts for one diagnosed incident."""

    incident_id = incident["incident_id"]

    # Uncertain payments must always be handled manually.
    # Skip before making any recovery API calls.
    if incident.get("failure_type") == FailureType.PAYMENT_UNCERTAIN.value:
        return _record(
            incident_id,
            "skip",
            "needs_attention",
            "needs_attention",
            "Uncertain payment incident skipped. "
            "Manual review is required.",
        )

    resolution = api.get_resolution(incident_id)

    if resolution:
        action_type = RecoveryAction(resolution["action_type"])
    else:
        action_type = RecoveryAction.RETRY

    action_name = action_type.value

    while True:
        attempts = api.get_recovery_attempts(incident_id)
        attempt_number = len(attempts) + 1

        auto_attempts = sum(
            1 for attempt in attempts if attempt.get("automatic")
        )

        if auto_attempts >= MAX_AUTO_ATTEMPTS:
            return _record(
                incident_id,
                action_name,
                "retry_limit_reached",
                "needs_attention",
                "The three automatic recovery attempts have been used.",
            )

        idempotency_key = build_idempotency_key(
            incident["order_id"],
            action_type,
            attempt_number,
        )

        # Explicit runner pre-flight check.
        # The coordinator checks again immediately before execution.
        try:
            preflight = api.check_recovery(
                incident_id,
                {
                    "action_type": action_name,
                    "attempt_number": attempt_number,
                    "automatic": True,
                    "idempotency_key": idempotency_key,
                },
            )
        except RecoveryAPIError as exc:
            return _error_record(incident_id, action_name, exc)

        if preflight.get("duplicate"):
            existing = preflight.get("action") or {}

            return _record(
                incident_id,
                action_name,
                existing.get("result", "duplicate"),
                "needs_attention",
                "This recovery attempt was already recorded. "
                "The operation was not repeated.",
            )

        if not preflight.get("allowed"):
            return _record(
                incident_id,
                action_name,
                "blocked",
                "needs_attention",
                "Backend pre-flight did not allow recovery.",
            )

        if preflight.get("next_attempt_number") != attempt_number:
            return _record(
                incident_id,
                action_name,
                "blocked",
                "needs_attention",
                "The backend attempt number changed. No operation was run.",
            )

        # Prepare a field correction only after backend pre-flight.
        # This is a read-only lookup followed by a pure payload transformation.
        try:
            field_fix_metadata, corrected_payload = _prepare_field_fix(
                api,
                incident,
                action_type,
            )
        except FieldFixError as exc:
            return _record(
                incident_id,
                action_name,
                "needs_attention",
                "needs_attention",
                f"Field correction was not applied: {exc}",
            )

        operation_result = None

        def operation(_downstream_key: str) -> dict:
            nonlocal operation_result

            operation_result = simulated_operation(
                api,
                incident,
                action_type,
                attempt_number,
                payload=corrected_payload,
            )

            return operation_result

        def verify(result: Any) -> bool:
            if not isinstance(result, dict):
                return False

            # Use the timestamp captured by the actual operation.
            # A coordinator timestamp may be later than the event and
            # incorrectly cause verification to reject that event.
            verification_since = (
                operation_result.get("since")
                if isinstance(operation_result, dict)
                else result.get("since")
            )

            if not isinstance(verification_since, datetime):
                return False

            return verify_simulated_recovery(
                api,
                incident,
                verification_since,
                expected_payload=corrected_payload,
            )

        try:
            outcome = coordinate_recovery(
                api,
                incident_id,
                operation,
                action_type=action_type,
                automatic=True,
                verify=verify,
                idempotency_key=idempotency_key,
                max_attempts=3,
                has_resolution=bool(resolution),
                field_fix=field_fix_metadata,
            )
        except RecoveryAPIError as exc:
            return _error_record(incident_id, action_name, exc)
        except (
            httpx.RequestError,
            TimeoutError,
            ConnectionError,
        ) as exc:
            return _record(
                incident_id,
                action_name,
                "needs_attention",
                "needs_attention",
                f"Backend or operation connection failed: {exc}. "
                "The runner stopped to avoid an unsafe repeat.",
            )
        except ValueError as exc:
            return _record(
                incident_id,
                action_name,
                "blocked",
                "needs_attention",
                str(exc),
            )
        except RuntimeError as exc:
            return _record(
                incident_id,
                action_name,
                "needs_attention",
                "needs_attention",
                str(exc),
            )

        recorded_action = outcome.get("action") or {}
        recorded_incident = outcome.get("incident") or {}

        if outcome.get("needs_attention"):
            return _record(
                incident_id,
                action_name,
                "needs_attention",
                recorded_incident.get("status", "recovering"),
                outcome.get(
                    "reason",
                    "Recovery requires manual attention.",
                ),
            )

        if outcome.get("duplicate"):
            return _record(
                incident_id,
                action_name,
                recorded_action.get("result", "duplicate"),
                recorded_incident.get("status", "unknown"),
                "The backend reported an existing recovery attempt.",
            )

        if (
            recorded_action.get("result") == "success"
            and recorded_action.get("verified")
        ):
            if field_fix_metadata:
                success_reason = (
                    "Approved field correction was applied. "
                    "The corrected payload was verified successfully."
                )
            else:
                success_reason = (
                    "Simulated event was successful and verification passed."
                )

            return _record(
                incident_id,
                action_name,
                "success",
                recorded_incident.get("status", "resolved"),
                success_reason,
            )

        if recorded_action.get("result") == "failed":
            if recorded_incident.get("status") == "escalated":
                return _record(
                    incident_id,
                    action_name,
                    "failed",
                    "escalated",
                    "The backend escalated the incident after the "
                    "automatic retry limit.",
                )

            # A failed attempt can be followed by another attempt.
            # The next loop checks permission and the backend limit again.
            continue

        return _record(
            incident_id,
            action_name,
            recorded_action.get("result", "unknown"),
            recorded_incident.get("status", "needs_attention"),
            "Recovery ended without a confirmed verified result.",
        )


def run_recovery_once(base_url: str) -> list[dict]:
    """Process diagnosed incidents once and return one record per incident."""

    results = []

    with httpx.Client(base_url=base_url, timeout=10.0) as client:
        api = RecoveryAPIClient(client)

        incidents = api.list_diagnosed_incidents()

        for incident in incidents:
            if incident.get("status") != "diagnosed":
                continue

            incident_id = incident["incident_id"]

            try:
                result = _run_incident(api, incident)
            except RecoveryAPIError as exc:
                result = _error_record(
                    incident_id,
                    "unknown",
                    exc,
                )
            except (
                httpx.RequestError,
                TimeoutError,
                ConnectionError,
            ) as exc:
                result = _record(
                    incident_id,
                    "unknown",
                    "needs_attention",
                    "needs_attention",
                    f"Could not process incident: {exc}",
                )

            results.append(result)

            print(
                f"{result['incident_id']}: "
                f"action={result['action']}, "
                f"result={result['result']}, "
                f"status={result['final_status']} — "
                f"{result['reason']}"
            )

    return results


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Run one OrderFlow Sentinel automatic recovery cycle."
    )
    parser.add_argument(
        "--base-url",
        default=os.getenv(
            "SENTINEL_URL",
            "http://127.0.0.1:8000",
        ),
        help="Backend API base URL",
    )
    args = parser.parse_args()

    run_recovery_once(args.base_url)
