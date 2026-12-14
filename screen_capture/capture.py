"""Local screen grabbing: MSS first, Qt's own grabber as a fallback. Nothing leaves the machine."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QGuiApplication, QImage, QScreen


class ScreenCaptureError(Exception):
    """Message is safe to show to the user."""


@dataclass
class ScreenShot:
    screen: QScreen
    image: QImage      # physical pixels of that screen


def _looks_blank(img: QImage) -> bool:
    if img.isNull() or img.width() == 0 or img.height() == 0:
        return True
    # sample a sparse grid; a fully black grab usually means a permission/compositor restriction
    step_x, step_y = max(1, img.width() // 16), max(1, img.height() // 16)
    for y in range(0, img.height(), step_y):
        for x in range(0, img.width(), step_x):
            if img.pixelColor(x, y).lightness() > 0:
                return False
    return True


def _grab_with_mss(screens: list[QScreen]) -> list[ScreenShot] | None:
    try:
        import mss
    except Exception:
        return None
    try:
        with mss.mss() as sct:
            monitors = list(sct.monitors[1:])
            if not monitors or len(monitors) != len(screens):
                return None
            remaining = list(range(len(monitors)))
            shots: list[ScreenShot] = []
            # match each Qt screen to the MSS monitor with the same physical size (left-to-right on ties)
            for screen in sorted(screens, key=lambda s: s.geometry().x()):
                dpr = screen.devicePixelRatio()
                want = (round(screen.geometry().width() * dpr), round(screen.geometry().height() * dpr))
                pick = next((i for i in sorted(remaining, key=lambda i: monitors[i]["left"])
                             if (monitors[i]["width"], monitors[i]["height"]) == want), None)
                if pick is None:
                    return None
                remaining.remove(pick)
                raw = sct.grab(monitors[pick])
                image = QImage(bytes(raw.bgra), raw.width, raw.height, raw.width * 4,
                               QImage.Format.Format_RGB32).copy()
                shots.append(ScreenShot(screen, image))
            return shots
    except Exception:
        return None


def _grab_with_qt(screens: list[QScreen]) -> list[ScreenShot]:
    shots = []
    for screen in screens:
        pix = screen.grabWindow(0)
        if not pix.isNull():
            shots.append(ScreenShot(screen, pix.toImage().convertToFormat(QImage.Format.Format_RGB32)))
    return shots


def grab_all_screens() -> list[ScreenShot]:
    screens = QGuiApplication.screens()
    if not screens:
        raise ScreenCaptureError("No display was found.")
    shots = _grab_with_mss(screens)
    if not shots or all(_looks_blank(s.image) for s in shots):
        shots = _grab_with_qt(screens)
    if not shots or all(_looks_blank(s.image) for s in shots):
        raise ScreenCaptureError(
            "The screen could not be captured. On macOS grant Screen Recording permission to this "
            "app; on Linux Wayland sessions screen capture is restricted by design - use an X11 "
            "session or open a screenshot file instead.")
    return shots
