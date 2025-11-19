# backend/app/tools/mcp.py
"""
Minimal MCP (sandbox) wrapper: run a validator function in a separate process
with a timeout guard.

Notes:
- The `func` argument must be picklable (i.e., top-level function) on platforms
  where multiprocessing spawns new processes (Windows / spawn).
- Results (and exceptions) are passed back via a multiprocessing.Queue and must
  be picklable as well.
- For heavy production use consider ProcessPoolExecutor or an external worker.
"""

import multiprocessing
import traceback


def _run_validator(func, payload, out_q):
    """Target run inside the child process. Return (ok_flag, result_or_error)."""
    try:
        res = func(payload)
        out_q.put((True, res))
    except Exception:
        tb = traceback.format_exc()
        out_q.put((False, tb))


def run_validator(func, payload, timeout: float = 5.0):
    """
    Run `func(payload)` in a separate process and wait up to `timeout` seconds.

    Returns a dict:
      {"status": "ok", "result": ...}
      {"status": "error", "detail": "..."}  # error from validator or no output
      {"status": "timeout"}                  # killed due to timeout
    """
    out_q = multiprocessing.Queue()
    p = multiprocessing.Process(target=_run_validator, args=(func, payload, out_q))
    p.start()
    p.join(timeout)

    # If the child is still alive after timeout, terminate it
    if p.is_alive():
        try:
            p.terminate()
            p.join(1)  # give it a moment to clean up
        except Exception:
            pass
        return {"status": "timeout"}

    # Try to read the queue - if nothing was put, return an error
    try:
        ok, data = out_q.get_nowait()
    except Exception:
        return {"status": "error", "detail": "no output from validator"}

    if ok:
        return {"status": "ok", "result": data}
    else:
        return {"status": "error", "detail": data}
