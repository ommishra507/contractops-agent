# tests/test_policy.py
from app.agents.policy import rule_has_termination, rule_has_governing_law


def test_terms():
    payload = {
        "clauses": [
            {"text": "This Agreement may be terminated by either party."}
        ]
    }
    r = rule_has_termination(payload)
    assert r["result"] == "pass"

    payload2 = {"clauses": [{"text": "No mention."}]}
    assert rule_has_termination(payload2)["result"] == "fail"
