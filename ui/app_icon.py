"""Application icon drawn with Pillow (no binary assets to ship)."""
from __future__ import annotations

from PIL import Image, ImageDraw


def make_icon_image(size: int = 256) -> Image.Image:
    s = 4  # supersampling for smooth edges
    big = size * s
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, big - 1, big - 1), radius=int(big * 0.22), fill=(59, 110, 246, 255))
    m, arm, w = int(big * 0.2), int(big * 0.18), max(2, int(big * 0.045))
    x0, y0, x1, y1 = m, m, big - m, big - m
    white = (255, 255, 255, 255)
    for (cx, cy, dx, dy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        d.line((cx, cy, cx + dx * arm, cy), fill=white, width=w)
        d.line((cx, cy, cx, cy + dy * arm), fill=white, width=w)
    lx0, lx1 = int(big * 0.33), int(big * 0.67)
    for i, frac in enumerate((0.40, 0.50, 0.60)):
        y = int(big * frac)
        end = lx1 if i != 2 else int(big * 0.55)
        d.rounded_rectangle((lx0, y - w // 2, end, y + w // 2), radius=w // 2, fill=white)
    return img.resize((size, size), Image.LANCZOS)


def qt_app_icon():
    from PySide6.QtGui import QIcon, QPixmap
    from services.qt_images import pil_to_qimage
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(QPixmap.fromImage(pil_to_qimage(make_icon_image(size))))
    return icon
