"""Local Tesseract integration via subprocess (no network, no pytesseract dependency).

Why subprocess instead of pytesseract: we need to hide the console window on Windows,
cancel a running job, pass --tessdata-dir reliably, and get text + confidence in one pass.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from ocr.errors import (LanguageDataMissingError, OcrCancelled, OcrError, OcrTimeoutError,
                        TesseractNotFoundError)

TEMP_PREFIX = "offline_ocr_"
IS_WINDOWS = sys.platform.startswith("win")
EXE_NAME = "tesseract.exe" if IS_WINDOWS else "tesseract"
PROJECT_ROOT = Path(__file__).resolve().parents[1]

_LANG_ERROR_MARKERS = (
    "Error opening data file", "Failed loading language", "Could not initialize tesseract",
    "Please make sure the TESSDATA_PREFIX",
)


# ----------------------------------------------------------------- discovery
def _bundle_root() -> Path | None:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return None


def _bundled_dirs() -> list[Path]:
    """Folders that may contain a Tesseract copy shipped with the app."""
    dirs: list[Path] = []
    root = _bundle_root()
    if root:
        dirs.append(root / "tesseract")
        dirs.append(Path(sys.executable).resolve().parent / "tesseract")
    dirs.append(PROJECT_ROOT / "vendor" / "tesseract")
    return dirs


def locate_tesseract(configured: str = "") -> Path | None:
    """Find the tesseract executable. Order: user setting, bundled copy, PATH, usual install dirs."""
    candidates: list[Path] = []
    if configured:
        p = Path(configured)
        candidates.append(p / EXE_NAME if p.is_dir() else p)
    candidates += [d / EXE_NAME for d in _bundled_dirs()]
    on_path = shutil.which("tesseract")
    if on_path:
        candidates.append(Path(on_path))
    if IS_WINDOWS:
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                candidates.append(Path(base) / "Tesseract-OCR" / EXE_NAME)
                candidates.append(Path(base) / "Programs" / "Tesseract-OCR" / EXE_NAME)
    else:
        candidates += [Path("/opt/homebrew/bin/tesseract"), Path("/usr/local/bin/tesseract"),
                       Path("/usr/bin/tesseract")]
    for c in candidates:
        try:
            if c.is_file():
                return c
        except OSError:
            continue
    return None


def _has_traineddata(d: Path) -> bool:
    try:
        return d.is_dir() and any(d.glob("*.traineddata"))
    except OSError:
        return False


def locate_tessdata(exe: Path | None, configured: str = "") -> Path | None:
    """Find the folder containing *.traineddata files, or None to let Tesseract use its default."""
    candidates: list[Path] = []
    if configured:
        candidates.append(Path(configured))
    if exe:
        candidates.append(exe.parent / "tessdata")
    prefix = os.environ.get("TESSDATA_PREFIX")
    if prefix:
        candidates += [Path(prefix), Path(prefix) / "tessdata"]
    if not IS_WINDOWS:
        for base in (Path("/usr/share/tesseract-ocr"), Path("/usr/share"), Path("/usr/local/share"),
                     Path("/opt/homebrew/share")):
            candidates.append(base / "tessdata")
            try:
                candidates += sorted(base.glob("tesseract-ocr/*/tessdata"), reverse=True) if base.name == "share" else \
                              sorted(base.glob("*/tessdata"), reverse=True)
            except OSError:
                pass
    for c in candidates:
        if _has_traineddata(c):
            return c
    return None


def cleanup_stale_temp_dirs(max_age_seconds: int = 3600) -> int:
    """Remove leftover temp folders from a previous crash. Returns how many were deleted."""
    removed = 0
    root = Path(tempfile.gettempdir())
    cutoff = time.time() - max_age_seconds
    try:
        for p in root.glob(TEMP_PREFIX + "*"):
            try:
                if p.is_dir() and p.stat().st_mtime < cutoff:
                    shutil.rmtree(p, ignore_errors=True)
                    removed += 1
            except OSError:
                continue
    except OSError:
        pass
    return removed


# ----------------------------------------------------------------- parsing
def parse_tsv_confidence(tsv: str) -> float | None:
    """Mean word confidence (0-100) from Tesseract TSV output, or None if there are no words."""
    values: list[float] = []
    for line in tsv.splitlines()[1:]:
        cols = line.split("\t", 11)
        if len(cols) < 12 or cols[0] != "5" or not cols[11].strip():
            continue
        try:
            conf = float(cols[10])
        except ValueError:
            continue
        if conf >= 0:
            values.append(conf)
    return sum(values) / len(values) if values else None


@dataclass
class RecognitionResult:
    text: str
    confidence: float | None


# ----------------------------------------------------------------- engine
class TesseractEngine:
    def __init__(self, exe: Path | None, tessdata: Path | None = None):
        self.exe = Path(exe) if exe else None
        self.tessdata = Path(tessdata) if tessdata else None
        self._version: str | None = None
        self._langs: list[str] | None = None

    @classmethod
    def from_settings(cls, settings) -> "TesseractEngine":
        exe = locate_tesseract(settings.tesseract_path)
        return cls(exe, locate_tessdata(exe, settings.tessdata_dir))

    @property
    def available(self) -> bool:
        return self.exe is not None and self.exe.is_file()

    # -- process helper
    def _env(self) -> dict[str, str]:
        env = dict(os.environ)
        if self.tessdata:
            env["TESSDATA_PREFIX"] = str(self.tessdata)
        return env

    def _run(self, args: list[str], cwd: str | None = None, timeout: float = 120,
             cancel: threading.Event | None = None) -> tuple[int, str, str]:
        if not self.available:
            raise TesseractNotFoundError()
        kwargs: dict = {}
        if IS_WINDOWS:
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            proc = subprocess.Popen([str(self.exe), *args], cwd=cwd, env=self._env(),
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, **kwargs)
        except FileNotFoundError as exc:
            raise TesseractNotFoundError(str(exc)) from exc
        except OSError as exc:
            raise OcrError(f"Tesseract could not be started: {exc.strerror or exc}") from exc
        deadline = time.monotonic() + timeout
        while True:
            try:
                out, err = proc.communicate(timeout=0.1)
                break
            except subprocess.TimeoutExpired:
                if cancel is not None and cancel.is_set():
                    proc.kill()
                    proc.communicate()
                    raise OcrCancelled()
                if time.monotonic() > deadline:
                    proc.kill()
                    proc.communicate()
                    raise OcrTimeoutError(int(timeout))
        return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")

    # -- information
    def version(self) -> str:
        if self._version is None:
            try:
                rc, out, err = self._run(["--version"], timeout=20)
                first = (out or err).strip().splitlines()
                self._version = first[0].strip() if first else "unknown"
            except OcrError:
                self._version = "unknown"
        return self._version

    def installed_languages(self, refresh: bool = False) -> list[str]:
        """All installed traineddata names (includes 'osd', which is not a real language)."""
        if self._langs is not None and not refresh:
            return self._langs
        langs: list[str] = []
        if self.tessdata and self.tessdata.is_dir():
            langs = sorted(p.stem for p in self.tessdata.glob("*.traineddata"))
        elif self.available:
            try:
                args = ["--list-langs"]
                rc, out, err = self._run(args, timeout=20)
                lines = [ln.strip() for ln in (out + "\n" + err).splitlines()]
                langs = sorted({ln for ln in lines if ln and re.fullmatch(r"[A-Za-z0-9_]+", ln)
                                and not ln.startswith("List")})
            except OcrError:
                langs = []
        self._langs = langs
        return langs

    def selectable_languages(self) -> list[str]:
        return [l for l in self.installed_languages() if l != "osd"]

    def missing_languages(self, lang: str) -> list[str]:
        wanted = [l for l in lang.split("+") if l]
        installed = set(self.installed_languages())
        if not installed:        # could not enumerate; let Tesseract report problems itself
            return []
        return [l for l in wanted if l not in installed]

    # -- recognition
    def recognize(self, image: Image.Image, lang: str = "eng", psm: int = 3, timeout: int = 120,
                  preserve_spacing: bool = False, cancel: threading.Event | None = None) -> RecognitionResult:
        if not self.available:
            raise TesseractNotFoundError()
        missing = self.missing_languages(lang)
        if missing:
            raise LanguageDataMissingError(missing, str(self.tessdata) if self.tessdata else None)
        if image.mode not in ("L", "RGB"):
            image = image.convert("RGB")
        with tempfile.TemporaryDirectory(prefix=TEMP_PREFIX) as tmp:
            try:
                image.save(Path(tmp) / "input.png", format="PNG", dpi=(300, 300))
            except OSError as exc:
                raise OcrError(f"A temporary file could not be written: {exc.strerror or exc}") from exc
            # relative names + cwd keep Tesseract away from non-ASCII Windows paths
            args = ["input.png", "out", "-l", lang, "--psm", str(psm),
                    "-c", "tessedit_create_txt=1", "-c", "tessedit_create_tsv=1"]
            if preserve_spacing:
                args += ["-c", "preserve_interword_spaces=1"]
            if self.tessdata:
                args += ["--tessdata-dir", str(self.tessdata)]
            rc, _out, err = self._run(args, cwd=tmp, timeout=timeout, cancel=cancel)
            if rc != 0 or any(m in err for m in _LANG_ERROR_MARKERS):
                if any(m in err for m in _LANG_ERROR_MARKERS):
                    raise LanguageDataMissingError(
                        self.missing_languages(lang) or lang.split("+"),
                        str(self.tessdata) if self.tessdata else None)
                tail = " ".join(err.strip().splitlines()[-2:])
                raise OcrError(f"Tesseract failed (exit code {rc}). {tail}".strip())
            txt = Path(tmp, "out.txt")
            tsv = Path(tmp, "out.tsv")
            text = txt.read_text(encoding="utf-8", errors="replace") if txt.exists() else ""
            conf = parse_tsv_confidence(tsv.read_text(encoding="utf-8", errors="replace")) if tsv.exists() else None
        return RecognitionResult(text=text, confidence=conf)

    def detect_orientation(self, image: Image.Image, cancel: threading.Event | None = None,
                           min_confidence: float = 2.0) -> int | None:
        """Clockwise rotation (0/90/180/270) needed to make text upright, or None if unknown.

        Needs osd.traineddata; returns None when it is missing or the page has too little text.
        """
        if not self.available or "osd" not in self.installed_languages():
            return None
        if image.mode not in ("L", "RGB"):
            image = image.convert("RGB")
        with tempfile.TemporaryDirectory(prefix=TEMP_PREFIX) as tmp:
            image.save(Path(tmp) / "input.png", format="PNG", dpi=(300, 300))
            args = ["input.png", "stdout", "--psm", "0"]
            if self.tessdata:
                args += ["--tessdata-dir", str(self.tessdata)]
            try:
                rc, out, _err = self._run(args, cwd=tmp, timeout=60, cancel=cancel)
            except OcrTimeoutError:
                return None
        if rc != 0:
            return None
        rot = re.search(r"Rotate:\s*(\d+)", out)
        conf = re.search(r"Orientation confidence:\s*([\d.]+)", out)
        if not rot:
            return None
        if conf and float(conf.group(1)) < min_confidence:
            return None
        return int(rot.group(1)) % 360
