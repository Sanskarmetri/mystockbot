"""Signal report invariants per spec §8."""
from src.validation import EXECUTION_STATUS, make_no_trade


def test_phase1_always_no_trade():
    r = make_no_trade("TCS")
    assert r.signal == "NO-TRADE"
    assert r.execution_status == "NOT EXECUTED — USER DECISION REQUIRED"
    assert r.execution_status == EXECUTION_STATUS


def test_no_fabricated_targets_by_default():
    r = make_no_trade("TCS")
    assert r.entry_condition == ""
    assert r.exit_target == ""
    assert "Phase 1" in r.reason
