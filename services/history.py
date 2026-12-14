"""Optional local OCR history kept in ONE plain-text file (text only - never images).

File format (human readable, newest entry last):

    === ENTRY 7 | 2026-10-10T14:30:00+08:00 | eng | a.png | 91.5 ===
    ...recognized text, any number of lines...

Every entry starts with a header line. Lines inside the text that could be mistaken for a
header (or that start with a backslash) get a leading backslash on disk and lose it on read.
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

_HEADER_START = "=== ENTRY "
_HEADER_END = " ==="


class HistoryError(Exception):
    """Message is safe to show to the user."""


@dataclass
class HistoryEntry:
    id: int
    created_at: str
    text: str
    language: str
    source: str
    confidence: float | None

    @property
    def when(self) -> str:
        try:
            return datetime.fromisoformat(self.created_at).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return self.created_at


def _clean_field(value: str) -> str:
    """Header fields are separated by ' | ' on one line, so keep them single-line."""
    return " ".join(str(value).replace("|", "/").split())


def _escape(text: str) -> str:
    out = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.startswith(_HEADER_START) or line.startswith("\\"):
            line = "\\" + line
        out.append(line)
    return "\n".join(out)


def _unescape(text: str) -> str:
    return "\n".join(l[1:] if l.startswith("\\") else l for l in text.split("\n"))


def _parse_header(line: str) -> tuple[int, str, str, str, float | None] | None:
    if not (line.startswith(_HEADER_START) and line.endswith(_HEADER_END)):
        return None
    parts = [p.strip() for p in line[len(_HEADER_START):-len(_HEADER_END)].split(" | ")]
    if len(parts) != 5:
        return None
    try:
        entry_id = int(parts[0])
    except ValueError:
        return None
    try:
        conf = float(parts[4]) if parts[4] else None
    except ValueError:
        conf = None
    return entry_id, parts[1], parts[2], parts[3], conf


class HistoryStore:
    """All history lives in a single .txt file (self.path)."""

    def __init__(self, path: Path):
        self.path = Path(path)

    # ------------------------------------------------------------ file I/O
    def _read_all(self) -> list[HistoryEntry]:
        """Entries in file order (oldest first)."""
        if not self.path.exists():
            return []
        try:
            raw = self.path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise HistoryError(f"The history file could not be opened: {exc}") from exc
        entries: list[HistoryEntry] = []
        header = None
        body: list[str] = []

        def flush():
            if header is not None:
                text = _unescape("\n".join(body)).strip("\n")
                entries.append(HistoryEntry(header[0], header[1], text, header[2], header[3], header[4]))

        for line in raw.replace("\r\n", "\n").split("\n"):
            parsed = _parse_header(line)
            if parsed:
                flush()
                header, body = parsed, []
            elif header is not None:
                body.append(line)
        flush()
        return entries

    def _write_all(self, entries: list[HistoryEntry]) -> None:
        if not entries:
            self.clear()
            return
        chunks = []
        for e in entries:
            conf = "" if e.confidence is None else f"{e.confidence:.1f}"
            chunks.append(f"{_HEADER_START}{e.id} | {_clean_field(e.created_at)} | {_clean_field(e.language)} | "
                          f"{_clean_field(e.source)} | {conf}{_HEADER_END}\n{_escape(e.text)}\n")
        data = "\n".join(chunks)
        tmp_name = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # Write to a temp file in the same folder, then swap it in, so a crash never corrupts history.
            fd, tmp_name = tempfile.mkstemp(dir=self.path.parent, prefix=".history-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(data)
            os.replace(tmp_name, self.path)
            tmp_name = None
        except OSError as exc:
            raise HistoryError(f"History operation failed: {exc}") from exc
        finally:
            if tmp_name:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass

    # ------------------------------------------------------------ public API
    def add(self, text: str, language: str, source: str = "", confidence: float | None = None,
            limit: int = 500) -> int:
        stamp = datetime.now().astimezone().isoformat(timespec="seconds")
        entries = self._read_all()
        new_id = (max((e.id for e in entries), default=0)) + 1
        entries.append(HistoryEntry(new_id, stamp, text, language, source, confidence))
        self._write_all(entries[-max(1, limit):])
        return new_id

    def list(self, search: str = "", limit: int = 1000) -> list[HistoryEntry]:
        entries = list(reversed(self._read_all()))          # newest first
        if search:
            needle = search.lower()
            entries = [e for e in entries if needle in e.text.lower()]
        return entries[:limit]

    def get(self, entry_id: int) -> HistoryEntry | None:
        return next((e for e in self._read_all() if e.id == entry_id), None)

    def delete(self, entry_id: int) -> None:
        entries = self._read_all()
        kept = [e for e in entries if e.id != entry_id]
        if len(kept) != len(entries):
            self._write_all(kept)

    def clear(self) -> None:
        try:
            self.path.unlink(missing_ok=True)
        except OSError as exc:
            raise HistoryError(f"History operation failed: {exc}") from exc

    def count(self) -> int:
        return len(self._read_all())