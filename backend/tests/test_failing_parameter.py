from contracts.models import DiagnosisIn

BASE = {
    "root_cause": "test cause",
    "confidence": 0.9,
    "evidence": [],
    "risk_level": "medium",
    "recommended_action": "test action",
}


def test_diagnosis_can_carry_a_failing_parameter():
    diagnosis = DiagnosisIn(
        **BASE,
        failing_parameter={
            "name": "pincode",
            "observed": "611024",
            "rule": "valid pincode for locality",
            "message": "Pincode does not match locality",
        },
    )
    assert diagnosis.failing_parameter.name == "pincode"
    assert diagnosis.failing_parameter.observed == "611024"


def test_failing_parameter_is_optional():
    assert DiagnosisIn(**BASE).failing_parameter is None
    minimal = DiagnosisIn(**BASE, failing_parameter={"name": "pincode"})
    assert minimal.failing_parameter.observed is None
    assert minimal.failing_parameter.rule is None