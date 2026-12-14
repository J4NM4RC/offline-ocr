"""Background job runner so loading and OCR never block the interface."""
from __future__ import annotations

import threading
from typing import Callable

from PySide6.QtCore import QThread, Signal

from ocr.errors import OcrCancelled


class JobContext:
    def __init__(self, worker: "Worker"):
        self._worker = worker
        self.cancel = worker.cancel_event

    def stage(self, message: str) -> None:
        self._worker.stage_changed.emit(self._worker.job_id, message)

    def preview(self, obj) -> None:
        self._worker.preview_ready.emit(self._worker.job_id, obj)


class Worker(QThread):
    """Runs fn(ctx) off the GUI thread. Every signal carries the job id so stale results can be ignored."""
    stage_changed = Signal(int, str)
    preview_ready = Signal(int, object)
    succeeded = Signal(int, object)
    failed = Signal(int, str, str)
    aborted = Signal(int)

    def __init__(self, job_id: int, fn: Callable[[JobContext], object], parent=None):
        super().__init__(parent)
        self.job_id = job_id
        self._fn = fn
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        try:
            result = self._fn(JobContext(self))
        except OcrCancelled:
            self.aborted.emit(self.job_id)
            return
        except Exception as exc:     # every failure is reported to the UI, never swallowed
            message = str(exc) or type(exc).__name__
            self.failed.emit(self.job_id, message, type(exc).__name__)
            return
        if self.cancel_event.is_set():
            self.aborted.emit(self.job_id)
        else:
            self.succeeded.emit(self.job_id, result)
