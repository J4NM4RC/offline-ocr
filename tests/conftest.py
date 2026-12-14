import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Every test gets its own settings/history folder; the real user profile is never touched."""
    home = tmp_path / "ocr-home"
    monkeypatch.setenv("OFFLINE_OCR_HOME", str(home))
    return home


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


@pytest.fixture(scope="session")
def engine():
    from ocr.engine import TesseractEngine
    from settings.config import Settings
    eng = TesseractEngine.from_settings(Settings())
    if not eng.available:
        pytest.skip("Tesseract is not installed on this machine")
    return eng
