# backend/app/main.py
from pathlib import Path
from fastapi import FastAPI, UploadFile, BackgroundTasks, HTTPException, File, Request
from fastapi.responses import JSONResponse
import uuid
import os

from app.coordinator import start_job, create_job, get_job_status

# storage directory: project_root/storage
STORAGE_DIR = Path(__file__).resolve().parents[2] / "storage"
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="ContractOps API")


@app.post("/upload", status_code=201)
async def upload(
    request: Request,
    file: UploadFile = File(...),
    background_tasks: BackgroundTasks = BackgroundTasks(),
):
    # basic validation
    if not file.filename or not file.filename.lower().endswith((".pdf", ".txt", ".docx")):
        raise HTTPException(status_code=400, detail="Unsupported file type")

    job_id = str(uuid.uuid4())
    safe_name = os.path.basename(file.filename)  # prevents path traversal
    dest_path = STORAGE_DIR / f"{job_id}_{safe_name}"

    # stream-write to disk (avoids reading whole file into memory)
    try:
        with dest_path.open("wb") as out_f:
            while True:
                chunk = await file.read(1024 * 1024)  # 1 MiB chunks
                if not chunk:
                    break
                out_f.write(chunk)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {exc}")

    # register job and start background processing
    create_job(job_id=job_id, file_path=str(dest_path))
    background_tasks.add_task(start_job, job_id)

    status_url = request.url_for("status", job_id=job_id)
    return JSONResponse({"job_id": job_id, "status_url": status_url})


@app.get("/status/{job_id}", name="status")
def status(job_id: str):
    result = get_job_status(job_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return JSONResponse(result)
