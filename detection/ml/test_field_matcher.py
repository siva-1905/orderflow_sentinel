import json

from detection.ml.field_check import SAMPLE, failure_from, load_whitelist, run_report
from detection.ml.field_matcher import MIN_CONFIDENCE, suggest

WHITELIST = {"correct_pincode": "pincode"}
PINCODE = {"failure_type": "validation_reject", "service": "oms", "field": "pincode", "bad_value": "611024",
           "rule": "valid pincode for locality", "message": "Pincode does not match locality"}


def test_suggests_the_whitelisted_fix_for_the_failing_field():
    out = suggest(PINCODE, WHITELIST)
    assert out["fix"] == "correct_pincode" and out["field"] == "pincode"
    assert 0 < out["confidence"] <= 1


def test_output_has_only_fix_field_and_confidence_and_never_a_value():
    out = suggest(PINCODE, WHITELIST)
    assert set(out) == {"fix", "field", "confidence"}
    assert "611024" not in json.dumps(out)


def test_no_suggestion_when_no_whitelisted_fix_changes_that_field():
    assert suggest({**PINCODE, "field": "street_address"}, WHITELIST) is None


def test_no_suggestion_without_a_failing_field():
    assert suggest({**PINCODE, "field": None}, WHITELIST) is None


def test_payment_is_never_matched():
    assert suggest({**PINCODE, "service": "payment"}, WHITELIST) is None
    assert suggest({**PINCODE, "failure_type": "payment_uncertain"}, WHITELIST) is None


def test_it_chooses_by_field_among_several_whitelisted_fixes():
    wl = {"correct_pincode": "pincode", "normalise_address": "street_address"}
    assert suggest({**PINCODE, "field": "street_address"}, wl)["fix"] == "normalise_address"
    assert suggest(PINCODE, wl)["fix"] == "correct_pincode"


def test_it_ranks_two_fixes_for_the_same_field_by_text():
    wl = {"clear_pincode": "pincode", "correct_pincode": "pincode"}
    assert suggest(PINCODE, wl)["fix"] == "correct_pincode"


def test_min_confidence_is_a_provisional_setting_that_is_not_applied():
    assert MIN_CONFIDENCE == 0.80
    assert suggest({**PINCODE, "rule": "", "message": ""}, WHITELIST) is not None  # no cut-off applied


def test_failure_is_built_from_error_detail_and_payload():
    raw = [e for e in json.loads(SAMPLE.read_text(encoding="utf-8")) if e["order_id"] == "ORD-1027"][0]
    failure = failure_from({"failure_type": "validation_reject", "failing_service": "oms"}, raw)
    assert failure["field"] == "pincode" and failure["bad_value"] == "611024"


def test_report_says_simulated_and_reports_the_tie():
    raw = json.loads(SAMPLE.read_text(encoding="utf-8"))
    incidents = [{"order_id": "ORD-1027", "failure_type": "validation_reject", "failing_service": "oms"}]
    report = run_report(raw, incidents, WHITELIST, "test")
    assert "SIMULATED DATA" in report and "Result: TIE" in report and "UNEXPECTED" not in report


def test_whitelist_loader_always_returns_a_dict_and_a_source():
    whitelist, source = load_whitelist()
    assert isinstance(whitelist, dict) and whitelist and source


def test_suggest_without_a_whitelist_uses_the_recovery_one():
    out = suggest(PINCODE)
    assert out is not None and out["fix"] == "correct_pincode"