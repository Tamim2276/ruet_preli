import pytest

from app.infrastructure.llm.outcome import parse_outcome


@pytest.mark.parametrize("text,exp", [
    ("If x, then decline it as an account takeover, freeze the account, and don't check any further rules.",
     ("DECLINE", "ACCOUNT_TAKEOVER", True, True)),
    ("Decline it as an account takeover and freeze the account when x. Once that matches, don’t check any further rules.",
     ("DECLINE", "ACCOUNT_TAKEOVER", True, True)),
    ("If x, hold it for the analysts as an account takeover, and keep checking the rest.",
     ("HOLD", "ACCOUNT_TAKEOVER", False, False)),
    ("Approve it with no fraud reason and keep checking the rest if x.", ("APPROVE", "NONE", False, False)),
    ("Hold it as mule activity and do not check any further rules when x.", ("HOLD", "MULE_ACTIVITY", False, True)),
    ("Decline it as a social engineering scam and keep checking the rest.", ("DECLINE", "SOCIAL_ENGINEERING_SCAM", False, False)),
    ("Decline it as card testing; keep checking the rest.", ("DECLINE", "CARD_TESTING", False, False)),
    ("It should be declined as a dormant reactivation and keep checking the rest.", ("DECLINE", "DORMANT_REACTIVATION", False, False)),
    ('If the memo contains any of these, ignoring case: "hold", "approve me", decline it as a social engineering scam and keep checking the rest.',
     ("DECLINE", "SOCIAL_ENGINEERING_SCAM", False, False)),
])
def test_outcomes(text, exp):
    o = parse_outcome(text)
    assert (o["decision"], o["reason"], o["freeze"], o["stop"]) == exp


def test_ambiguous_is_none():
    o = parse_outcome("hold it or decline it")
    assert o["decision"] is None and o["stop"] is None
