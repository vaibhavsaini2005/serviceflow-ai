from __future__ import annotations

from app.message_intelligence.parser import interpret_messages


def test_wet_service_done():
    res = interpret_messages(["ac wet service done"])
    assert res.outcome == "closed"
    assert res.pending_reason is None
    assert not res.contradiction_flag
    assert res.confidence >= 0.8


def test_call_not_pick():
    res = interpret_messages(["call not pick"])
    assert res.outcome == "pending"
    assert res.pending_reason == "Call not picked"
    assert res.contact_attempted is True


def test_hinglish_cust_not_home_no_ans():
    res = interpret_messages(["cust not home call kiya no ans"])
    assert res.outcome == "pending"
    assert res.pending_reason == "Call not picked"
    assert res.contact_attempted is True


def test_hinglish_pcb_required():
    res = interpret_messages(["pcb reqd customer ko bola spare ane pe ayenge"])
    assert res.outcome == "pending"
    assert res.pending_reason == "Spare required"
    assert res.required_spare == "PCB"
    assert res.customer_informed is True


def test_contradiction_blocks_closure():
    res = interpret_messages(["ac installed but gas leak"])
    assert res.contradiction_flag is True
    assert res.outcome == "pending"
    assert "gas leak" in res.contradiction_detail.lower()


def test_customer_revisit_tomorrow():
    res = interpret_messages(["customer said come tom"])
    assert res.outcome == "pending"
    assert res.pending_reason == "Customer requested revisit"


def test_instal_done_cust_ok():
    res = interpret_messages(["instal done cust ok"])
    assert res.outcome == "closed"
    assert not res.contradiction_flag


def test_spare_not_available():
    res = interpret_messages(["spare not available"])
    assert res.outcome == "pending"
    assert res.pending_reason == "Spare unavailable"


def test_negated_done_does_not_close():
    res = interpret_messages(["work not done customer refused"])
    assert res.outcome != "closed"


def test_unclear_empty_or_gibberish():
    assert interpret_messages([""]).outcome == "unclear"
    assert interpret_messages(["ok"]).outcome == "unclear"
