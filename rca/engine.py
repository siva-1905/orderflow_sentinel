
"""Main root-cause analysis engine for OrderFlow Sentinel.

This module coordinates diagnosis rules, evidence analysis, confidence
scoring, and risk assessment to produce a DiagnosisIn response.
"""

from typing import Sequence

from contracts.models import (
    DiagnosisIn,
    FailingParameter,
    Incident,
    OrderEvent,
)
from rca.confidence import calculate_confidence
from rca.evidence import analyze_evidence
from rca.risk_assessor import assess_risk
from rca.rules import get_diagnosis_rule

def _extract_failing_parameter(
    incident: Incident,
    events: Sequence[OrderEvent],
) -> FailingParameter | None:
    """Extract the failing request parameter from the latest relevant event."""

    failed_events = [
        event
        for event in events
        if event.service == incident.failing_service
        and event.error_detail is not None
    ]

    if not failed_events:
        return None

    latest_event = max(
        failed_events,
        key=lambda event: event.timestamp,
    )

    error_detail = latest_event.error_detail
    field_name = error_detail.field

    payload = latest_event.payload or {}

    return FailingParameter(
        name=field_name,
        observed=payload.get(field_name),
        rule=error_detail.rule,
        message=error_detail.message,
    )

def diagnose(
    incident: Incident,
    events: Sequence[OrderEvent],
) -> DiagnosisIn:
    """Perform root-cause analysis for an incident.

    The function combines the failure-specific rule with correlated event
    evidence, calculates confidence, and assesses operational risk.

    It does not execute recovery actions or approve operator requests.

    Args:
        incident: Incident requiring root-cause analysis.
        events: Related order events for the incident's order.

    Returns:
        A DiagnosisIn object containing the probable root cause,
        confidence score, supporting evidence, risk level, and
        recommended action.

    Raises:
        ValueError: If supplied events belong to another order or
            the incident has no corresponding diagnosis rule.
    """
    # Step 1: Retrieve the rule for the detected failure type.
    diagnosis_rule = get_diagnosis_rule(incident.failure_type)

    # Step 2: Analyze and correlate the related order events.
    evidence_summary = analyze_evidence(
        incident=incident,
        events=events,
    )

    # Step 3: Calculate confidence using the available evidence.
    confidence = calculate_confidence(
        incident=incident,
        events=events,
        evidence_summary=evidence_summary,
    )

    # Step 4: Assess operational risk and recovery safety.
    risk_assessment = assess_risk(
        incident=incident,
        events=events,
        evidence_summary=evidence_summary,
        diagnosis_rule=diagnosis_rule,
    )

    failing_parameter = _extract_failing_parameter(
        incident=incident,
        events=events,
    )
    # Step 5: Construct a service-specific root-cause explanation.
    
    root_cause = (
    f"{incident.failing_service.value.capitalize()} service: "
    f"{diagnosis_rule.root_cause}"
    )

    if (
        incident.failure_type.value == "validation_reject"
        and failing_parameter is not None
        and failing_parameter.name == "pincode"
    ):
        pincode_event = max(
            (
                event
                for event in events
                if event.service == incident.failing_service
                and event.error_detail is not None
                and event.error_detail.field == "pincode"
            ),
            key=lambda event: event.timestamp,
            default=None,
        )

        locality = (
            pincode_event.payload.get("locality")
            if pincode_event and pincode_event.payload
            else None
        )

        if locality:
            root_cause = (
                f"Pincode {failing_parameter.observed} does not match "
                f"locality {locality}."
            )

    # Step 6: Prepare supporting evidence and reasoning.
    evidence = list(evidence_summary.evidence)

    evidence.append(
        f"Diagnosis reasoning: {diagnosis_rule.reasoning}"
    )

    evidence.append(
        f"Retry safety condition: {diagnosis_rule.retry_condition}"
    )

    evidence.append(
        f"Risk assessment: {risk_assessment.rationale}"
    )

    if incident.failure_type.value == "validation_reject":
        evidence.append(
            "Field correction is permitted only through the approved "
            "recovery workflow; unrestricted automatic retries are not permitted."
        )
    else:
        evidence.append(
            f"Automatic recovery permitted by RCA risk policy: "
            f"{risk_assessment.automatic_recovery_allowed}."
        )

    # Explicitly communicate when the evidence is insufficient.
    if confidence < 0.50:
        evidence.append(
            "Confidence is below 0.50. The available evidence is "
            "insufficient or incomplete; operator review is recommended."
        )



    # Step 7: Return the existing shared diagnosis contract.
    return DiagnosisIn(
        root_cause=root_cause,
        confidence=confidence,
        evidence=evidence,
        risk_level=risk_assessment.risk_level,
        recommended_action=risk_assessment.recommended_action,
        failing_parameter=failing_parameter,
    )
