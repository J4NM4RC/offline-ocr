"""Clipboard access that reports failure instead of raising."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ClipboardResult:
    ok: bool
    error: str = ""


class ClipboardService:
    """`backend` must offer setText()/text(); defaults to the Qt system clipboard."""

    def __init__(self, backend=None):
        self._backend = backend

    def _clipboard(self):
        if self._backend is not None:
            return self._backend
        from PySide6.QtGui import QGuiApplication
        return QGuiApplication.clipboard()

    def copy_text(self, text: str) -> ClipboardResult:
        if not text:
            return ClipboardResult(False, "There is no text to copy.")
        try:
            cb = self._clipboard()
            if cb is None:
                return ClipboardResult(False, "The system clipboard is not available.")
            cb.setText(text)
            return ClipboardResult(True)
        except Exception as exc:  # clipboard access can fail in many platform-specific ways
            return ClipboardResult(False, f"The clipboard could not be accessed: {exc}")

    def read_text(self) -> str:
        try:
            cb = self._clipboard()
            return cb.text() if cb is not None else ""
        except Exception:
            return ""
