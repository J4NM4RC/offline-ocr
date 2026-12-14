import threading
from pathlib import Path

import pytest
from PIL import Image

from ocr.engine import TesseractEngine, cleanup_stale_temp_dirs, locate_tesseract, parse_tsv_confidence
from ocr.errors import LanguageDataMissingError, OcrCancelled, TesseractNotFoundError
from ocr.service import OcrRequest, run_ocr
from image_processing.preprocess import PreprocessOptions
from tests.helpers import PARAGRAPH, make_text_image


def words(text: str) -> list[str]:
    return [w.strip(".,").lower() for w in text.split()]


def test_ocr_reads_printed_text(engine):
    img = make_text_image(["Hello Offline OCR World", "The quick brown fox jumps"], font_size=40)
    result = run_ocr(engine, OcrRequest(img))
    got = words(result.text)
    for expected in ("hello", "offline", "ocr", "world", "quick", "brown", "fox"):
        assert expected in got, result.text
    assert result.confidence and result.confidence > 60


def test_ocr_keeps_lines_separate(engine):
    img = make_text_image(["First line here", "Second line there", "Third line again"], font_size=40)
    lines = [l for l in run_ocr(engine, OcrRequest(img)).text.splitlines() if l.strip()]
    assert len(lines) == 3
    assert lines[0].lower().startswith("first") and lines[2].lower().startswith("third")


def test_ocr_with_every_preprocessing_option(engine):
    img = make_text_image(PARAGRAPH, size=(1000, 560), font_size=30).rotate(2, fillcolor="white", resample=Image.BICUBIC)
    opts = PreprocessOptions(grayscale=True, denoise=True, binarize="adaptive", sharpen=True, upscale="2x", deskew=True)
    result = run_ocr(engine, OcrRequest(img, preprocess=opts))
    assert "offline" in words(result.text) and "privacy" in words(result.text)


def test_ocr_without_preprocessing(engine):
    img = make_text_image(["Original image path works"], font_size=40)
    result = run_ocr(engine, OcrRequest(img, preprocess=PreprocessOptions(enabled=False)))
    assert "original" in words(result.text)
    assert result.processed_image.size == img.size


def test_dark_mode_screenshot_is_readable(engine):
    img = make_text_image(["Dark theme screenshot text"], font_size=40, fg="white", bg="#202124")
    assert "screenshot" in words(run_ocr(engine, OcrRequest(img)).text)


def test_blank_image_reports_no_text(engine):
    result = run_ocr(engine, OcrRequest(Image.new("RGB", (400, 200), "white")))
    assert result.text == "" and any("No text" in w for w in result.warnings)


def test_manual_rotation_is_applied(engine):
    img = make_text_image(["Rotated text sample here"], font_size=40).rotate(90, expand=True, fillcolor="white")
    # image is rotated 90 deg counter-clockwise; rotating 90 deg clockwise restores it
    result = run_ocr(engine, OcrRequest(img, preprocess=PreprocessOptions(rotation=90)))
    assert "rotated" in words(result.text)


def test_auto_orientation_detects_upside_down_page(engine):
    if "osd" not in engine.installed_languages():
        pytest.skip("osd.traineddata is not installed")
    page = make_text_image(PARAGRAPH, size=(1000, 560), font_size=30)
    flipped = page.rotate(180)
    angle = engine.detect_orientation(flipped)
    if angle is None:
        pytest.skip("OSD could not decide on this Tesseract build")
    assert angle == 180
    result = run_ocr(engine, OcrRequest(flipped, auto_orientation=True))
    assert "offline" in words(result.text)


def test_missing_language_raises_helpful_error(engine):
    with pytest.raises(LanguageDataMissingError) as info:
        run_ocr(engine, OcrRequest(Image.new("RGB", (50, 50), "white"), language="zzz"))
    assert "zzz.traineddata" in str(info.value)


def test_cancel_before_start(engine):
    cancel = threading.Event()
    cancel.set()
    img = make_text_image(["cancel me"], font_size=40)
    with pytest.raises(OcrCancelled):
        run_ocr(engine, OcrRequest(img, auto_orientation=False), cancel=cancel)


def test_temp_files_are_removed(engine):
    import tempfile
    before = set(Path(tempfile.gettempdir()).glob("offline_ocr_*"))
    run_ocr(engine, OcrRequest(make_text_image(["temp cleanup"], font_size=40)))
    assert set(Path(tempfile.gettempdir()).glob("offline_ocr_*")) == before


# ---------------------------------------------------------------- no engine installed
def test_missing_tesseract_is_reported_gracefully():
    engine = TesseractEngine(exe=None)
    assert not engine.available
    with pytest.raises(TesseractNotFoundError, match="not found"):
        run_ocr(engine, OcrRequest(Image.new("RGB", (10, 10), "white")))
    assert engine.installed_languages() == []


def test_locate_tesseract_ignores_bad_configured_path(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr("ocr.engine.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("ocr.engine._bundled_dirs", lambda: [])
    found = locate_tesseract(str(tmp_path / "does-not-exist"))
    assert found is None or found.name.startswith("tesseract")   # may still find a system install


def test_parse_tsv_confidence():
    tsv = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
           "1\t1\t0\t0\t0\t0\t0\t0\t10\t10\t-1\t\n"
           "5\t1\t1\t1\t1\t1\t0\t0\t10\t10\t90.5\tHello\n"
           "5\t1\t1\t1\t1\t2\t0\t0\t10\t10\t80\tWorld\n"
           "5\t1\t1\t1\t1\t3\t0\t0\t10\t10\t10\t \n")
    assert parse_tsv_confidence(tsv) == pytest.approx(85.25)
    assert parse_tsv_confidence("header only\n") is None


def test_cleanup_stale_temp_dirs(tmp_path, monkeypatch):
    import os, time
    monkeypatch.setattr("ocr.engine.tempfile.gettempdir", lambda: str(tmp_path))
    old, fresh = tmp_path / "offline_ocr_old", tmp_path / "offline_ocr_new"
    old.mkdir(); fresh.mkdir()
    past = time.time() - 7200
    os.utime(old, (past, past))
    assert cleanup_stale_temp_dirs(3600) == 1
    assert not old.exists() and fresh.exists()
