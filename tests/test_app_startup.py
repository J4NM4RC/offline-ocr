import time

import pytest
from PIL import Image

from settings.config import SettingsManager
from tests.helpers import make_text_image


def make_window(qapp, **overrides):
    from ui.main_window import MainWindow
    mgr = SettingsManager()
    mgr.load()
    for k, v in overrides.items():
        setattr(mgr.settings, k, v)
    win = MainWindow(mgr, enable_global_hotkey=False)
    win.show()
    qapp.processEvents()
    return win


def wait_idle(qapp, win, timeout=60):
    end = time.time() + timeout
    while win._busy and time.time() < end:
        qapp.processEvents()
        time.sleep(0.01)
    qapp.processEvents()
    assert not win._busy, "OCR job did not finish in time"


def test_application_starts_and_has_expected_controls(qapp):
    win = make_window(qapp)
    assert win.windowTitle() == "Offline OCR"
    for name in ("btn_open", "btn_capture", "btn_paste", "btn_copy_all", "btn_copy_sel", "btn_select_all",
                 "btn_clear", "btn_save", "btn_rerun", "btn_settings"):
        assert getattr(win, name).isEnabled() or name in (
            "btn_copy_all", "btn_copy_sel", "btn_select_all", "btn_clear", "btn_save", "btn_rerun")
    assert not win.btn_copy_all.isEnabled() and not win.btn_rerun.isEnabled()   # nothing to act on yet
    assert win.settings.history_enabled is False
    win.close()


def test_both_themes_apply(qapp):
    win = make_window(qapp, theme="dark")
    assert win._theme_name == "dark"
    win._toggle_theme()
    assert win._theme_name == "light" and win.settings.theme == "light"
    win.close()


def test_open_image_runs_ocr_and_copies_to_clipboard(qapp, engine, tmp_path):
    path = tmp_path / "page.png"
    make_text_image(["Startup test sentence", "Another short line"], font_size=40).save(path)
    win = make_window(qapp)
    win.open_path(path)
    wait_idle(qapp, win)
    text = win.editor.toPlainText().lower()
    assert "startup" in text and "sentence" in text
    assert win.clipboard.read_text().lower() == text
    assert win.btn_copy_all.isEnabled() and win.btn_rerun.isEnabled()
    assert win.image_view.has_image
    win.close()


def test_buttons_work(qapp, engine, tmp_path):
    path = tmp_path / "page.png"
    make_text_image(["Button test words here"], font_size=40).save(path)
    win = make_window(qapp, auto_copy=False)
    win.open_path(path)
    wait_idle(qapp, win)
    win.select_all()
    assert win.btn_copy_sel.isEnabled()
    win.copy_selected()
    assert "button" in win.clipboard.read_text().lower()
    win.clear_text()
    assert win.editor.toPlainText() == ""
    win.editor.undo()
    assert "button" in win.editor.toPlainText().lower()          # clearing is undoable
    win.btn_rerun.click()
    wait_idle(qapp, win)
    assert "words" in win.editor.toPlainText().lower()
    win.close()


def test_invalid_file_shows_error_notice(qapp, tmp_path):
    bad = tmp_path / "broken.png"
    bad.write_bytes(b"not an image")
    win = make_window(qapp)
    win.open_path(bad)
    wait_idle(qapp, win)
    assert not win.notice.isHidden()
    assert "damaged or is not a valid image" in win.notice.message
    assert win.editor.toPlainText() == ""
    win.close()


def test_unsupported_file_type_shows_notice(qapp, tmp_path):
    p = tmp_path / "doc.pdf"
    p.write_text("x")
    win = make_window(qapp)
    win.open_path(p)
    assert "not a supported image" in win.notice.message
    win.close()


def test_missing_tesseract_shows_banner_instead_of_crashing(qapp, tmp_path):
    win = make_window(qapp, tesseract_path=str(tmp_path / "nope"))
    from ocr.engine import TesseractEngine
    win.engine = TesseractEngine(exe=None)          # simulate a machine without Tesseract
    win._check_engine()
    assert not win.notice.isHidden() and "not found" in win.notice.message
    img = tmp_path / "a.png"
    Image.new("RGB", (50, 50), "white").save(img)
    win.open_path(img)                              # must not raise, must still show the picture
    assert win.image_view.has_image
    win.close()


def test_history_is_optional_and_saves_when_enabled(qapp, engine, tmp_path):
    path = tmp_path / "h.png"
    make_text_image(["History entry text"], font_size=40).save(path)
    win = make_window(qapp, history_enabled=False)
    win.open_path(path)
    wait_idle(qapp, win)
    assert not win.history.path.exists()            # nothing stored unless the user opted in
    win.settings.history_enabled = True
    win._start_ocr()
    wait_idle(qapp, win)
    entries = win.history.list()
    assert len(entries) == 1 and "history" in entries[0].text.lower()
    win._show_history()
    assert win.history_page.list.count() == 1
    win.history_page.clear_btn.setEnabled(True)
    win.history.clear()
    win.history_page.refresh()
    assert win.history_page.list.count() == 0
    win.close()


def test_settings_dialog_collects_values(qapp):
    from ui.settings_dialog import SettingsDialog
    win = make_window(qapp)
    dlg = SettingsDialog(win.settings, win.engine, win.manager.path.parent)
    dlg.psm.setCurrentIndex(dlg.psm.findData(6))
    dlg.binarize.setCurrentIndex(dlg.binarize.findData("otsu"))
    dlg.history_enabled.setChecked(True)
    dlg._accept()
    s = dlg.result_settings
    assert s is not None and s.psm == 6 and s.binarize == "otsu" and s.history_enabled
    win.apply_settings(s)
    assert win.manager.path.exists()
    win.close()


def test_settings_dialog_rejects_duplicate_shortcuts(qapp):
    from PySide6.QtGui import QKeySequence
    from ui.settings_dialog import SettingsDialog
    win = make_window(qapp)
    dlg = SettingsDialog(win.settings, win.engine, win.manager.path.parent)
    dlg._shortcut_edits["copy_all"].setKeySequence(QKeySequence("Ctrl+S"))      # same as save
    dlg._accept()
    assert dlg.result_settings is None and not dlg.error_label.isHidden()
    win.close()
