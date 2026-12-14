import numpy as np
from PIL import Image

from image_processing.preprocess import (PreprocessOptions, estimate_skew_angle, pil_to_cv, preprocess,
                                         rotate_pil_clockwise, upscale_factor)
from tests.helpers import PARAGRAPH, make_text_image


def _img():
    return make_text_image(["Hello preprocessing", "second line of text"], size=(500, 200), font_size=28)


def test_disabled_returns_original_pixels():
    img = _img()
    out = preprocess(img, PreprocessOptions(enabled=False))
    assert out.size == img.size and out.mode == "RGB"
    assert np.array_equal(np.asarray(out), np.asarray(img))


def test_grayscale_mode():
    out = preprocess(_img(), PreprocessOptions(grayscale=True, upscale="off"))
    assert out.mode == "L"


def test_otsu_and_adaptive_produce_binary_images():
    for mode in ("otsu", "adaptive"):
        out = preprocess(_img(), PreprocessOptions(binarize=mode, upscale="off"))
        assert set(np.unique(np.asarray(out))) <= {0, 255}


def test_auto_upscale_only_small_images():
    assert upscale_factor(400, 100, "auto") == 3.0
    assert upscale_factor(1200, 800, "auto") == 2.0
    assert upscale_factor(3000, 2000, "auto") == 1.0
    out = preprocess(_img(), PreprocessOptions(upscale="auto"))
    assert out.width == 1500                   # 500 px wide -> 3x


def test_manual_rotation_swaps_dimensions():
    img = _img()
    out = preprocess(img, PreprocessOptions(enabled=False, rotation=90))
    assert out.size == (img.height, img.width)
    assert rotate_pil_clockwise(img, 180).size == img.size


def test_clockwise_rotation_direction():
    img = Image.new("RGB", (40, 20), "white")
    img.putpixel((0, 0), (255, 0, 0))                     # top-left marker
    rotated = rotate_pil_clockwise(img, 90)
    assert rotated.getpixel((19, 0)) == (255, 0, 0)       # top-left moves to top-right


def test_dark_background_is_inverted():
    dark = make_text_image(["Light text on dark"], size=(500, 100), font_size=30, fg="white", bg="black")
    out = preprocess(dark, PreprocessOptions(grayscale=True, upscale="off"))
    assert np.asarray(out).mean() > 128


def test_denoise_and_sharpen_run():
    rng = np.random.default_rng(0)
    arr = np.asarray(_img().convert("L")).astype(np.int16) + rng.normal(0, 25, (200, 500)).astype(np.int16)
    noisy = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    out = preprocess(noisy, PreprocessOptions(denoise=True, sharpen=True, upscale="off"))
    assert out.size == noisy.size
    assert np.asarray(out).std() > 0


def test_deskew_straightens_tilted_text():
    page = make_text_image(PARAGRAPH, size=(1000, 560), font_size=30)
    tilted = page.rotate(7, resample=Image.BICUBIC, expand=True, fillcolor="white")
    before = abs(estimate_skew_angle(pil_to_cv(tilted)))
    assert before > 5
    fixed = preprocess(tilted, PreprocessOptions(deskew=True, upscale="off"))
    after = abs(estimate_skew_angle(pil_to_cv(fixed)))
    assert after < 1.0


def test_handles_transparent_and_palette_images():
    rgba = Image.new("RGBA", (100, 50), (0, 0, 0, 0))
    assert preprocess(rgba, PreprocessOptions(upscale="off")).size == (100, 50)
    pal = Image.new("P", (100, 50))
    assert preprocess(pal, PreprocessOptions(upscale="off")).size == (100, 50)
