"""Main application window: sidebar, image preview, editable result, history and settings."""
from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QMainWindow, QProgressBar, QPushButton, QSizePolicy, QSplitter, QStackedWidget,
                               QToolButton, QVBoxLayout, QWidget)

from image_processing.loader import FILE_DIALOG_FILTER, ImageLoadError, is_supported_path, load_image
from ocr.engine import TesseractEngine
from ocr.errors import OcrCancelled
from ocr.service import OcrResult, request_from_settings, run_ocr
from screen_capture.capture import ScreenCaptureError, grab_all_screens
from screen_capture.selector import RegionSelector
from services.clipboard import ClipboardService
from services.files import FileOperationError, save_text, suggest_filename
from services.history import HistoryError, HistoryStore
from services.hotkey import GlobalHotkey
from services.qt_images import qimage_to_pil
from settings.config import Settings, SettingsError, SettingsManager
from ui.app_icon import qt_app_icon
from ui.history_page import HistoryPage
from ui.icons import icon
from ui.settings_dialog import SettingsDialog, language_label
from ui.theme import PALETTES, apply_theme
from ui.widgets import EditorEdit, ImageView, NoticeBar, Toast
from ui.workers import JobContext, Worker

APP_TITLE = "Offline OCR"


def card(title: str) -> tuple[QFrame, QVBoxLayout, QHBoxLayout]:
    frame = QFrame()
    frame.setObjectName("Card")
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    header = QFrame()
    header.setObjectName("CardHeader")
    hl = QHBoxLayout(header)
    hl.setContentsMargins(14, 8, 10, 8)
    label = QLabel(title)
    label.setObjectName("CardTitle")
    hl.addWidget(label)
    hl.addStretch(1)
    outer.addWidget(header)
    return frame, outer, hl


class MainWindow(QMainWindow):
    def __init__(self, manager: SettingsManager, enable_global_hotkey: bool = True):
        super().__init__()
        self.manager = manager
        self.settings: Settings = manager.settings
        self.engine = TesseractEngine.from_settings(self.settings)
        self.clipboard = ClipboardService()
        self.history = HistoryStore(manager.path.parent / "history.txt")
        self._enable_global_hotkey = enable_global_hotkey

        self._source_image: Image.Image | None = None
        self._source_label = ""
        self._processed_image: Image.Image | None = None
        self._rotation = 0
        self._job_id = 0
        self._worker: Worker | None = None
        self._threads: set[Worker] = set()
        self._on_success = None
        self._busy = False
        self._capture_pending = False
        self._hidden_for_capture = False
        self._icon_buttons: list[tuple[QWidget, str, str]] = []
        self._theme_name = "light"

        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(qt_app_icon())
        self.setMinimumSize(860, 580)
        self.resize(1240, 760)
        self.setAcceptDrops(True)

        self._build_ui()
        self._build_actions()
        self._selector = RegionSelector(self)
        self._selector.region_selected.connect(self._on_region_selected)
        self._selector.cancelled.connect(self._on_capture_cancelled)
        self._hotkey = GlobalHotkey(self)
        self._hotkey.triggered.connect(self.start_capture)
        self._rotate_timer = QTimer(self, singleShot=True, interval=450)
        self._rotate_timer.timeout.connect(self._start_ocr)

        self._apply_theme()
        self._apply_shortcuts()
        self._register_hotkey()
        self._refresh_language_combo()
        self._sync_quick_options()
        self._update_states()
        try:
            QGuiApplication.styleHints().colorSchemeChanged.connect(self._on_system_scheme)
        except AttributeError:
            pass
        QTimer.singleShot(0, self._startup_checks)

    # ================================================================= UI construction
    def _icon_button(self, button: QWidget, name: str, role: str = "text") -> None:
        self._icon_buttons.append((button, name, role))

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        # ---- sidebar
        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(236)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(14, 16, 14, 14)
        sv.setSpacing(8)
        title = QLabel(APP_TITLE)
        title.setObjectName("AppTitle")
        sv.addWidget(title)
        sub = QLabel("Private, offline text recognition")
        sub.setObjectName("Muted")
        sv.addWidget(sub)
        sv.addSpacing(8)

        self.btn_open = QPushButton("  Open Image")
        self.btn_open.setProperty("variant", "primary")
        self.btn_capture = QPushButton("  Capture Screen")
        self.btn_paste = QPushButton("  Paste Image")
        for b, name, role in ((self.btn_open, "open", "on_accent"), (self.btn_capture, "capture", "text"),
                              (self.btn_paste, "paste", "text")):
            self._icon_button(b, name, role)
            sv.addWidget(b)
        sv.addSpacing(10)
        sv.addWidget(self._section("VIEW"))
        self.nav_work = QPushButton("  Workspace")
        self.nav_history = QPushButton("  History")
        for b, name in ((self.nav_work, "image"), (self.nav_history, "history")):
            b.setProperty("variant", "nav")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            self._icon_button(b, name)
            sv.addWidget(b)
        self.nav_work.setChecked(True)
        sv.addSpacing(10)
        sv.addWidget(self._section("QUICK OPTIONS"))
        lang_label = QLabel("Language")
        sv.addWidget(lang_label)
        self.lang_combo = QComboBox()
        self.lang_combo.setAccessibleName("OCR language")
        lang_label.setBuddy(self.lang_combo)
        sv.addWidget(self.lang_combo)
        self.chk_preprocess = QCheckBox("Preprocess image")
        self.chk_autocopy = QCheckBox("Copy result automatically")
        sv.addWidget(self.chk_preprocess)
        sv.addWidget(self.chk_autocopy)
        sv.addStretch(1)
        bottom = QHBoxLayout()
        self.btn_settings = QPushButton("  Settings")
        self.btn_settings.setProperty("variant", "nav")
        self.btn_theme = QToolButton()
        self.btn_theme.setProperty("variant", "flat")
        self.btn_theme.setToolTip("Switch between light and dark theme")
        self.btn_theme.setAccessibleName("Toggle theme")
        self._icon_button(self.btn_settings, "settings")
        self._icon_button(self.btn_theme, "moon")
        bottom.addWidget(self.btn_settings, 1)
        bottom.addWidget(self.btn_theme)
        sv.addLayout(bottom)
        row.addWidget(side)

        # ---- pages
        self.stack = QStackedWidget()
        row.addWidget(self.stack, 1)

        work = QWidget()
        wv = QVBoxLayout(work)
        wv.setContentsMargins(16, 16, 16, 16)
        wv.setSpacing(10)
        self.notice = NoticeBar()
        self._icon_button(self.notice.close_btn, "close", "text")
        wv.addWidget(self.notice)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        wv.addWidget(self.splitter, 1)

        # image card
        img_card, img_lay, img_head = card("Image")
        self.image_name = QLabel("No image")
        self.image_name.setObjectName("Muted")
        self.image_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.btn_rot_l = QToolButton()
        self.btn_rot_r = QToolButton()
        self.btn_processed = QToolButton()
        self.btn_processed.setText(" Processed")
        self.btn_processed.setCheckable(True)
        self.btn_processed.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        for b, name, tip in ((self.btn_rot_l, "rotate_left", "Rotate left and run OCR again"),
                             (self.btn_rot_r, "rotate_right", "Rotate right and run OCR again"),
                             (self.btn_processed, "image", "Show the preprocessed image that was sent to the OCR engine")):
            b.setProperty("variant", "flat")
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            self._icon_button(b, name)
        img_head.addWidget(self.image_name, 1)
        img_head.addWidget(self.btn_processed)
        img_head.addWidget(self.btn_rot_l)
        img_head.addWidget(self.btn_rot_r)
        self.image_view = ImageView()
        img_lay.addWidget(self.image_view, 1)
        self.splitter.addWidget(img_card)

        # text card
        txt_card, txt_lay, txt_head = card("Recognized text")
        self.stats_label = QLabel("")
        self.stats_label.setObjectName("Muted")
        txt_head.addWidget(self.stats_label)
        self.editor = EditorEdit()
        self.editor.setObjectName("Editor")
        self.editor.setAccessibleName("Recognized text")
        self.editor.setPlaceholderText("Recognized text appears here and stays fully editable.\n\n"
                                       "Open an image, drop one onto this window, paste from the clipboard, "
                                       "or use Capture Screen.")
        txt_lay.addWidget(self.editor, 1)
        actions = QFrame()
        grid = QGridLayout(actions)
        grid.setContentsMargins(10, 8, 10, 10)
        grid.setSpacing(8)
        self.btn_copy_all = QPushButton("  Copy all")
        self.btn_copy_all.setProperty("variant", "primary")
        self.btn_copy_sel = QPushButton("  Copy selected")
        self.btn_select_all = QPushButton("  Select all")
        self.btn_rerun = QPushButton("  Run OCR again")
        self.btn_clear = QPushButton("  Clear text")
        self.btn_save = QPushButton("  Save as TXT")
        for i, (b, name, role) in enumerate(((self.btn_copy_all, "copy", "on_accent"), (self.btn_copy_sel, "copy", "text"),
                                             (self.btn_select_all, "select", "text"), (self.btn_rerun, "rerun", "text"),
                                             (self.btn_clear, "trash", "text"), (self.btn_save, "save", "text"))):
            self._icon_button(b, name, role)
            grid.addWidget(b, i // 3, i % 3)
        txt_lay.addWidget(actions)
        self.splitter.addWidget(txt_card)
        self.splitter.setSizes([520, 560])
        self.stack.addWidget(work)

        self.history_page = HistoryPage(self.history, self.settings.history_enabled)
        self.stack.addWidget(self.history_page)

        # ---- status bar
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.status_label = QLabel("Ready")
        self.status_label.setContentsMargins(10, 0, 0, 0)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedWidth(160)
        self.progress.setTextVisible(False)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setToolTip("Stop the current OCR job (Esc)")
        self.result_label = QLabel("")
        self.result_label.setObjectName("Muted")
        sb.addWidget(self.status_label, 1)
        sb.addPermanentWidget(self.progress)
        sb.addPermanentWidget(self.btn_cancel)
        sb.addPermanentWidget(self.result_label)
        self.progress.hide()
        self.btn_cancel.hide()

        self.toast = Toast(central)

        # ---- wiring
        self.btn_open.clicked.connect(self.open_image_dialog)
        self.btn_capture.clicked.connect(self.start_capture)
        self.btn_paste.clicked.connect(self.paste_image)
        self.image_view.open_requested.connect(self.open_image_dialog)
        self.nav_work.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        self.nav_history.clicked.connect(self._show_history)
        self.btn_settings.clicked.connect(self.open_settings)
        self.btn_theme.clicked.connect(self._toggle_theme)
        self.btn_copy_all.clicked.connect(self.copy_all)
        self.btn_copy_sel.clicked.connect(self.copy_selected)
        self.btn_select_all.clicked.connect(self.select_all)
        self.btn_rerun.clicked.connect(self._start_ocr)
        self.btn_clear.clicked.connect(self.clear_text)
        self.btn_save.clicked.connect(self.save_text_file)
        self.btn_rot_l.clicked.connect(lambda: self._rotate(-90))
        self.btn_rot_r.clicked.connect(lambda: self._rotate(90))
        self.btn_processed.toggled.connect(self._refresh_preview)
        self.btn_cancel.clicked.connect(self.cancel_job)
        self.editor.textChanged.connect(self._update_states)
        self.editor.copyAvailable.connect(lambda _on: self._update_states())
        self.lang_combo.activated.connect(self._on_language_chosen)
        self.chk_preprocess.toggled.connect(lambda on: self._update_setting("preprocess_enabled", on))
        self.chk_autocopy.toggled.connect(lambda on: self._update_setting("auto_copy", on))
        self.history_page.reopen_requested.connect(self._reopen_from_history)
        self.history_page.copy_requested.connect(lambda t: self._copy_text(t, "Copied to clipboard"))
        self.history_page.enabled_toggled.connect(lambda on: self._update_setting("history_enabled", on))
        self.history_page.error.connect(lambda m: self.notice.show_message(m))

        for w in (self.btn_open, self.btn_capture, self.btn_paste, self.nav_work, self.nav_history, self.btn_settings,
                  self.btn_copy_all, self.btn_copy_sel, self.btn_select_all, self.btn_rerun, self.btn_clear, self.btn_save):
            w.setCursor(Qt.CursorShape.PointingHandCursor)
        # keyboard order: sidebar actions -> options -> image -> editor -> action buttons
        self.setTabOrder(self.btn_open, self.btn_capture)
        self.setTabOrder(self.btn_capture, self.btn_paste)

    @staticmethod
    def _section(text: str) -> QLabel:
        lab = QLabel(text)
        lab.setObjectName("SectionLabel")
        return lab

    def _build_actions(self) -> None:
        self._shortcut_actions: dict[str, QAction] = {}
        for key, slot in (("open_image", self.open_image_dialog), ("paste_image", self.paste_image),
                          ("run_again", self._start_ocr), ("copy_all", self.copy_all), ("save_txt", self.save_text_file)):
            act = QAction(key, self)
            act.triggered.connect(slot)
            self.addAction(act)
            self._shortcut_actions[key] = act
        self._capture_action = QAction("capture", self)
        self._capture_action.triggered.connect(self.start_capture)
        self.addAction(self._capture_action)
        self._cancel_action = QAction("cancel", self)
        self._cancel_action.setShortcut(QKeySequence("Esc"))
        self._cancel_action.triggered.connect(lambda: self.cancel_job() if self._busy else None)
        self.addAction(self._cancel_action)

    # ================================================================= theme / settings plumbing
    def _apply_theme(self) -> None:
        self._theme_name = apply_theme(QApplication.instance(), self.settings.theme)
        colors = PALETTES[self._theme_name]
        for widget, name, role in self._icon_buttons:
            color = colors["on_accent"] if role == "on_accent" else colors["text"]
            widget.setIcon(icon(name, color))
            if isinstance(widget, QPushButton):
                widget.setStyleSheet(widget.styleSheet())   # force style refresh for property-based variants
        self.btn_capture.style().unpolish(self.btn_capture)
        for w in (self.btn_open, self.btn_copy_all, self.nav_work, self.nav_history, self.btn_settings):
            w.style().unpolish(w)
            w.style().polish(w)

    def _on_system_scheme(self, *_args) -> None:
        if self.settings.theme == "system":
            self._apply_theme()

    def _toggle_theme(self) -> None:
        self._update_setting("theme", "light" if self._theme_name == "dark" else "dark")
        self._apply_theme()

    def _apply_shortcuts(self) -> None:
        for key, act in self._shortcut_actions.items():
            act.setShortcut(QKeySequence(self.settings.shortcuts.get(key, "")))
        # the in-window capture shortcut is only needed when the system-wide one is unavailable
        local = "" if self._hotkey_active() else self.settings.capture_hotkey
        self._capture_action.setShortcut(QKeySequence(local))
        for btn, key in ((self.btn_open, "open_image"), (self.btn_paste, "paste_image"), (self.btn_rerun, "run_again"),
                         (self.btn_copy_all, "copy_all"), (self.btn_save, "save_txt")):
            btn.setToolTip(f"{btn.text().strip()} ({self.settings.shortcuts.get(key, '')})")
        self.btn_capture.setToolTip(f"Capture Screen ({self.settings.capture_hotkey})")

    def _hotkey_active(self) -> bool:
        return hasattr(self, "_hotkey") and self._hotkey.active

    def _register_hotkey(self) -> None:
        self._hotkey.unregister()
        if self._enable_global_hotkey and self.settings.global_hotkey_enabled:
            if not self._hotkey.register(self.settings.capture_hotkey) and self._hotkey.error:
                self.notice.show_message(self._hotkey.error)
        self._apply_shortcuts()

    def _update_setting(self, name: str, value) -> None:
        setattr(self.settings, name, value)
        self._save_settings()

    def _save_settings(self) -> None:
        try:
            self.manager.save(self.settings)
        except SettingsError as exc:
            self.notice.show_message(str(exc))

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self.engine, self.manager.path.parent, self)
        if dlg.exec() and dlg.result_settings is not None:
            self.apply_settings(dlg.result_settings)

    def apply_settings(self, new: Settings) -> None:
        self.settings = new
        self.manager.settings = new
        self._save_settings()
        self.engine = TesseractEngine.from_settings(new)
        self._apply_theme()
        self._register_hotkey()
        self._refresh_language_combo()
        self._sync_quick_options()
        self.history_page.set_enabled_state(new.history_enabled)
        self._check_engine()

    def _sync_quick_options(self) -> None:
        for box, value in ((self.chk_preprocess, self.settings.preprocess_enabled),
                           (self.chk_autocopy, self.settings.auto_copy)):
            box.blockSignals(True)
            box.setChecked(value)
            box.blockSignals(False)

    def _refresh_language_combo(self) -> None:
        self.lang_combo.blockSignals(True)
        self.lang_combo.clear()
        langs = sorted(self.engine.selectable_languages(), key=lambda c: (c != "eng", c))
        current = self.settings.language
        if current not in langs:
            self.lang_combo.addItem(" + ".join(language_label(c).split(" (")[0] for c in current.split("+")), current)
        for code in langs:
            self.lang_combo.addItem(language_label(code), code)
        if not langs and not self.lang_combo.count():
            self.lang_combo.addItem("No languages found")
        self.lang_combo.setCurrentIndex(max(0, self.lang_combo.findData(current)))
        self.lang_combo.setToolTip("Only installed Tesseract language packs are listed.\n"
                                   "Pick several under Settings > OCR.")
        self.lang_combo.blockSignals(False)

    def _on_language_chosen(self, _index: int) -> None:
        code = self.lang_combo.currentData()
        if code:
            self._update_setting("language", code)
            self.toast.show_message("Language changed - run OCR again to apply", 2200)

    def _startup_checks(self) -> None:
        if self.manager.load_warning:
            self.notice.show_message(self.manager.load_warning)
        self._check_engine()

    def _check_engine(self) -> None:
        if not self.engine.available:
            self.notice.show_message("Tesseract OCR was not found, so text cannot be recognized yet. Install it "
                                     "(or bundle it with the app) and point the app to it in Settings.",
                                     "Open settings", self.open_settings)
            return
        missing = self.engine.missing_languages(self.settings.language)
        if missing:
            self.notice.show_message(
                f"Language data for '{', '.join(missing)}' is not installed. Choose another language or add the "
                f".traineddata file to the tessdata folder (Settings > Engine & languages).",
                "Open settings", self.open_settings)
        elif self.notice.isVisible() and ("Tesseract OCR was not found" in self.notice.message
                                         or "is not installed" in self.notice.message):
            self.notice.hide()

    # ================================================================= opening images
    def open_image_dialog(self) -> None:
        start = self.settings.last_open_dir or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Open image", start, FILE_DIALOG_FILTER)
        if path:
            self.open_path(path)

    def open_path(self, path: str | Path) -> None:
        p = Path(path)
        if not is_supported_path(p):
            self.notice.show_message(f"'{p.name}' is not a supported image. Use PNG, JPG, JPEG, BMP or TIFF.")
            return
        self.settings.last_open_dir = str(p.parent)
        self._save_settings()
        self.stack.setCurrentIndex(0)
        self.nav_work.setChecked(True)
        self._rotation = 0
        self._processed_image = None
        self.btn_processed.setChecked(False)
        settings = self.settings.copy()
        engine = self.engine
        self._pending_label = p.name

        def job(ctx: JobContext) -> OcrResult:
            ctx.stage("Loading image...")
            img = load_image(p)
            ctx.preview(img)
            if ctx.cancel.is_set():
                raise OcrCancelled()
            return run_ocr(engine, request_from_settings(settings, img, 0), ctx.cancel, ctx.stage)

        if not self._ensure_engine():
            # still show the picture so the user sees something useful
            try:
                self._set_source(load_image(p), p.name)
            except ImageLoadError as exc:
                self.notice.show_message(str(exc))
            return
        self._launch(job, self._on_ocr_done)

    def paste_image(self) -> None:
        cb = QGuiApplication.clipboard()
        md = cb.mimeData()
        if md is not None and md.hasImage():
            qimg = cb.image()
            if not qimg.isNull():
                self._begin_image(qimage_to_pil(qimg), "Pasted image")
                return
        if md is not None and md.hasUrls():
            for url in md.urls():
                if url.isLocalFile() and is_supported_path(url.toLocalFile()):
                    self.open_path(url.toLocalFile())
                    return
        self.notice.show_message("The clipboard does not contain an image. Copy an image or a screenshot first.")

    def _begin_image(self, img: Image.Image, label: str) -> None:
        self.stack.setCurrentIndex(0)
        self.nav_work.setChecked(True)
        self._rotation = 0
        self._set_source(img, label)
        self._start_ocr()

    def _set_source(self, img: Image.Image, label: str) -> None:
        self._source_image = img
        self._source_label = label
        self._processed_image = None
        self.btn_processed.setChecked(False)
        self.image_name.setText(f"{label}  ({img.width} x {img.height})")
        self.image_view.set_image(img, self._rotation)
        self._update_states()

    def _refresh_preview(self) -> None:
        if self.btn_processed.isChecked() and self._processed_image is not None:
            self.image_view.set_image(self._processed_image, 0)
        elif self._source_image is not None:
            self.image_view.set_image(self._source_image, self._rotation)

    def _rotate(self, delta: int) -> None:
        if self._source_image is None:
            return
        self._rotation = (self._rotation + delta) % 360
        if self.btn_processed.isChecked():
            self.btn_processed.setChecked(False)
        self.image_view.set_rotation(self._rotation)
        self._rotate_timer.start()

    # ================================================================= OCR jobs
    def _ensure_engine(self) -> bool:
        if self.engine.available:
            return True
        self._check_engine()
        return False

    def _start_ocr(self) -> None:
        if self._source_image is None:
            self.notice.show_message("Open or capture an image first.")
            return
        if not self._ensure_engine():
            return
        self._rotate_timer.stop()
        request = request_from_settings(self.settings.copy(), self._source_image, self._rotation)
        engine = self.engine
        self._launch(lambda ctx: run_ocr(engine, request, ctx.cancel, ctx.stage), self._on_ocr_done)

    def _launch(self, fn, on_success) -> None:
        self.cancel_job(quiet=True)
        self._job_id += 1
        worker = Worker(self._job_id, fn, self)
        worker.stage_changed.connect(self._on_stage)
        worker.preview_ready.connect(self._on_preview)
        worker.succeeded.connect(self._on_job_success)
        worker.failed.connect(self._on_job_failed)
        worker.aborted.connect(self._on_job_aborted)
        worker.finished.connect(lambda w=worker: self._on_worker_finished(w))
        self._threads.add(worker)
        self._worker = worker
        self._on_success = on_success
        self.notice.hide()
        self._set_busy(True, "Working...")
        worker.start()

    def _on_worker_finished(self, worker: Worker) -> None:
        self._threads.discard(worker)
        if self._worker is worker:
            self._worker = None

    def cancel_job(self, quiet: bool = False) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
        if self._busy and not quiet:
            self._set_busy(False, "Cancelled")

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        self.progress.setVisible(busy)
        self.btn_cancel.setVisible(busy)
        if message:
            self.status_label.setText(message)
        self._update_states()

    def _on_stage(self, job_id: int, message: str) -> None:
        if job_id == self._job_id:
            self.status_label.setText(message)

    def _on_preview(self, job_id: int, img: Image.Image) -> None:
        if job_id == self._job_id:
            self._set_source(img, getattr(self, "_pending_label", "Image"))

    def _on_job_success(self, job_id: int, result) -> None:
        if job_id != self._job_id:
            return
        self._set_busy(False, "Done")
        if self._on_success:
            self._on_success(result)

    def _on_job_failed(self, job_id: int, message: str, kind: str) -> None:
        if job_id != self._job_id:
            return
        self._set_busy(False, "Failed")
        if kind in ("TesseractNotFoundError", "LanguageDataMissingError"):
            self.notice.show_message(message, "Open settings", self.open_settings)
        else:
            self.notice.show_message(message)

    def _on_job_aborted(self, job_id: int) -> None:
        if job_id == self._job_id:
            self._set_busy(False, "Cancelled")

    def _on_ocr_done(self, result: OcrResult) -> None:
        self._processed_image = result.processed_image
        self.editor.replace_all_text(result.text)
        parts = [f"{result.duration:.1f} s", result.language]
        if result.confidence is not None:
            parts.insert(0, f"{result.confidence:.0f}% confidence")
        self.result_label.setText("  -  ".join(parts))
        self._update_states()
        if result.warnings and not result.text:
            self.notice.show_message(" ".join(result.warnings))
        elif result.warnings:
            self.toast.show_message(result.warnings[0], 3000)
        if self.btn_processed.isChecked():
            self._refresh_preview()
        if result.text:
            self.status_label.setText("Text recognized")
            if self.settings.auto_copy:
                self._copy_text(result.text, "Copied to clipboard")
            if self.settings.history_enabled:
                try:
                    self.history.add(result.text, result.language, self._source_label, result.confidence,
                                     self.settings.history_limit)
                    if self.stack.currentIndex() == 1:
                        self.history_page.refresh()
                except HistoryError as exc:
                    self.notice.show_message(str(exc))
        else:
            self.status_label.setText("No text found")

    # ================================================================= screen capture
    def start_capture(self) -> None:
        if self._capture_pending or self._selector.active:
            return
        self._capture_pending = True
        visible = self.isVisible() and not self.isMinimized()
        self._hidden_for_capture = visible and self.settings.capture_hide_window
        if self._hidden_for_capture:
            self.hide()
        QTimer.singleShot(280 if self._hidden_for_capture else 80, self._grab_and_select)

    def _grab_and_select(self) -> None:
        try:
            shots = grab_all_screens()
        except ScreenCaptureError as exc:
            self._capture_pending = False
            self._restore_window(force=True)
            self.notice.show_message(str(exc))
            return
        self._selector.start(shots)

    def _restore_window(self, force: bool = False) -> None:
        if force or self._hidden_for_capture or self.settings.raise_after_capture:
            self.showNormal() if self.isMinimized() else self.show()
            self.raise_()
            self.activateWindow()
        self._hidden_for_capture = False

    def _on_region_selected(self, qimage) -> None:
        self._capture_pending = False
        try:
            img = qimage_to_pil(qimage)
        except Exception as exc:
            self.notice.show_message(f"The captured area could not be read: {exc}")
            self._restore_window(force=True)
            return
        self._restore_window()
        self._begin_image(img, "Screen capture")

    def _on_capture_cancelled(self) -> None:
        self._capture_pending = False
        if self._hidden_for_capture:
            self._restore_window(force=True)
        self.status_label.setText("Capture cancelled")

    # ================================================================= text actions
    def _copy_text(self, text: str, message: str) -> bool:
        res = self.clipboard.copy_text(text)
        if res.ok:
            self.toast.show_message(message)
        else:
            self.notice.show_message(res.error)
        return res.ok

    def copy_all(self) -> None:
        self._copy_text(self.editor.toPlainText(), "All text copied")

    def copy_selected(self) -> None:
        text = self.editor.textCursor().selection().toPlainText()
        if not text:
            self.toast.show_message("Select some text first")
            return
        self._copy_text(text, "Selection copied")

    def select_all(self) -> None:
        self.editor.setFocus()
        self.editor.selectAll()

    def clear_text(self) -> None:
        if self.editor.toPlainText():
            self.editor.replace_all_text("")
            self.toast.show_message("Text cleared - Ctrl+Z to undo")

    def save_text_file(self) -> None:
        text = self.editor.toPlainText()
        if not text:
            self.toast.show_message("There is no text to save")
            return
        folder = self.settings.last_save_dir or self.settings.last_open_dir or str(Path.home())
        path, _ = QFileDialog.getSaveFileName(self, "Save text", str(Path(folder) / suggest_filename(self._source_label)),
                                              "Text files (*.txt)")
        if not path:
            return
        try:
            saved = save_text(path, text)
        except FileOperationError as exc:
            self.notice.show_message(str(exc))
            return
        self.settings.last_save_dir = str(saved.parent)
        self._save_settings()
        self.toast.show_message(f"Saved {saved.name}")

    def _show_history(self) -> None:
        self.history_page.refresh()
        self.stack.setCurrentIndex(1)

    def _reopen_from_history(self, text: str) -> None:
        self.stack.setCurrentIndex(0)
        self.nav_work.setChecked(True)
        self.editor.replace_all_text(text)
        self.toast.show_message("Opened in editor")

    # ================================================================= state, events
    def _update_states(self) -> None:
        text = self.editor.toPlainText()
        has_text = bool(text)
        self.btn_copy_all.setEnabled(has_text)
        self.btn_clear.setEnabled(has_text)
        self.btn_save.setEnabled(has_text)
        self.btn_select_all.setEnabled(has_text)
        self.btn_copy_sel.setEnabled(self.editor.textCursor().hasSelection())
        self.btn_rerun.setEnabled(self._source_image is not None and not self._busy)
        for b in (self.btn_rot_l, self.btn_rot_r):
            b.setEnabled(self._source_image is not None)
        self.btn_processed.setEnabled(self._processed_image is not None)
        if has_text:
            words, lines = len(text.split()), text.count("\n") + 1
            self.stats_label.setText(f"{lines} lines  -  {words} words  -  {len(text)} characters")
        else:
            self.stats_label.setText("")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if not files:
            return
        event.acceptProposedAction()
        if len(files) > 1:
            self.toast.show_message(f"Opening the first of {len(files)} files")
        self.open_path(files[0])

    def resizeEvent(self, event):
        super().resizeEvent(event)
        narrow = self.width() < 1140      # sidebar (236 px) + two comfortable columns
        self.splitter.setOrientation(Qt.Orientation.Vertical if narrow else Qt.Orientation.Horizontal)
        self.toast.reposition()

    def closeEvent(self, event):
        self._rotate_timer.stop()
        self._hotkey.unregister()
        for w in list(self._threads):
            w.cancel()
        for w in list(self._threads):
            w.wait(3000)
        event.accept()
        QApplication.quit()
