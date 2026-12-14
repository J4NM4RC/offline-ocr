"""Full-screen drag-to-select overlay. Esc or right-click cancels."""
from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from screen_capture.capture import ScreenShot

MIN_SELECTION = 8  # logical pixels; smaller drags are ignored


def selection_to_image_rect(sel: QRect, widget_size: tuple[int, int], image_size: tuple[int, int]) -> QRect:
    """Map a selection in widget (logical) pixels to the screenshot's physical pixels."""
    sx = image_size[0] / max(1, widget_size[0])
    sy = image_size[1] / max(1, widget_size[1])
    rect = QRect(round(sel.x() * sx), round(sel.y() * sy), round(sel.width() * sx), round(sel.height() * sy))
    return rect.intersected(QRect(0, 0, image_size[0], image_size[1]))


class _Overlay(QWidget):
    selected = Signal(QImage)
    cancelled = Signal()

    def __init__(self, shot: ScreenShot):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint)
        self._shot = shot
        self._origin: QPoint | None = None
        self._sel: QRect | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setWindowTitle("Select text area")

    # -- painting
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(self.rect(), self._shot.image)
        dim = QColor(0, 0, 0, 120)
        if self._sel is not None and not self._sel.isNull():
            full = QPainterPath()
            full.addRect(QRectF(self.rect()))
            hole = QPainterPath()
            hole.addRect(QRectF(self._sel))
            p.fillPath(full.subtracted(hole), dim)
            p.setPen(QPen(QColor("#4c8dff"), 2))
            p.drawRect(self._sel)
            phys = selection_to_image_rect(self._sel, (self.width(), self.height()),
                                           (self._shot.image.width(), self._shot.image.height()))
            self._label(p, f"{phys.width()} x {phys.height()} px", self._sel.bottomLeft() + QPoint(0, 6))
        else:
            p.fillRect(self.rect(), dim)
            self._label(p, "Drag to select the text area  -  Esc or right-click to cancel",
                        QPoint(self.width() // 2 - 190, 24))

    def _label(self, p: QPainter, text: str, pos: QPoint):
        font = QFont(self.font())
        font.setPointSize(10)
        p.setFont(font)
        metrics = p.fontMetrics()
        w, h = metrics.horizontalAdvance(text) + 16, metrics.height() + 8
        x = min(max(0, pos.x()), max(0, self.width() - w))
        y = pos.y() if pos.y() + h < self.height() else max(0, pos.y() - h - 12)
        p.fillRect(QRect(x, y, w, h), QColor(20, 22, 28, 220))
        p.setPen(QColor("white"))
        p.drawText(QRect(x, y, w, h), Qt.AlignmentFlag.AlignCenter, text)

    # -- input
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            self.cancelled.emit()
        elif e.button() == Qt.MouseButton.LeftButton:
            self._origin = e.position().toPoint()
            self._sel = QRect(self._origin, self._origin)
            self.update()

    def mouseMoveEvent(self, e):
        if self._origin is not None:
            pos = e.position().toPoint()
            self._sel = QRect(min(self._origin.x(), pos.x()), min(self._origin.y(), pos.y()),
                              abs(pos.x() - self._origin.x()), abs(pos.y() - self._origin.y()))
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._origin is None:
            return
        sel = self._sel or QRect()
        self._origin = None
        if sel.width() < MIN_SELECTION or sel.height() < MIN_SELECTION:
            self._sel = None
            self.update()
            return
        rect = selection_to_image_rect(sel, (self.width(), self.height()),
                                       (self._shot.image.width(), self._shot.image.height()))
        if rect.isEmpty():
            self._sel = None
            self.update()
            return
        self.selected.emit(self._shot.image.copy(rect))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        else:
            super().keyPressEvent(e)


class RegionSelector(QObject):
    region_selected = Signal(QImage)
    cancelled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._overlays: list[_Overlay] = []

    @property
    def active(self) -> bool:
        return bool(self._overlays)

    def start(self, shots: list[ScreenShot]) -> None:
        if self.active:
            return
        cursor = QCursor.pos()
        focus_target = None
        for shot in shots:
            ov = _Overlay(shot)
            ov.setScreen(shot.screen)
            ov.setGeometry(shot.screen.geometry())
            ov.selected.connect(self._on_selected)
            ov.cancelled.connect(self._on_cancelled)
            self._overlays.append(ov)
            if shot.screen.geometry().contains(cursor) or focus_target is None:
                focus_target = ov
        for ov in self._overlays:
            ov.show()
            ov.raise_()
        if focus_target is not None:
            focus_target.activateWindow()
            focus_target.setFocus()

    def _close_all(self) -> None:
        overlays, self._overlays = self._overlays, []
        for ov in overlays:
            try:
                ov.close()
            except RuntimeError:
                pass

    def _on_selected(self, image: QImage) -> None:
        self._close_all()
        self.region_selected.emit(image)

    def _on_cancelled(self) -> None:
        self._close_all()
        self.cancelled.emit()
