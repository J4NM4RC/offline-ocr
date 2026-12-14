"""Safe image loading and validation (local files only)."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

SUPPORTED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff")
FILE_DIALOG_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)"
MAX_PIXELS = 200_000_000  # refuse absurdly large images instead of exhausting memory


class ImageLoadError(Exception):
    """Raised with a message that is safe to show directly to the user."""


def is_supported_path(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_EXTENSIONS


def normalize_mode(img: Image.Image) -> Image.Image:
    """Return an RGB or L image (flattening transparency onto white)."""
    if img.mode in ("RGB", "L"):
        return img
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(background, rgba).convert("RGB")
    if img.mode in ("I;16", "I;16B", "I;16L", "I"):
        # scale 16-bit data down to 8-bit
        return img.point(lambda v: v / 256).convert("L") if img.mode.startswith("I;16") else img.convert("L")
    if img.mode == "1":
        return img.convert("L")
    return img.convert("RGB")


def load_image(path: str | Path) -> Image.Image:
    """Validate and load an image. Only the first frame of multi-page files is used."""
    p = Path(path)
    if not p.exists():
        raise ImageLoadError(f"The file '{p.name}' does not exist.")
    if not p.is_file():
        raise ImageLoadError(f"'{p.name}' is not a file.")
    if not is_supported_path(p):
        supported = ", ".join(e.lstrip(".").upper() for e in SUPPORTED_EXTENSIONS)
        raise ImageLoadError(f"'{p.name}' is not a supported image type. Supported: {supported}.")
    try:
        size = p.stat().st_size
    except OSError as exc:
        raise ImageLoadError(f"'{p.name}' cannot be read: {exc.strerror or exc}") from exc
    if size == 0:
        raise ImageLoadError(f"'{p.name}' is empty (0 bytes).")
    try:
        with Image.open(p) as probe:
            width, height = probe.size
            probe.verify()
        if width * height > MAX_PIXELS:
            raise ImageLoadError(
                f"'{p.name}' is too large ({width}x{height} pixels). Please use a smaller image."
            )
        with Image.open(p) as img:
            img.seek(0)
            img.load()
            img = ImageOps.exif_transpose(img)
            result = normalize_mode(img)
            return result.copy() if result is img else result
    except ImageLoadError:
        raise
    except PermissionError as exc:
        raise ImageLoadError(f"Permission denied while reading '{p.name}'.") from exc
    except (UnidentifiedImageError, Image.DecompressionBombError, SyntaxError, ValueError, EOFError) as exc:
        raise ImageLoadError(
            f"'{p.name}' is damaged or is not a valid image and could not be opened."
        ) from exc
    except OSError as exc:
        raise ImageLoadError(f"'{p.name}' could not be read: {exc.strerror or exc}") from exc
    except MemoryError as exc:
        raise ImageLoadError(f"Not enough memory to open '{p.name}'.") from exc
