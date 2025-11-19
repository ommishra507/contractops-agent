# backend/app/extractor_worker.py
import json
import time
import logging

# assume these are available from your project
from app.tools.pdf2text import pdf_to_text
from app.tools.clause_splitter import split_clauses  # replace with your real splitter
from app.db import get_conn  # if you need DB access

# these should be created/initialised elsewhere and passed in (example shows simple redis usage)
# import redis
# redis_cli = redis.Redis(...)

RESULT_PREFIX = "result:"  # keep consistent with other code
LOG = logging.getLogger("extractor")
logging.basicConfig(level=logging.INFO)


def process_task(task: dict, msg: dict, redis_cli):
    """
    task: dict with at least 'task_id' and fields needed by extractor (e.g., document_uri)
    msg: original incoming message dict (contains 'from' to reply to and optional context)
    redis_cli: redis client instance
    """
    try:
        doc = task.get("document_uri") or task.get("file_path") or task.get("path")
        if not doc:
            raise ValueError("No document path provided in task")

        # extract text from pdf
        text = pdf_to_text(doc)

        # split into clauses (ensure split_clauses exists and returns a list/dict)
        clauses = split_clauses(text)

        res = {"clauses": clauses}

        # store result in redis, expire in 1 hour
        key = RESULT_PREFIX + str(task["task_id"])
        redis_cli.set(key, json.dumps(res, default=str), ex=3600)

        # push RESULT message to coordinator queue (reply to original sender)
        target = msg.get("from")
        if not target:
            raise ValueError("Original message missing 'from' (target queue)")

        resp_msg = {
            "id": str(task["task_id"]),
            "from": "extractor",
            "to": target,
            "type": "RESULT",
            "result": res,
            "context": msg.get("context", {}),
            "meta": {"created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
        }

        queue_name = f"queue:{target}"
        redis_cli.lpush(queue_name, json.dumps(resp_msg, default=str))

        LOG.info("Processed task %s -> stored %s and pushed to %s", task["task_id"], key, queue_name)

    except Exception as e:
        LOG.exception("Failed to process task %s: %s", task.get("task_id"), e)
        # push an ERROR message back so coordinator knows it failed
        target = msg.get("from", "coordinator")
        err_msg = {
            "id": str(task.get("task_id", "")),
            "from": "extractor",
            "to": target,
            "type": "ERROR",
            "error": {"message": str(e)},
            "context": msg.get("context", {}),
            "meta": {"created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
        }
        try:
            redis_cli.lpush(f"queue:{target}", json.dumps(err_msg, default=str))
        except Exception:
            LOG.exception("Failed to send ERROR message for task %s", task.get("task_id"))


def worker(redis_cli, poll_queue="queue:extractor", stop_after=None):
    """
    Simple worker loop that pops tasks from Redis list `poll_queue`.
    Expects each list item to be a JSON message with 'task' and 'msg' or similar.
    stop_after: optional int seconds to run (useful for testing)
    """
    start = time.time()
    LOG.info("Extractor worker started, polling %s", poll_queue)
    while True:
        if stop_after and (time.time() - start) > stop_after:
            LOG.info("Stopping worker after %s seconds", stop_after)
            break

        item = redis_cli.brpop(poll_queue, timeout=5)  # returns (queue, value) or None
        if not item:
            continue

        _, raw = item
        try:
            incoming = json.loads(raw)
        except Exception:
            LOG.exception("Invalid JSON popped from %s: %r", poll_queue, raw)
            continue

        # normalization: support either { "task": {...}, "msg": {...} } or flat message
        task = incoming.get("task") or incoming
        msg = incoming.get("msg") or incoming.get("meta", {}) or {"from": incoming.get("from", "coordinator")}

        process_task(task, msg, redis_cli)


if __name__ == "__main__":
    # example usage: create a redis client and run the worker
    import redis

    redis_cli = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
    worker(redis_cli)
