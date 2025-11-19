# backend/app/db.py
from pathlib import Path
import sqlite3

BASE_DIR = Path(__file__).resolve().parents[2]  # project root
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "contractops.db"

def get_conn():
    # single connection used across threads (check_same_thread=False).
    # For production consider a connection-per-thread or a small pool.
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

_conn = get_conn()

def init_db():
    c = _conn.cursor()
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS jobs (
            job_id TEXT PRIMARY KEY,
            file_path TEXT,
            status TEXT,
            session_id TEXT,
            result TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS job_checkpoints (
            job_id TEXT PRIMARY KEY,
            checkpoint TEXT,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    _conn.commit()

# initialize DB on import
init_db()

def create_job_record(job_id, file_path, session_id=None):
    c = _conn.cursor()
    c.execute(
        "INSERT INTO jobs(job_id, file_path, status, session_id) VALUES (?, ?, ?, ?)",
        (job_id, file_path, "pending", session_id),
    )
    _conn.commit()

def update_job(job_id, **kwargs):
    """
    Update columns for a job. Example: update_job(job_id, status='running', result='ok')
    """
    if not kwargs:
        return

    c = _conn.cursor()
    cols = []
    vals = []
    for k, v in kwargs.items():
        cols.append(f"{k}=?")
        vals.append(v)
    vals.append(job_id)
    sql = f"UPDATE jobs SET {', '.join(cols)} WHERE job_id=?"
    c.execute(sql, vals)
    _conn.commit()

def get_job(job_id):
    c = _conn.cursor()
    c.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,))
    row = c.fetchone()
    return dict(row) if row else None

def save_checkpoint(job_id, checkpoint_json):
    c = _conn.cursor()
    # use REPLACE so we create or update the checkpoint row
    c.execute(
        "REPLACE INTO job_checkpoints(job_id, checkpoint, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)",
        (job_id, checkpoint_json),
    )
    _conn.commit()

def get_checkpoint(job_id):
    c = _conn.cursor()
    c.execute("SELECT checkpoint FROM job_checkpoints WHERE job_id=?", (job_id,))
    row = c.fetchone()
    return row["checkpoint"] if row else None
