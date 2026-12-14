"""Settings dialog: OCR, preprocessing, output, shortcuts, engine/languages and privacy notes."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QKeySequenceEdit, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QSpinBox, QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from ocr.engine import TesseractEngine, locate_tessdata, locate_tesseract
from services.hotkey import to_pynput
from settings.config import DEFAULT_SHORTCUTS, PSM_MODES, SHORTCUT_LABELS, Settings

LANGUAGE_NAMES = {
    "eng": "English", "fra": "French", "deu": "German", "spa": "Spanish", "ita": "Italian", "por": "Portuguese",
    "nld": "Dutch", "rus": "Russian", "ara": "Arabic", "hin": "Hindi", "jpn": "Japanese", "kor": "Korean",
    "chi_sim": "Chinese (Simplified)", "chi_tra": "Chinese (Traditional)", "fil": "Filipino", "tgl": "Tagalog",
    "ind": "Indonesian", "msa": "Malay", "vie": "Vietnamese", "tha": "Thai", "tur": "Turkish", "pol": "Polish",
    "ukr": "Ukrainian", "ell": "Greek", "heb": "Hebrew", "swe": "Swedish", "nor": "Norwegian", "dan": "Danish",
    "fin": "Finnish", "ces": "Czech", "ron": "Romanian", "hun": "Hungarian", "ben": "Bengali", "tam": "Tamil",
}


def language_label(code: str) -> str:
    return f"{LANGUAGE_NAMES[code]} ({code})" if code in LANGUAGE_NAMES else code


OFFLINE_HELP = """
<h3>Installing more languages without internet</h3>
<ol>
<li>On any computer that <b>has</b> internet, download the wanted <code>&lt;lang&gt;.traineddata</code> files
(for example <code>fra.traineddata</code>) from the official <i>tessdata</i> repositories
(<code>tessdata_fast</code> is quicker, <code>tessdata_best</code> is more accurate).</li>
<li>Copy them to the offline computer (USB drive, shared folder...).</li>
<li>Place them in the <b>tessdata folder</b> shown above, then press <b>Refresh</b>.</li>
</ol>
<p>This app <b>never downloads</b> language data by itself. <code>osd.traineddata</code> is needed only for
automatic orientation detection.</p>
<h3>Privacy</h3>
<ul>
<li>All recognition runs locally through the Tesseract program on this computer. No network requests,
telemetry, analytics or update checks are made.</li>
<li>Screenshots and source images are never saved. For each recognition the (preprocessed) image is written
to a short-lived temporary folder named <code>offline_ocr_*</code> in the system temp directory and deleted
immediately afterwards (leftovers from a crash are removed at the next start).</li>
<li>Settings (<code>settings.json</code>) and the optional history (<code>history.db</code>, text only) are stored in the data folder.</li>
</ul>
"""


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, engine: TesseractEngine, data_folder: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumSize(640, 560)
        self._src = settings
        self._engine = engine
        self._data_folder = data_folder
        self._shortcut_edits: dict[str, QKeySequenceEdit] = {}

        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)
        tabs.addTab(self._tab_general(), "General")
        tabs.addTab(self._tab_ocr(), "OCR")
        tabs.addTab(self._tab_preprocess(), "Preprocessing")
        tabs.addTab(self._tab_shortcuts(), "Shortcuts")
        tabs.addTab(self._tab_engine(), "Engine && languages")
        self.error_label = QLabel()
        self.error_label.setStyleSheet("color: #d92d20;")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        root.addWidget(self.error_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.result_settings: Settings | None = None

    # ------------------------------------------------------------ tabs
    def _tab_general(self) -> QWidget:
        s, w = self._src, QWidget()
        f = QFormLayout(w)
        self.theme = QComboBox()
        for key, label in (("system", "Follow system"), ("light", "Light"), ("dark", "Dark")):
            self.theme.addItem(label, key)
        self.theme.setCurrentIndex(max(0, self.theme.findData(s.theme)))
        self.auto_copy = QCheckBox("Copy recognized text to the clipboard automatically")
        self.auto_copy.setChecked(s.auto_copy)
        self.hide_on_capture = QCheckBox("Hide this window while capturing the screen")
        self.hide_on_capture.setChecked(s.capture_hide_window)
        self.raise_after = QCheckBox("Bring this window to the front after a capture")
        self.raise_after.setChecked(s.raise_after_capture)
        self.history_enabled = QCheckBox("Keep a local history of OCR results (text only)")
        self.history_enabled.setChecked(s.history_enabled)
        self.history_limit = QSpinBox()
        self.history_limit.setRange(10, 100000)
        self.history_limit.setValue(s.history_limit)
        f.addRow("Theme", self.theme)
        f.addRow(self.auto_copy)
        f.addRow(self.hide_on_capture)
        f.addRow(self.raise_after)
        f.addRow(self.history_enabled)
        f.addRow("Maximum history entries", self.history_limit)
        note = QLabel(f"Settings and history are stored in:\n{self._data_folder}")
        note.setProperty("muted", True)
        note.setWordWrap(True)
        note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        f.addRow(note)
        return w

    def _tab_ocr(self) -> QWidget:
        s, w = self._src, QWidget()
        v = QVBoxLayout(w)
        form = QFormLayout()
        self.psm = QComboBox()
        for k, label in PSM_MODES.items():
            self.psm.addItem(f"{k} - {label}", k)
        self.psm.setCurrentIndex(max(0, self.psm.findData(s.psm)))
        self.timeout = QSpinBox()
        self.timeout.setRange(5, 3600)
        self.timeout.setSuffix(" s")
        self.timeout.setValue(s.ocr_timeout)
        form.addRow("Page segmentation mode", self.psm)
        form.addRow("Stop OCR after", self.timeout)
        v.addLayout(form)
        v.addWidget(QLabel("<b>Output formatting</b>"))
        self.join_lines = QCheckBox("Join wrapped lines into paragraphs")
        self.join_lines.setChecked(s.output_join_lines)
        self.collapse = QCheckBox("Collapse repeated blank lines")
        self.collapse.setChecked(s.output_collapse_blank_lines)
        self.strip = QCheckBox("Remove trailing spaces")
        self.strip.setChecked(s.output_strip_trailing_spaces)
        self.preserve = QCheckBox("Preserve spacing between words (helps with columns and tables)")
        self.preserve.setChecked(s.output_preserve_spacing)
        for cb in (self.join_lines, self.collapse, self.strip, self.preserve):
            v.addWidget(cb)
        v.addWidget(QLabel("<b>Languages</b>"))
        self.lang_list = QListWidget()
        self.lang_list.setAccessibleName("Installed OCR languages")
        v.addWidget(self.lang_list, 1)
        self.lang_hint = QLabel()
        self.lang_hint.setProperty("muted", True)
        self.lang_hint.setWordWrap(True)
        v.addWidget(self.lang_hint)
        self._fill_languages()
        return w

    def _fill_languages(self) -> None:
        self.lang_list.clear()
        selected = set(self._src.language.split("+"))
        langs = self._engine.selectable_languages()
        for code in sorted(langs, key=lambda c: (c != "eng", c)):
            item = QListWidgetItem(language_label(code))
            item.setData(Qt.ItemDataRole.UserRole, code)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if code in selected else Qt.CheckState.Unchecked)
            self.lang_list.addItem(item)
        if not langs:
            self.lang_hint.setText("No installed languages were found. Check the engine settings.")
        else:
            self.lang_hint.setText("Only languages installed on this computer are listed. Tick several to "
                                   "recognize mixed-language text (slower). Add more under Engine & languages.")

    def _tab_preprocess(self) -> QWidget:
        s, w = self._src, QWidget()
        v = QVBoxLayout(w)
        self.pp_enabled = QCheckBox("Preprocess images before recognition (untick to use the original image)")
        self.pp_enabled.setChecked(s.preprocess_enabled)
        v.addWidget(self.pp_enabled)
        form = QFormLayout()
        self.gray = QCheckBox("Convert to grayscale")
        self.gray.setChecked(s.grayscale)
        self.invert = QCheckBox("Invert light-on-dark text automatically")
        self.invert.setChecked(s.auto_invert)
        self.denoise = QCheckBox("Reduce noise")
        self.denoise.setChecked(s.denoise)
        self.sharpen = QCheckBox("Sharpen")
        self.sharpen.setChecked(s.sharpen)
        self.deskew = QCheckBox("Straighten slightly tilted text (deskew)")
        self.deskew.setChecked(s.deskew)
        self.orient = QCheckBox("Detect page orientation automatically (needs osd.traineddata)")
        self.orient.setChecked(s.auto_orientation)
        self.binarize = QComboBox()
        for key, label in (("none", "Off"), ("otsu", "Black & white (Otsu)"), ("adaptive", "Adaptive threshold")):
            self.binarize.addItem(label, key)
        self.binarize.setCurrentIndex(max(0, self.binarize.findData(s.binarize)))
        self.upscale = QComboBox()
        for key, label in (("off", "Off"), ("auto", "Automatic (small images only)"), ("2x", "2x"), ("3x", "3x")):
            self.upscale.addItem(label, key)
        self.upscale.setCurrentIndex(max(0, self.upscale.findData(s.upscale)))
        for cb in (self.gray, self.invert, self.denoise, self.sharpen, self.deskew, self.orient):
            form.addRow(cb)
        form.addRow("Binarization", self.binarize)
        form.addRow("Upscale small text", self.upscale)
        v.addLayout(form)
        hint = QLabel("Tip: Tesseract already binarizes internally; use black & white only for faint or uneven "
                      "scans. Manual rotation is available in the image preview.")
        hint.setWordWrap(True)
        hint.setProperty("muted", True)
        v.addWidget(hint)
        v.addStretch(1)
        self.pp_enabled.toggled.connect(lambda on: [c.setEnabled(on) for c in (
            self.gray, self.invert, self.denoise, self.sharpen, self.deskew, self.orient, self.binarize, self.upscale)])
        self.pp_enabled.toggled.emit(s.preprocess_enabled)
        return w

    def _tab_shortcuts(self) -> QWidget:
        s, w = self._src, QWidget()
        f = QFormLayout(w)
        self.hotkey_enabled = QCheckBox("Enable system-wide capture shortcut")
        self.hotkey_enabled.setChecked(s.global_hotkey_enabled)
        self.hotkey = self._seq_edit(s.capture_hotkey)
        f.addRow(self.hotkey_enabled)
        f.addRow("Capture screen", self.hotkey)
        hint = QLabel("The capture shortcut works even when another app is focused (not available on Wayland; "
                      "macOS asks for Accessibility permission). It must include Ctrl, Alt or Shift.")
        hint.setWordWrap(True)
        hint.setProperty("muted", True)
        f.addRow(hint)
        for key, label in SHORTCUT_LABELS.items():
            edit = self._seq_edit(s.shortcuts.get(key, DEFAULT_SHORTCUTS[key]))
            self._shortcut_edits[key] = edit
            f.addRow(label, edit)
        reset = QPushButton("Restore default shortcuts")
        reset.clicked.connect(self._reset_shortcuts)
        f.addRow(reset)
        return w

    @staticmethod
    def _seq_edit(value: str) -> QKeySequenceEdit:
        edit = QKeySequenceEdit(QKeySequence(value))
        try:
            edit.setMaximumSequenceLength(1)
        except AttributeError:
            pass
        return edit

    def _reset_shortcuts(self) -> None:
        self.hotkey.setKeySequence(QKeySequence(Settings().capture_hotkey))
        for key, edit in self._shortcut_edits.items():
            edit.setKeySequence(QKeySequence(DEFAULT_SHORTCUTS[key]))

    def _tab_engine(self) -> QWidget:
        s, w = self._src, QWidget()
        v = QVBoxLayout(w)
        form = QFormLayout()
        self.exe_edit = QLineEdit(s.tesseract_path)
        self.exe_edit.setPlaceholderText("Automatic (bundled copy, PATH, or default install folder)")
        browse_exe = QPushButton("Browse...")
        browse_exe.clicked.connect(self._browse_exe)
        row = QHBoxLayout()
        row.addWidget(self.exe_edit, 1)
        row.addWidget(browse_exe)
        form.addRow("Tesseract program", row)
        self.tess_edit = QLineEdit(s.tessdata_dir)
        self.tess_edit.setPlaceholderText("Automatic")
        browse_dir = QPushButton("Browse...")
        browse_dir.clicked.connect(self._browse_tessdata)
        row2 = QHBoxLayout()
        row2.addWidget(self.tess_edit, 1)
        row2.addWidget(browse_dir)
        form.addRow("tessdata folder", row2)
        v.addLayout(form)
        buttons = QHBoxLayout()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self._refresh_engine)
        open_dir = QPushButton("Open tessdata folder")
        open_dir.clicked.connect(self._open_tessdata)
        buttons.addWidget(refresh)
        buttons.addWidget(open_dir)
        buttons.addStretch(1)
        v.addLayout(buttons)
        self.engine_status = QLabel()
        self.engine_status.setWordWrap(True)
        self.engine_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.engine_status)
        help_view = QTextBrowser()
        help_view.setHtml(OFFLINE_HELP)
        help_view.setOpenLinks(False)
        v.addWidget(help_view, 1)
        self._show_engine_status()
        return w

    # ------------------------------------------------------------ engine helpers
    def _show_engine_status(self) -> None:
        e = self._engine
        if not e.available:
            self.engine_status.setText("<b>Tesseract not found.</b> Install it or choose tesseract.exe above.")
            return
        langs = ", ".join(e.installed_languages()) or "none"
        self.engine_status.setText(
            f"<b>{e.version()}</b><br>Program: {e.exe}<br>tessdata: {e.tessdata or 'Tesseract default'}"
            f"<br>Installed language data: {langs}")

    def _refresh_engine(self) -> None:
        exe = locate_tesseract(self.exe_edit.text().strip())
        self._engine = TesseractEngine(exe, locate_tessdata(exe, self.tess_edit.text().strip()))
        self._src = self._collect(strict=False) or self._src
        self._fill_languages()
        self._show_engine_status()

    def _browse_exe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select the Tesseract program", self.exe_edit.text() or str(Path.home()))
        if path:
            self.exe_edit.setText(path)
            self._refresh_engine()

    def _browse_tessdata(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Select the tessdata folder", self.tess_edit.text() or str(Path.home()))
        if path:
            self.tess_edit.setText(path)
            self._refresh_engine()

    def _open_tessdata(self) -> None:
        folder = self._engine.tessdata
        if folder and folder.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        else:
            self._show_error("The tessdata folder is not known yet. Choose it with Browse...")

    # ------------------------------------------------------------ collecting values
    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.show()

    def _collect(self, strict: bool = True) -> Settings | None:
        s = self._src.copy()
        s.theme = self.theme.currentData()
        s.auto_copy = self.auto_copy.isChecked()
        s.capture_hide_window = self.hide_on_capture.isChecked()
        s.raise_after_capture = self.raise_after.isChecked()
        s.history_enabled = self.history_enabled.isChecked()
        s.history_limit = self.history_limit.value()
        s.psm = self.psm.currentData()
        s.ocr_timeout = self.timeout.value()
        s.output_join_lines = self.join_lines.isChecked()
        s.output_collapse_blank_lines = self.collapse.isChecked()
        s.output_strip_trailing_spaces = self.strip.isChecked()
        s.output_preserve_spacing = self.preserve.isChecked()
        checked = [self.lang_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.lang_list.count())
                   if self.lang_list.item(i).checkState() == Qt.CheckState.Checked]
        if self.lang_list.count():
            if not checked and strict:
                self._show_error("Select at least one OCR language.")
                return None
            if checked:
                s.language = "+".join(checked)
        s.preprocess_enabled = self.pp_enabled.isChecked()
        s.grayscale = self.gray.isChecked()
        s.auto_invert = self.invert.isChecked()
        s.denoise = self.denoise.isChecked()
        s.sharpen = self.sharpen.isChecked()
        s.deskew = self.deskew.isChecked()
        s.auto_orientation = self.orient.isChecked()
        s.binarize = self.binarize.currentData()
        s.upscale = self.upscale.currentData()
        s.tesseract_path = self.exe_edit.text().strip()
        s.tessdata_dir = self.tess_edit.text().strip()
        s.global_hotkey_enabled = self.hotkey_enabled.isChecked()
        s.capture_hotkey = self.hotkey.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
        s.shortcuts = {k: e.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
                       for k, e in self._shortcut_edits.items()}
        return s.validated()

    def _accept(self) -> None:
        self.error_label.hide()
        s = self._collect()
        if s is None:
            return
        if s.global_hotkey_enabled:
            try:
                to_pynput(s.capture_hotkey)
            except ValueError as exc:
                self._show_error(f"Capture shortcut: {exc}")
                return
        used = [v for v in s.shortcuts.values() if v]
        if len(used) != len(set(used)) or (s.capture_hotkey in used):
            self._show_error("Two actions share the same shortcut. Please make them unique.")
            return
        if any(not v for v in s.shortcuts.values()):
            self._show_error("Every in-app action needs a shortcut (use Restore default shortcuts).")
            return
        self.result_settings = s
        self.accept()
