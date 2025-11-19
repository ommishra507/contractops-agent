# backend/app/agents/policy.py
import time
import json
import logging
import os
import re

import redis

from app.tools.mcp import run_validator

LOG = logging.getLogger("policy")
logging.basicConfig(level=logging.INFO)

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
# Use decode_responses so we get/put str instead of bytes
redis_cli = redis.Redis.from_url(REDIS_URL, decode_responses=True)

QUEUE = "queue:policy"
RESULT_PREFIX = "result:"

# precompile regex for numeric search
_NUM_RE = re.compile(r"\b(\d{2,9})\b")


def _clause_text(c):
    """Safe helper to get clause text as a lowercase string."""
    if not isinstance(c, dict):
        return ""
    return str(c.get("text", "")).lower()


def rule_has_termination(payload):
    clauses = payload.get("clauses", []) if payload else []
    found = any("termination" in _clause_text(c) for c in clauses)
    return {"rule": "termination_clause_present", "result": "pass" if found else "fail"}


def rule_has_governing_law(payload):
    clauses = payload.get("clauses", []) if payload else []
    found = any(
        ("governing law" in _clause_text(c)) or ("governed by" in _clause_text(c))
        for c in clauses
    )
    return {
        "rule": "governing_law_present",
        "result": "pass" if found else "fail",
    }


def rule_liability_limit(payload):
    # naive: look for 'liability' and a number
    clauses = payload.get("clauses", []) if payload else []
    for c in clauses:
        t = _clause_text(c)
        if "liability" in t:
            m = _NUM_RE.search(t)
            if m:
                try:
                    val = int(m.group(1))
                    return {
                        "rule": "liability_limit_under_threshold",
                        "result": "pass" if val < 100_000 else "fail",
                        "value": val,
                    }
                except Exception:
                    return {
                        "rule": "liability_limit_under_threshold",
                        "result": "error",
                        "detail": "invalid numeric parse",
                    }
    return {"rule": "liability_limit_under_threshold", "result": "unknown"}


VALIDATORS = [rule_has_termination, rule_has_governing_law, rule_liability_limit]


def _process_message(msg: dict):
    """
    Process a single message dict coming from the queue.
    Expected message structure: {"task": {...}, "from": "<sender>", "context": {...}}
    """
    task = msg.get("task") or {}
    task_id = task.get("task_id") or task.get("id") or None
    payload = task.get("payload") or {}

    if not task_id:
        LOG.error("Received task message without task_id: %r", msg)
        return

    results = []
    for v in VALIDATORS:
        try:
            out = run_validator(v, payload, timeout=3)
        except Exception as exc:
            LOG.exception("run_validator raised for %s: %s", v.__name__, exc)
            results.append({"rule": v.__name__, "result": "error", "detail": str(exc)})
            continue

        status = out.get("status")
        if status == "ok":
            # validator returned successfully
            result_obj = out.get("result")
            # ensure we have dict-like result
            if isinstance(result_obj, dict):
                results.append(result_obj)
            else:
                results.append({"rule": v.__name__, "result": "ok", "value": result_obj})
        elif status == "timeout":
            results.append({"rule": v.__name__, "result": "timeout"})
        else:
            # error or unexpected status
            detail = out.get("detail", "unknown error")
            results.append({"rule": v.__name__, "result": "error", "detail": detail})

    res = {"validations": results, "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    # store result (expire in 1 hour)
    try:
        redis_cli.set(RESULT_PREFIX + str(task_id), json.dumps(res, default=str), ex=3600)
    except Exception:
        LOG.exception("Failed to save result for task %s", task_id)

    # push RESULT message back to origin queue
    origin = msg.get("from") or "coordinator"
    resp_msg = {
        "id": str(task_id),
        "from": "policy",
        "to": origin,
        "type": "RESULT",
        "result": res,
        "context": msg.get("context", {}),
        "meta": {"created_at": res["created_at"]},
    }

    try:
        redis_cli.lpush(f"queue:{origin}", json.dumps(resp_msg, default=str))
    except Exception:
        LOG.exception("Failed to push RESULT message for task %s to queue:%s", task_id, origin)


def worker(poll_queue: str = QUEUE, brpop_timeout: int = 5):
    LOG.info("Policy worker started, polling %s", poll_queue)
    while True:
        try:
            item = redis_cli.brpop(poll_queue, timeout=brpop_timeout)
            if not item:
                continue
            # brpop returns (queue_name, value)
            _, raw = item
            try:
                msg = json.loads(raw)
            except Exception:
                LOG.exception("Invalid JSON from queue %s: %r", poll_queue, raw)
                continue

            _process_message(msg)

        except Exception:
            LOG.exception("Unexpected error in policy worker loop")
            time.sleep(1)


if __name__ == "__main__":
    worker()
