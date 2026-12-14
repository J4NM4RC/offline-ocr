from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_FONT_CANDIDATES = [
    "DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf", "Arial.ttf",
]


def get_font(size: int):
    for name in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def make_text_image(lines, size=(1000, None), font_size=36, fg="black", bg="white", line_gap=1.8):
    font = get_font(font_size)
    height = size[1] or int(font_size * line_gap * len(lines) + 60)
    img = Image.new("RGB", (size[0], height), bg)
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        draw.text((30, 30 + int(i * font_size * line_gap)), line, font=font, fill=fg)
    return img


PARAGRAPH = [
    "Optical character recognition converts images of printed",
    "text into editable digital text. This application works",
    "completely offline and never sends any data to a server.",
    "Every image is processed locally on your own computer,",
    "which protects privacy and keeps your documents safe.",
    "Screenshots are analysed in memory and then discarded.",
]
