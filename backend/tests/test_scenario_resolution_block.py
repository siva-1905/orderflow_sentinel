from simulator.scenarios import _resolution_block

FIX = {"action": "correct_pincode", "changed": {"pincode": {"before": "611024", "after": "600024"}}}


def attempt(**extra):
    return {"action_type": "retry", "attempt_number": 1, "verified": True, **extra}


def test_resolution_block_describes_the_field_correction():
    assert _resolution_block([attempt(field_fix=FIX)]) == {
        "action": "correct_pincode",
        "changed": {"pincode": {"before": "611024", "after": "600024"}},
        "verified": True,
    }


def test_resolution_block_reports_an_unverified_fix_as_not_verified():
    assert _resolution_block([attempt(field_fix=FIX, verified=False)])["verified"] is False


def test_resolution_block_uses_the_last_attempt():
    block = _resolution_block([attempt(field_fix=FIX), attempt(attempt_number=2)])
    assert block == {"action": "retry", "changed": {}, "verified": True}


def test_plain_retry_is_described_without_changed_fields():
    assert _resolution_block([attempt()]) == {"action": "retry", "changed": {}, "verified": True}


def test_no_resolution_block_without_attempts():
    assert _resolution_block([]) is None