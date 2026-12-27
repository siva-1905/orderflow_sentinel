
"""Safe, whitelisted field corrections for OrderFlow Sentinel."""

from copy import deepcopy
from typing import Any


# Explicitly approved reference mapping for the validation_reject demo.
PINCODE_BY_LOCALITY = {
    "Kodambakkam": "600024",
    "T. Nagar": "600017",
    "Adyar": "600020",
}

# Only these known incorrect values may be corrected for each locality.
INVALID_PINCODE_BY_LOCALITY = {
    "Kodambakkam": "611024",
    "T. Nagar": "600020",
    "Adyar": "600017",
}


class FieldFixError(ValueError):
    """Raised when a field correction is missing, invalid, or unapproved."""


def apply_field_fix(
    payload: dict[str, Any],
    *,
    action: str,
    field: str,
) -> dict[str, Any]:
    """Apply one approved correction without mutating the original payload."""

    if not isinstance(payload, dict):
        raise FieldFixError("Payload must be a dictionary.")

    if action != "correct_pincode":
        raise FieldFixError(f"Unsupported field-fix action: {action}")

    if field != "pincode":
        raise FieldFixError(
            "correct_pincode can only modify the pincode field."
        )

    # Use locality from the actual event payload, never caller-supplied evidence.
    locality = payload.get("locality")

    if not isinstance(locality, str) or not locality.strip():
        raise FieldFixError("Locality evidence is required in the payload.")

    # Require an exact approved locality match.
    approved_pincode = PINCODE_BY_LOCALITY.get(locality)

    if approved_pincode is None:
        raise FieldFixError(
            "No approved pincode mapping exists for this locality."
        )

    before = payload.get("pincode")

    if not isinstance(before, str):
        raise FieldFixError("The original pincode must be a text string.")

    if before == approved_pincode:
        raise FieldFixError(
            "The pincode already matches the approved mapping."
        )

    # Only the explicitly approved incorrect value for this locality is allowed.
    expected_invalid_pincode = INVALID_PINCODE_BY_LOCALITY[locality]

    if before != expected_invalid_pincode:
        raise FieldFixError(
            "The supplied pincode is not an approved correction candidate."
        )

    corrected_payload = deepcopy(payload)
    corrected_payload["pincode"] = approved_pincode

    return {
        "action": action,
        "changed": {
            "pincode": {
                "before": before,
                "after": approved_pincode,
            }
        },
        "payload": corrected_payload,
    }
