"""Plain-text file operations with friendly errors and atomic writes."""
from __future__ import annotations

import os
import re
import tempfile
from datetime import datetime
from pathlib import Path


class FileOperationError(Exception):
    """Message is safe to show to the user."""


def suggest_filename(source_label: str = "") -> str:
    stem = Path(source_label).stem if source_label and "." in source_label else source_label
    stem = re.sub(r"[^\w\- ]+", "", stem or "").strip().replace(" ", "_")
    if not stem:
        stem = "ocr_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    return stem + ".txt"


def save_text(path: str | Path, text: str, encoding: str = "utf-8") -> Path:
    p = Path(path)
    if p.suffix.lower() != ".txt":
        p = p.with_name(p.name + ".txt") if not p.suffix else p.with_suffix(".txt")
    tmp_name = None
    try:
        if not p.parent.is_dir():
            raise FileOperationError(f"The folder '{p.parent}' does not exist.")
        fd, tmp_name = tempfile.mkstemp(prefix=".ocr-save-", suffix=".tmp", dir=p.parent)
        with os.fdopen(fd, "w", encoding=encoding, newline=None) as fh:
            fh.write(text)
        os.replace(tmp_name, p)
        tmp_name = None
        return p
    except PermissionError as exc:
        raise FileOperationError(f"Permission denied: cannot write to '{p.parent}'. Choose another folder.") from exc
    except OSError as exc:
        raise FileOperationError(f"The file could not be saved: {exc.strerror or exc}") from exc
    finally:
        if tmp_name:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def load_text(path: str | Path, encoding: str = "utf-8") -> str:
    p = Path(path)
    try:
        return p.read_text(encoding=encoding)
    except FileNotFoundError as exc:
        raise FileOperationError(f"'{p.name}' does not exist.") from exc
    except PermissionError as exc:
        raise FileOperationError(f"Permission denied while reading '{p.name}'.") from exc
    except UnicodeDecodeError as exc:
        raise FileOperationError(f"'{p.name}' is not a valid {encoding} text file.") from exc
    except OSError as exc:
        raise FileOperationError(f"'{p.name}' could not be read: {exc.strerror or exc}") from exc
