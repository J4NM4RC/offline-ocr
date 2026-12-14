import pytest
from PIL import Image

from image_processing.loader import ImageLoadError, is_supported_path, load_image


@pytest.mark.parametrize("ext", ["png", "jpg", "jpeg", "bmp", "tif", "tiff"])
def test_loads_supported_formats(tmp_path, ext):
    path = tmp_path / f"pic.{ext}"
    fmt = {"jpg": "JPEG", "jpeg": "JPEG", "tif": "TIFF", "tiff": "TIFF"}.get(ext, ext.upper())
    Image.new("RGB", (64, 32), "white").save(path, format=fmt)
    img = load_image(path)
    assert img.size == (64, 32) and img.mode in ("RGB", "L")


def test_rgba_is_flattened_onto_white(tmp_path):
    path = tmp_path / "t.png"
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(path)
    img = load_image(path)
    assert img.mode == "RGB" and img.getpixel((0, 0)) == (255, 255, 255)


def test_missing_file(tmp_path):
    with pytest.raises(ImageLoadError, match="does not exist"):
        load_image(tmp_path / "ghost.png")


def test_unsupported_extension(tmp_path):
    p = tmp_path / "notes.txt"
    p.write_text("hi")
    with pytest.raises(ImageLoadError, match="not a supported image type"):
        load_image(p)


def test_empty_file(tmp_path):
    p = tmp_path / "empty.png"
    p.write_bytes(b"")
    with pytest.raises(ImageLoadError, match="empty"):
        load_image(p)


def test_corrupt_image(tmp_path):
    p = tmp_path / "bad.png"
    p.write_bytes(b"this is definitely not a png file")
    with pytest.raises(ImageLoadError, match="damaged or is not a valid image"):
        load_image(p)


def test_truncated_image(tmp_path):
    good = tmp_path / "ok.png"
    Image.new("RGB", (300, 300), "red").save(good)
    bad = tmp_path / "cut.png"
    bad.write_bytes(good.read_bytes()[:100])
    with pytest.raises(ImageLoadError):
        load_image(bad)


def test_directory_is_rejected(tmp_path):
    d = tmp_path / "folder.png"
    d.mkdir()
    with pytest.raises(ImageLoadError, match="not a file"):
        load_image(d)


def test_is_supported_path():
    assert is_supported_path("A.PNG") and is_supported_path("x.tiff") and not is_supported_path("x.gif")
