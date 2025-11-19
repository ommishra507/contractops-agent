# tests/test_extractor.py
from app.agents.extractor import split_clauses


def test_split_simple():
    text = (
        "This is clause one.\n\n"
        "This is clause two which is a bit longer and "
        "contains more details about obligations."
    )

    clauses = split_clauses(text)

    assert len(clauses) == 2
    # Ensure clause text content is normalized and reasonable
    assert isinstance(clauses[0]["text"], str)
    assert clauses[0]["text"].strip() != ""

