"""Offline OCR - entry point."""
from __future__ import annotations

import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler

from ocr.engine import TesseractEngine, cleanup_stale_temp_dirs
from settings.config import SettingsManager, data_dir


def _setup_logging() -> None:
    """Log technical errors locally. Recognized text and image names are never logged."""
    try:
        data_dir().mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(data_dir() / "offline-ocr.log", maxBytes=256_000, backupCount=1, encoding="utf-8")
        logging.basicConfig(level=logging.INFO, handlers=[handler],
                            format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    except OSError:
        logging.basicConfig(level=logging.WARNING)


def _report_engine(manager: SettingsManager) -> int:
    engine = TesseractEngine.from_settings(manager.settings)
    print(f"Settings file : {manager.path}")
    print(f"Tesseract     : {engine.exe or 'NOT FOUND'}")
    if engine.available:
        print(f"Version       : {engine.version()}")
        print(f"tessdata      : {engine.tessdata or 'Tesseract default'}")
        print(f"Languages     : {', '.join(engine.installed_languages()) or 'none'}")
    return 0 if engine.available else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="offline-ocr", description="Offline OCR desktop application")
    parser.add_argument("image", nargs="?", help="optional image to open on start-up")
    parser.add_argument("--check", action="store_true", help="print OCR engine status and exit")
    args = parser.parse_args(argv)

    _setup_logging()
    manager = SettingsManager()
    manager.load()
    if args.check:
        return _report_engine(manager)
    cleanup_stale_temp_dirs()

    from PySide6.QtWidgets import QApplication
    from ui.main_window import MainWindow

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Offline OCR")
    app.setQuitOnLastWindowClosed(False)   # the window is hidden during screen capture; quit explicitly on close
    window = MainWindow(manager)
    window.show()
    if args.image:
        window.open_path(args.image)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
