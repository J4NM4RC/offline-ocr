"""Small reusable widgets: image preview with drag-and-drop, toast, notice bar, editor."""
from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy,
                               QToolButton, QWidget)

from services.qt_images import pil_to_qimage

PREVIEW_MAX_SIDE = 2400


class ImageView(QWidget):
    """Scaled, aspect-preserving preview with an empty state. Clicking the empty state asks to open a file."""
    open_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self._base: QPixmap | None = None
        self._rotation = 0
        self.setMinimumSize(240, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Image preview")

    def set_rotation(self, degrees_cw: int) -> None:
        """Rotate the preview only (the OCR pipeline applies its own rotation to the real pixels)."""
        self._rotation = degrees_cw % 360
        self._apply_rotation()

    def _apply_rotation(self) -> None:
        if self._base is None:
            self._pixmap = None
        elif self._rotation:
            self._pixmap = self._base.transformed(QTransform().rotate(self._rotation),
                                                  Qt.TransformationMode.SmoothTransformation)
        else:
            self._pixmap = self._base
        self.setCursor(Qt.CursorShape.ArrowCursor if self._pixmap else Qt.CursorShape.PointingHandCursor)
        self.update()

    def set_image(self, img: Image.Image | None, rotation: int = 0) -> None:
        self._rotation = rotation % 360
        if img is None:
            self._base = None
        else:
            longest = max(img.size)
            if longest > PREVIEW_MAX_SIDE:
                scale = PREVIEW_MAX_SIDE / longest
                img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.BILINEAR)
            self._base = QPixmap.fromImage(pil_to_qimage(img))
        self._apply_rotation()

    @property
    def has_image(self) -> bool:
        return self._pixmap is not None

    def mouseReleaseEvent(self, event):
        if self._pixmap is None and event.button() == Qt.MouseButton.LeftButton:
            self.open_requested.emit()

    def keyPressEvent(self, event):
        if self._pixmap is None and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.open_requested.emit()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pal = self.palette()
        area = self.rect().adjusted(12, 12, -12, -12)
        if self._pixmap is None:
            pen = QPen(pal.color(self.palette().ColorRole.Mid), 2, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(area, 12, 12)
            muted = pal.color(self.palette().ColorRole.PlaceholderText)
            p.setPen(pal.color(self.palette().ColorRole.Text))
            title = QFont(self.font())
            title.setPixelSize(18)
            title.setBold(True)
            p.setFont(title)
            p.drawText(area.adjusted(0, 0, 0, -20), Qt.AlignmentFlag.AlignCenter, "Drop an image here")
            p.setPen(muted)
            p.setFont(self.font())
            p.drawText(area.adjusted(0, 40, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                       "or click to browse  -  PNG, JPG, BMP, TIFF\nUse Capture Screen to read text from your display")
            return
        scaled = self._pixmap.size().scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
        target = QRect(QPoint(area.x() + (area.width() - scaled.width()) // 2,
                              area.y() + (area.height() - scaled.height()) // 2), scaled)
        p.fillRect(target, QColor("white"))
        p.drawPixmap(target, self._pixmap)
        p.setPen(QPen(pal.color(self.palette().ColorRole.Mid), 1))
        p.drawRect(target.adjusted(0, 0, -1, -1))


class Toast(QLabel):
    """Subtle, non-blocking confirmation shown at the top centre of its parent."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAccessibleName("Notification")
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text: str, ms: int = 1800) -> None:
        self.setText(text)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._timer.start(ms)

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is not None:
            self.move((parent.width() - self.width()) // 2, 10)


class NoticeBar(QFrame):
    """Inline warning/error banner with an optional action button (replaces modal dialogs)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Notice")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 8, 8)
        self._label = QLabel()
        self._label.setWordWrap(True)
        self._label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._action = QPushButton()
        self._action.hide()
        self.close_btn = QToolButton()
        self.close_btn.setProperty("variant", "flat")
        self.close_btn.setToolTip("Dismiss")
        self.close_btn.setAccessibleName("Dismiss message")
        self.close_btn.clicked.connect(self.hide)
        lay.addWidget(self._label, 1)
        lay.addWidget(self._action)
        lay.addWidget(self.close_btn)
        self._callback = None
        self._action.clicked.connect(lambda: self._callback and self._callback())
        self.hide()

    def show_message(self, text: str, action_text: str = "", callback=None) -> None:
        self._label.setText(text)
        self._callback = callback
        self._action.setVisible(bool(action_text))
        self._action.setText(action_text)
        self.show()

    @property
    def message(self) -> str:
        return self._label.text()


class EditorEdit(QPlainTextEdit):
    """Result editor. File drops are left for the main window to handle instead of pasting paths."""

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.ignore()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.ignore()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            e.ignore()
        else:
            super().dropEvent(e)

    def replace_all_text(self, text: str) -> None:
        """Replace the content while keeping undo history (Ctrl+Z restores the previous text)."""
        from PySide6.QtGui import QTextCursor
        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        if text:
            cursor.insertText(text)
        else:
            cursor.removeSelectedText()
        cursor.endEditBlock()
        self.moveCursor(QTextCursor.MoveOperation.Start)
