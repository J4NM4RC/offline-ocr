"""Persistent, validated application settings stored as local JSON.

Nothing here touches the network. Settings live in a per-user folder (or next to the
executable in portable mode) and are written atomically.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

APP_NAME = "OfflineOCR"
SETTINGS_VERSION = 1
log = logging.getLogger(__name__)

PSM_MODES: dict[int, str] = {
    3: "Automatic page segmentation (default)",
    4: "Single column of text of variable sizes",
    6: "Single uniform block of text",
    7: "Single text line",
    8: "Single word",
    11: "Sparse text - find as much text as possible",
    13: "Raw line (no layout analysis)",
}
BINARIZE_MODES = ("none", "otsu", "adaptive")
UPSCALE_MODES = ("off", "auto", "2x", "3x")
THEMES = ("system", "light", "dark")

DEFAULT_SHORTCUTS: dict[str, str] = {
    "open_image": "Ctrl+O",
    "paste_image": "Ctrl+Shift+V",
    "run_again": "F5",
    "copy_all": "Ctrl+Shift+C",
    "save_txt": "Ctrl+S",
}
SHORTCUT_LABELS: dict[str, str] = {
    "open_image": "Open image",
    "paste_image": "Paste image from clipboard",
    "run_again": "Run OCR again",
    "copy_all": "Copy all text",
    "save_txt": "Save as TXT",
}


class SettingsError(Exception):
    """Raised when settings cannot be written."""


def _portable_dir() -> Path | None:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / "portable.flag").exists():
            return exe_dir / "data"
    return None


def data_dir() -> Path:
    """Folder for settings, history and logs.

    Order: $OFFLINE_OCR_HOME, portable mode (portable.flag next to the frozen exe),
    then the platform's per-user application-data folder.
    """
    override = os.environ.get("OFFLINE_OCR_HOME")
    if override:
        return Path(override)
    portable = _portable_dir()
    if portable:
        return portable
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "offline-ocr"


@dataclass
class Settings:
    # OCR
    language: str = "eng"
    psm: int = 3
    ocr_timeout: int = 120
    tesseract_path: str = ""
    tessdata_dir: str = ""
    # Preprocessing
    preprocess_enabled: bool = True
    grayscale: bool = True
    denoise: bool = False
    binarize: str = "none"
    sharpen: bool = False
    upscale: str = "auto"
    deskew: bool = False
    auto_orientation: bool = False
    auto_invert: bool = True
    # Output
    auto_copy: bool = True
    output_join_lines: bool = False
    output_collapse_blank_lines: bool = False
    output_strip_trailing_spaces: bool = True
    output_preserve_spacing: bool = False
    # Capture
    capture_hotkey: str = "Ctrl+Shift+O"
    global_hotkey_enabled: bool = True
    capture_hide_window: bool = True
    raise_after_capture: bool = True
    # UI
    theme: str = "system"
    shortcuts: dict = field(default_factory=lambda: dict(DEFAULT_SHORTCUTS))
    last_open_dir: str = ""
    last_save_dir: str = ""
    # History (off by default: nothing is stored unless the user opts in)
    history_enabled: bool = False
    history_limit: int = 500

    # ------------------------------------------------------------------
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Settings":
        """Build a Settings object, silently replacing invalid values with defaults."""
        base = cls()
        out = cls()
        for f in fields(cls):
            if f.name not in data or f.name == "shortcuts":
                continue
            default = getattr(base, f.name)
            value = data[f.name]
            if isinstance(default, bool):
                coerced = value if isinstance(value, bool) else default
            elif isinstance(default, int):
                coerced = value if isinstance(value, int) and not isinstance(value, bool) else default
            elif isinstance(default, str):
                coerced = value if isinstance(value, str) else default
            else:
                coerced = default
            setattr(out, f.name, coerced)
        shortcuts = dict(DEFAULT_SHORTCUTS)
        raw = data.get("shortcuts")
        if isinstance(raw, dict):
            for key in DEFAULT_SHORTCUTS:
                if isinstance(raw.get(key), str):
                    shortcuts[key] = raw[key]
        out.shortcuts = shortcuts
        return out.validated()

    def validated(self) -> "Settings":
        """Clamp every field into its legal range (returns self for chaining)."""
        base = Settings()
        if self.psm not in PSM_MODES:
            self.psm = base.psm
        self.ocr_timeout = min(max(int(self.ocr_timeout), 5), 3600)
        self.history_limit = min(max(int(self.history_limit), 10), 100_000)
        if self.binarize not in BINARIZE_MODES:
            self.binarize = base.binarize
        if self.upscale not in UPSCALE_MODES:
            self.upscale = base.upscale
        if self.theme not in THEMES:
            self.theme = base.theme
        codes = [c for c in self.language.replace(" ", "").split("+") if c.replace("_", "").isalnum()]
        self.language = "+".join(codes) if codes else base.language
        if not self.capture_hotkey.strip():
            self.capture_hotkey = base.capture_hotkey
        return self

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["version"] = SETTINGS_VERSION
        return d

    def copy(self) -> "Settings":
        return Settings.from_dict(self.to_dict())


class SettingsManager:
    """Loads and saves Settings. Never raises on load; raises SettingsError on save."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else data_dir() / "settings.json"
        self.settings = Settings()
        self.load_warning: str = ""

    def load(self) -> Settings:
        self.load_warning = ""
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            self.settings = Settings()
            return self.settings
        except OSError as exc:
            self.load_warning = f"Could not read settings ({exc.strerror or exc}); using defaults."
            self.settings = Settings()
            return self.settings
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("top-level value is not an object")
        except (ValueError, json.JSONDecodeError):
            backup = self.path.with_suffix(".json.corrupt")
            try:
                os.replace(self.path, backup)
                where = f" A copy was kept as {backup.name}."
            except OSError:
                where = ""
            self.load_warning = "The settings file was damaged, so defaults were restored." + where
            self.settings = Settings()
            return self.settings
        self.settings = Settings.from_dict(data)
        return self.settings

    def save(self, settings: Settings | None = None) -> None:
        if settings is not None:
            self.settings = settings.validated()
        payload = json.dumps(self.settings.to_dict(), indent=2, ensure_ascii=False)
        tmp_name = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix="settings-", suffix=".tmp", dir=self.path.parent)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp_name, self.path)
        except OSError as exc:
            if tmp_name:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
            raise SettingsError(
                f"Settings could not be saved to {self.path}: {exc.strerror or exc}"
            ) from exc
