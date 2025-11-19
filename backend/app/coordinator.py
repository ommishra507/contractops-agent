# backend/app/coordinator.py
import json
import time
import uuid
import os
import logging
from pathlib import Path

from app.db import create_job_record, update_job, get_job
from app.session_service import session_service

import redis

LOG = logging.getLogger("coordinator")
logging.basicConfig(level=logging.INFO)

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
# decode_responses so redis.get returns str not bytes
redis_cli = redis.Redis.from_url(REDIS_URL, decode_responses=True)

# helper to push A2A messages
def send_message(from_agent: str, to_agent: str, task: dict, context: dict = None) -> dict:
    msg = {
        "id": str(uuid.uuid4()),
        "from": from_agent,
        "to": to_agent,
        "type": "TASK",
        "task": task,
        "context": context or {"trace_id": str(uuid.uuid4())},
        "meta": {"created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
    }
    try:
        redis_cli.lpush(f"queue:{to_agent}", json.dumps(msg, default=str))
    except Exception:
        LOG.exception("Failed to send message to queue:%s", to_agent)
        raise
    return msg


# await result by polling Redis key
def await_result(task_id: str, timeout: float = 30.0, poll_interval: float = 0.5):
    waited = 0.0
    key = "result:" + str(task_id)
    while waited < timeout:
        try:
            v = redis_cli.get(key)
            if v:
                try:
                    return json.loads(v)
                except Exception:
                    LOG.exception("Failed to parse JSON from result key %s: %r", key, v)
                    return None
        except Exception:
            LOG.exception("Redis error while getting %s", key)
            return None
        time.sleep(poll_interval)
        waited += poll_interval
    return None


def create_job(job_id: str, file_path: str):
    session_id = session_service.create({"u": "demo"})
    create_job_record(job_id, file_path, session_id)


def start_job(job_id: str):
    job = get_job(job_id)
    if not job:
        LOG.error("job not found %s", job_id)
        return

    update_job(job_id, status="running")

    # Step 1: ask extractor
    task1 = {
        "task_id": f"{job_id}-extract",
        "action": "extract_clauses",
        "payload": {"document_uri": job["file_path"]},
    }
    send_message("coordinator", "extractor", task1, context={"session_id": job.get("session_id")})

    res1 = await_result(task1["task_id"], timeout=60)
    if not res1:
        update_job(job_id, status="failed", result="extractor_timeout")
        LOG.error("Extractor timeout for job %s", job_id)
        return

    # extracted clauses may be either directly returned or nested in a dict
    # expected format: {"clauses": [...]}
    clauses = res1.get("clauses") if isinstance(res1, dict) else None
    if clauses is None:
        # maybe extractor put the result under a "result" wrapper (defensive)
        clauses = res1.get("result", {}).get("clauses") if isinstance(res1.get("result", {}), dict) else None

    if not clauses:
        update_job(job_id, status="failed", result="no_clauses_extracted")
        LOG.error("No clauses extracted for job %s; res1=%r", job_id, res1)
        return

    # Step 2: parallel policy + memory
    task2 = {
        "task_id": f"{job_id}-policy",
        "action": "validate_policy",
        "payload": {"clauses": clauses, "document_uri": job["file_path"]},
    }
    task3 = {
        "task_id": f"{job_id}-memory",
        "action": "store_memory",
        "payload": {"clauses": clauses, "document_uri": job["file_path"]},
    }

    send_message("coordinator", "policy", task2, context={"session_id": job.get("session_id")})
    send_message("coordinator", "memory", task3, context={"session_id": job.get("session_id")})

    pres = await_result(task2["task_id"], timeout=30)
    mres = await_result(task3["task_id"], timeout=30)

    # defensive defaults if workers failed/timeout
    pres_validations = pres.get("validations", []) if isinstance(pres, dict) else []
    mres_info = mres or {}

    # compaction
    try:
        from app.tools.context_compactor import compact

        compacted = compact(clauses, pres_validations)
    except Exception:
        LOG.exception("Context compaction failed for job %s", job_id)
        compacted = "COMPCTION_FAILED"

    # produce suggestion via mock LLM (simple template)
    suggestion_text = (
        "Suggested edits based on compacted context:\n\n"
        + (compacted[:800] if isinstance(compacted, str) else str(compacted)[:800])
    )

    update_job(job_id, status="in_review", result=suggestion_text)

    LOG.info("Job moved to in_review %s", job_id)
    return {"job_id": job_id, "status": "in_review", "result": suggestion_text}


def get_job_status(job_id: str):
    job = get_job(job_id)
    if not job:
        return {"error": "not found"}
    return {"job_id": job["job_id"], "status": job["status"], "result": job.get("result")}


# NOTE: this module intentionally provides functions (create_job, start_job) that
# are called by the FastAPI `main.py` background task. Don't run a worker loop here.
