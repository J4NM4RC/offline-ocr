import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from screen_capture.capture import ScreenShot
from screen_capture.selector import RegionSelector, selection_to_image_rect
from services.hotkey import to_pynput
from services.qt_images import pil_to_qimage, qimage_to_pil


@pytest.mark.parametrize("seq,expected", [
    ("Ctrl+Shift+O", "<ctrl>+<shift>+o"), ("Alt+F9", "<alt>+<f9>"), ("F8", "<f8>"),
    ("Ctrl+Space", "<ctrl>+<space>"), ("Meta+Shift+T", "<cmd>+<shift>+t"),
])
def test_to_pynput_valid(seq, expected):
    assert to_pynput(seq) == expected


@pytest.mark.parametrize("seq", ["", "O", "Ctrl", "Ctrl+Shift", "Ctrl+A+B", "Ctrl+Banana"])
def test_to_pynput_invalid(seq):
    with pytest.raises(ValueError):
        to_pynput(seq)


def test_selection_scaling_for_hidpi():
    rect = selection_to_image_rect(QRect(10, 20, 100, 50), (800, 600), (1600, 1200))
    assert rect == QRect(20, 40, 200, 100)
    clipped = selection_to_image_rect(QRect(700, 500, 400, 400), (800, 600), (800, 600))
    assert clipped == QRect(700, 500, 100, 100)


def test_pil_qimage_roundtrip(qapp):
    from PIL import Image
    img = Image.new("RGB", (30, 20), (10, 120, 250))
    back = qimage_to_pil(pil_to_qimage(img))
    assert back.size == (30, 20) and back.getpixel((5, 5)) == (10, 120, 250)


def _shot(qapp):
    image = QImage(400, 300, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    return ScreenShot(qapp.primaryScreen(), image)


def test_region_selector_drag_returns_cropped_image(qapp):
    selector = RegionSelector()
    got = []
    selector.region_selected.connect(got.append)
    selector.start([_shot(qapp)])
    overlay = selector._overlays[0]
    overlay.resize(400, 300)
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(50, 40))
    QTest.mouseMove(overlay, QPoint(150, 120))
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(150, 120))
    assert len(got) == 1 and (got[0].width(), got[0].height()) == (100, 80)
    assert not selector.active


def test_region_selector_escape_cancels(qapp):
    selector = RegionSelector()
    cancelled = []
    selector.cancelled.connect(lambda: cancelled.append(True))
    selector.start([_shot(qapp)])
    QTest.keyClick(selector._overlays[0], Qt.Key.Key_Escape)
    assert cancelled and not selector.active


def test_region_selector_ignores_tiny_drag_and_right_click_cancels(qapp):
    selector = RegionSelector()
    got, cancelled = [], []
    selector.region_selected.connect(got.append)
    selector.cancelled.connect(lambda: cancelled.append(True))
    selector.start([_shot(qapp)])
    overlay = selector._overlays[0]
    QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
    assert not got and selector.active
    QTest.mouseClick(overlay, Qt.MouseButton.RightButton, pos=QPoint(10, 10))
    assert cancelled and not selector.active
