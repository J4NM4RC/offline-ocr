"""History page: browse, copy, reopen and delete saved OCR results."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QStackedLayout, QVBoxLayout, QWidget)

from services.history import HistoryError, HistoryStore


class HistoryPage(QWidget):
    reopen_requested = Signal(str)
    copy_requested = Signal(str)
    enabled_toggled = Signal(bool)
    error = Signal(str)

    def __init__(self, store: HistoryStore, enabled: bool, parent=None):
        super().__init__(parent)
        self._store = store
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        head = QHBoxLayout()
        title = QLabel("History")
        title.setObjectName("AppTitle")
        self.enable_box = QCheckBox("Save OCR results to a local history on this computer (text only)")
        self.enable_box.setChecked(enabled)
        self.enable_box.toggled.connect(self.enabled_toggled)
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.enable_box)
        root.addLayout(head)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search history...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        root.addWidget(self.search)

        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setProperty("muted", True)

        self.list = QListWidget()
        self.list.setAccessibleName("History entries")
        self.list.currentItemChanged.connect(self._on_select)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setAccessibleName("Selected history text")
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.list)
        splitter.addWidget(self.view)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 500])

        holder = QWidget()
        self.stack = QStackedLayout(holder)
        self.stack.addWidget(splitter)
        self.stack.addWidget(self.empty)
        root.addWidget(holder, 1)

        row = QHBoxLayout()
        self.copy_btn = QPushButton("Copy")
        self.reopen_btn = QPushButton("Reopen in editor")
        self.delete_btn = QPushButton("Delete")
        self.clear_btn = QPushButton("Clear all history")
        self.copy_btn.clicked.connect(lambda: self.copy_requested.emit(self.view.toPlainText()))
        self.reopen_btn.clicked.connect(lambda: self.reopen_requested.emit(self.view.toPlainText()))
        self.delete_btn.clicked.connect(self._delete_current)
        self.clear_btn.clicked.connect(self._clear_all)
        for b in (self.copy_btn, self.reopen_btn, self.delete_btn):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.clear_btn)
        root.addLayout(row)
        self.refresh()

    def set_enabled_state(self, enabled: bool) -> None:
        self.enable_box.blockSignals(True)
        self.enable_box.setChecked(enabled)
        self.enable_box.blockSignals(False)
        self.refresh()

    def refresh(self, *_args) -> None:
        self.list.clear()
        self.view.clear()
        try:
            entries = self._store.list(self.search.text().strip()) if self._store.path.exists() else []
        except HistoryError as exc:
            self.error.emit(str(exc))
            entries = []
        for e in entries:
            first = " ".join(e.text.split())[:70] or "(empty)"
            item = QListWidgetItem(f"{e.when}  -  {e.language}\n{first}")
            item.setData(Qt.ItemDataRole.UserRole, e.id)
            item.setData(Qt.ItemDataRole.UserRole + 1, e.text)
            self.list.addItem(item)
        has = bool(entries)
        if not has:
            if self.search.text().strip():
                self.empty.setText("No history entries match your search.")
            elif self.enable_box.isChecked():
                self.empty.setText("Nothing here yet. Recognized text will appear in this list.")
            else:
                self.empty.setText("History is turned off, so nothing is being stored.\n"
                                   "Tick the box above if you want to keep a local list of results.")
        self.stack.setCurrentIndex(0 if has else 1)
        for b in (self.copy_btn, self.reopen_btn, self.delete_btn):
            b.setEnabled(False)
        self.clear_btn.setEnabled(has or self._store.path.exists())
        if has:
            self.list.setCurrentRow(0)

    def _on_select(self, current: QListWidgetItem | None, _prev=None) -> None:
        text = current.data(Qt.ItemDataRole.UserRole + 1) if current else ""
        self.view.setPlainText(text or "")
        for b in (self.copy_btn, self.reopen_btn, self.delete_btn):
            b.setEnabled(current is not None)

    def _delete_current(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        try:
            self._store.delete(item.data(Qt.ItemDataRole.UserRole))
        except HistoryError as exc:
            self.error.emit(str(exc))
        self.refresh()

    def _clear_all(self) -> None:
        answer = QMessageBox.question(self, "Clear history", "Delete every saved OCR result? This cannot be undone.",
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                      QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self._store.clear()
        except HistoryError as exc:
            self.error.emit(str(exc))
        self.refresh()
