import os
import uuid
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Any, Callable, Optional


class DistributedTaskQueue:
    """Async background worker queue for Deep Analysis & governance jobs.

    Uses ThreadPoolExecutor locally and tracks job metadata (extensible to Redis/Celery).
    """

    def __init__(self, max_workers: int = 4) -> None:
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        self.jobs: Dict[str, Dict[str, Any]] = {}
        self.redis_configured = bool(os.environ.get("REDIS_URL"))

    def submit(self, job_type: str, fn: Callable, *args, **kwargs) -> Dict[str, Any]:
        job_id = str(uuid.uuid4())[:12]
        self.jobs[job_id] = {
            "job_id": job_id,
            "job_type": job_type,
            "status": "queued",
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "result": None,
            "error": None,
        }

        def _runner():
            self.jobs[job_id]["status"] = "running"
            try:
                res = fn(*args, **kwargs)
                self.jobs[job_id]["result"] = res
                self.jobs[job_id]["status"] = "completed"
            except Exception as e:
                self.jobs[job_id]["error"] = str(e)
                self.jobs[job_id]["status"] = "failed"

        self.executor.submit(_runner)
        return self.jobs[job_id]

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        return self.jobs.get(job_id)

    def get_queue_stats(self) -> Dict[str, Any]:
        return {
            "backend": "redis_worker" if self.redis_configured else "threadpool",
            "total_jobs": len(self.jobs),
            "running": sum(1 for j in self.jobs.values() if j["status"] == "running"),
            "completed": sum(1 for j in self.jobs.values() if j["status"] == "completed"),
        }
