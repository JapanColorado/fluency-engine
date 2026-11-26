"""Background jobs (LLM generation) with their own App instance and DB connection."""

from __future__ import annotations

import json
import threading
import traceback
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from ..db import iso


class JobRunner:
    def __init__(self, app_factory: Callable, on_done: Callable[[], None] | None = None) -> None:
        self._factory = app_factory
        self._on_done = on_done
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="fe-job")
        self._lock = threading.Lock()
        self._worker_app = None

    def _app(self):
        if self._worker_app is None:
            self._worker_app = self._factory()
        else:
            self._worker_app.model.reload()
        return self._worker_app

    def submit(self, conn, kind: str, fn: Callable, **kwargs) -> str:
        job_id = uuid.uuid4().hex[:12]
        with self._lock:
            conn.execute("INSERT INTO job(id, kind, status, progress, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                         (job_id, kind, "queued", "", iso(), iso()))
            conn.commit()
        self._pool.submit(self._run, job_id, fn, kwargs)
        return job_id

    def _run(self, job_id: str, fn: Callable, kwargs: dict) -> None:
        app = self._app()
        log: list[str] = []

        def progress(msg: str) -> None:
            log.append(str(msg))
            app.conn.execute("UPDATE job SET status='running', progress=?, updated_at=? WHERE id=?",
                             ("\n".join(log[-30:]), iso(), job_id))
            app.conn.commit()

        progress("started")
        try:
            result = fn(app, progress=progress, **kwargs)
            app.conn.execute("UPDATE job SET status='done', result_json=?, updated_at=? WHERE id=?",
                             (json.dumps(result, ensure_ascii=False, default=str), iso(), job_id))
        except Exception as e:  # report any failure to the client
            app.conn.execute("UPDATE job SET status='failed', error=?, updated_at=? WHERE id=?",
                             (f"{e}\n{traceback.format_exc()[-2000:]}", iso(), job_id))
        app.conn.commit()
        if self._on_done:
            self._on_done()
