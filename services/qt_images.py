"""Conversions between Pillow images and QImage."""
from __future__ import annotations

from PIL import Image
from PySide6.QtGui import QImage


def pil_to_qimage(img: Image.Image) -> QImage:
    rgba = img.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    return QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy()


def qimage_to_pil(qimg: QImage) -> Image.Image:
    conv = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h, bpl = conv.width(), conv.height(), conv.bytesPerLine()
    raw = bytes(conv.constBits())
    img = Image.frombuffer("RGBA", (w, h), raw, "raw", "RGBA", bpl, 1)
    return img.convert("RGB")
