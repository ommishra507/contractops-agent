# backend/app/agents/loop_agent.py
import time
import json
from app.db import get_conn

# Simplified loop agent for demo:
# Scans jobs table for jobs with status='in_review' and prints reminders
def run_once():
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT job_id, status FROM jobs WHERE status='in_review'")
    rows = c.fetchall()

    for r in rows:
        print(f"Reminder: job {r['job_id']} is in_review")


def worker(poll_interval: int = 10):
    print(f"Loop agent started — checking every {poll_interval} seconds")
    while True:
        run_once()
        time.sleep(poll_interval)


if __name__ == "__main__":
    worker()
