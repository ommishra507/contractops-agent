# backend/app/tools/context_compactor.py

def compact(clauses, validations, top_k=5):
    """
    Simple compaction strategy:
    - Pick top_k longest clauses (by text length)
    - Summarize them (first 300 chars each)
    - Append validation results
    """
    # Sort clauses by text length (descending)
    clauses_sorted = sorted(
        clauses,
        key=lambda c: len(c.get("text", "")),
        reverse=True
    )

    # Select top_k clauses
    pick = clauses_sorted[:top_k]

    # Summaries of selected clauses
    summary = []
    for c in pick:
        t = c.get("text", "").strip()
        summary.append(t[:300])  # take first 300 characters

    # Validation lines
    val_lines = [f"{v['rule']} -> {v['result']}" for v in validations]

    return "\n\n".join([
        "CLAUSES:\n" + "\n\n".join(summary),
        "VALIDATIONS:\n" + "\n".join(val_lines)
    ])
