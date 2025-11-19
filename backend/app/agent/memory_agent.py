# backend/app/agents/memory_agent.py
import os
import json
import time
import logging
from pathlib import Path
import sqlite3

import redis

LOG = logging.getLogger("memory_agent")
logging.basicConfig(level=logging.INFO)

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
# decode_responses=True so we get str instead of bytes from Redis
redis_cli = redis.Redis.from_url(REDIS_URL, decode_responses=True)

QUEUE = "queue:memory"

# ensure data directory exists
BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "memory.db"
# sqlite connection (note: for production consider a connection-per-thread or a proper DB)
conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
conn.execute(
    """
    CREATE TABLE IF NOT EXISTS memories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        doc_id TEXT,
        clause_id TEXT,
        text TEXT,
        created_at REAL
    )
    """
)
conn.commit()


def embed_text_mock(text: str) -> int:
    """Very naive embedding (demo only): stable-ish integer hash."""
    return abs(hash(text)) % (10**8)


def _store_clause(doc_id, clause):
    """
    Insert a clause row into the DB. We truncate text to avoid huge rows.
    """
    clause_id = clause.get("id")
    txt = clause.get("text", "")[:4000]  # limit length to reasonable size
    created_at = time.time()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO memories (doc_id, clause_id, text, created_at) VALUES (?, ?, ?, ?)",
        (doc_id, clause_id, txt, created_at),
    )
    conn.commit()


def _process_message(msg: dict):
    task = msg.get("task") or {}
    task_id = task.get("task_id") or task.get("id")
    payload = task.get("payload") or {}

    if not task_id:
        LOG.error("Message missing task_id: %r", msg)
        return

    clauses = payload.get("clauses", []) or []
    doc_id = payload.get("document_uri") or payload.get("file_path") or None

    stored = 0
    try:
        for c in clauses:
            _store_clause(doc_id, c)
            stored += 1

        res = {"stored": stored, "task_id": str(task_id)}
        # store result in redis (1 hour)
        redis_cli.set(f"result:{task_id}", json.dumps(res, default=str), ex=3600)

        # reply back to origin
        origin = msg.get("from") or "coordinator"
        resp_msg = {
            "id": str(task_id),
            "from": "memory",
            "to": origin,
            "type": "RESULT",
            "result": res,
            "context": msg.get("context", {}),
            "meta": {"created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
        }
        redis_cli.lpush(f"queue:{origin}", json.dumps(resp_msg, default=str))
        LOG.info("Stored %d clauses for task %s", stored, task_id)

    except Exception:
        LOG.exception("Failed to store clauses for task %s", task_id)
        # push an ERROR message
        origin = msg.get("from") or "coordinator"
        err_msg = {
            "id": str(task_id) if task_id else "",
            "from": "memory",
            "to": origin,
            "type": "ERROR",
            "error": {"message": "failed to store clauses"},
            "context": msg.get("context", {}),
            "meta": {"created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
        }
        try:
            redis_cli.lpush(f"queue:{origin}", json.dumps(err_msg, default=str))
        except Exception:
            LOG.exception("Also failed to push ERROR message for task %s", task_id)


def worker(poll_queue: str = QUEUE, brpop_timeout: int = 5):
    LOG.info("Memory worker started, polling %s", poll_queue)
    while True:
        try:
            item = redis_cli.brpop(poll_queue, timeout=brpop_timeout)
            if not item:
                continue
            _, raw = item
            try:
                msg = json.loads(raw)
            except Exception:
                LOG.exception("Invalid JSON popped from %s: %r", poll_queue, raw)
                continue

            _process_message(msg)

        except Exception:
            LOG.exception("Unexpected error in memory worker loop")
            time.sleep(1)


if __name__ == "__main__":
    worker()
