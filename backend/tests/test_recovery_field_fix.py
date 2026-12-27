
import pytest

from recovery.field_fix import FieldFixError, apply_field_fix


@pytest.fixture
def validation_payload():
    return {
        "street_address": "4, 6th Cross St, United India Colony, Kodambakkam",
        "locality": "Kodambakkam",
        "city": "Chennai",
        "state": "Tamil Nadu",
        "pincode": "611024",
    }


def test_correct_pincode_for_approved_locality(validation_payload):
    result = apply_field_fix(
        validation_payload,
        action="correct_pincode",
        field="pincode",
    )

    assert result["changed"]["pincode"] == {
        "before": "611024",
        "after": "600024",
    }
    assert result["payload"]["pincode"] == "600024"
    assert result["payload"]["locality"] == "Kodambakkam"


def test_original_payload_is_not_modified(validation_payload):
    original = validation_payload.copy()

    apply_field_fix(
        validation_payload,
        action="correct_pincode",
        field="pincode",
    )

    assert validation_payload == original


def test_unknown_locality_is_rejected(validation_payload):
    validation_payload["locality"] = "Unknown Locality"

    with pytest.raises(FieldFixError, match="No approved pincode mapping"):
        apply_field_fix(
            validation_payload,
            action="correct_pincode",
            field="pincode",
        )


def test_missing_locality_is_rejected(validation_payload):
    del validation_payload["locality"]

    with pytest.raises(FieldFixError, match="Locality evidence is required"):
        apply_field_fix(
            validation_payload,
            action="correct_pincode",
            field="pincode",
        )


def test_unapproved_original_pincode_is_rejected(validation_payload):
    validation_payload["pincode"] = "600001"

    with pytest.raises(FieldFixError, match="not an approved correction candidate"):
        apply_field_fix(
            validation_payload,
            action="correct_pincode",
            field="pincode",
        )

def test_correct_pincode_for_t_nagar():
    payload = {
        "locality": "T. Nagar",
        "city": "Chennai",
        "pincode": "600020",
    }

    result = apply_field_fix(
        payload,
        action="correct_pincode",
        field="pincode",
    )

    assert result["changed"]["pincode"] == {
        "before": "600020",
        "after": "600017",
    }
    assert result["payload"]["pincode"] == "600017"
    assert payload["pincode"] == "600020"


def test_correct_pincode_for_adyar():
    payload = {
        "locality": "Adyar",
        "city": "Chennai",
        "pincode": "600017",
    }

    result = apply_field_fix(
        payload,
        action="correct_pincode",
        field="pincode",
    )

    assert result["changed"]["pincode"] == {
        "before": "600017",
        "after": "600020",
    }
    assert result["payload"]["pincode"] == "600020"
    assert payload["pincode"] == "600017"


def test_wrong_pincode_for_locality_is_rejected():
    payload = {
        "locality": "T. Nagar",
        "city": "Chennai",
        "pincode": "611024",
    }

    with pytest.raises(
        FieldFixError,
        match="not an approved correction candidate",
    ):
        apply_field_fix(
            payload,
            action="correct_pincode",
            field="pincode",
        )
