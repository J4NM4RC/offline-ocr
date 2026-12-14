"""Optional image preprocessing to improve OCR accuracy (Pillow in, Pillow out)."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from image_processing.loader import normalize_mode


@dataclass(frozen=True)
class PreprocessOptions:
    enabled: bool = True
    grayscale: bool = True
    denoise: bool = False
    binarize: str = "none"      # none | otsu | adaptive
    sharpen: bool = False
    upscale: str = "auto"       # off | auto | 2x | 3x
    deskew: bool = False
    auto_invert: bool = True
    rotation: int = 0           # clockwise degrees, multiple of 90 (manual rotation)
    max_side: int = 9000        # larger images are scaled down to keep OCR responsive


# ---------------------------------------------------------------- conversions
def pil_to_cv(img: Image.Image) -> np.ndarray:
    img = normalize_mode(img)
    arr = np.asarray(img)
    if arr.ndim == 3:
        return np.ascontiguousarray(arr[:, :, ::-1])  # RGB -> BGR
    return np.ascontiguousarray(arr)


def cv_to_pil(arr: np.ndarray) -> Image.Image:
    if arr.ndim == 2:
        return Image.fromarray(arr, mode="L")
    return Image.fromarray(np.ascontiguousarray(arr[:, :, ::-1]), mode="RGB")


def _to_gray(arr: np.ndarray) -> np.ndarray:
    return arr if arr.ndim == 2 else cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)


# ---------------------------------------------------------------- geometry
def rotate_quarter_turns(arr: np.ndarray, degrees_cw: int) -> np.ndarray:
    degrees = degrees_cw % 360
    if degrees == 0:
        return arr
    code = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}.get(degrees)
    if code is None:
        raise ValueError("rotation must be a multiple of 90 degrees")
    return cv2.rotate(arr, code)


def rotate_pil_clockwise(img: Image.Image, degrees_cw: int) -> Image.Image:
    return cv_to_pil(rotate_quarter_turns(pil_to_cv(img), degrees_cw))


def rotate_image(arr: np.ndarray, angle: float, expand: bool = True,
                 border: int = cv2.BORDER_REPLICATE) -> np.ndarray:
    """Rotate by `angle` degrees (positive = counter-clockwise, OpenCV convention)."""
    h, w = arr.shape[:2]
    center = (w / 2.0, h / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    if expand:
        cos, sin = abs(matrix[0, 0]), abs(matrix[0, 1])
        new_w, new_h = int(h * sin + w * cos), int(h * cos + w * sin)
        matrix[0, 2] += new_w / 2.0 - center[0]
        matrix[1, 2] += new_h / 2.0 - center[1]
    else:
        new_w, new_h = w, h
    return cv2.warpAffine(arr, matrix, (new_w, new_h), flags=cv2.INTER_CUBIC, borderMode=border)


def estimate_skew_angle(gray: np.ndarray, max_angle: float = 15.0) -> float:
    """Angle (degrees, OpenCV convention) that must be passed to rotate_image to straighten text.

    Uses the projection-profile method: the correct angle maximises the contrast between
    text lines and the gaps between them.
    """
    gray = _to_gray(gray)
    h, w = gray.shape
    longest = max(h, w)
    if longest > 800:
        scale = 800.0 / longest
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    if np.count_nonzero(bw) > bw.size / 2:       # foreground should be the minority
        bw = cv2.bitwise_not(bw)
    if np.count_nonzero(bw) < 50:
        return 0.0

    def score(angle: float) -> float:
        rotated = rotate_image(bw, angle, expand=False, border=cv2.BORDER_CONSTANT)
        profile = rotated.sum(axis=1, dtype=np.float64)
        return float(np.sum(np.diff(profile) ** 2))

    coarse = max(np.arange(-max_angle, max_angle + 0.01, 1.0), key=score)
    fine = max(np.arange(coarse - 1.0, coarse + 1.01, 0.25), key=score)
    return float(fine)


# ---------------------------------------------------------------- steps
def upscale_factor(width: int, height: int, mode: str) -> float:
    if mode == "2x":
        return 2.0
    if mode == "3x":
        return 3.0
    if mode == "auto":
        longest = max(width, height)
        if longest < 800:
            return 3.0
        if longest < 1600:
            return 2.0
    return 1.0


def _limit_side(arr: np.ndarray, max_side: int) -> np.ndarray:
    h, w = arr.shape[:2]
    longest = max(h, w)
    if longest <= max_side:
        return arr
    scale = max_side / longest
    return cv2.resize(arr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)


def _denoise(arr: np.ndarray) -> np.ndarray:
    h, w = arr.shape[:2]
    if h * w > 4_000_000:                       # NL-means is too slow on very large images
        return cv2.medianBlur(arr, 3)
    if arr.ndim == 2:
        return cv2.fastNlMeansDenoising(arr, None, 10, 7, 21)
    return cv2.fastNlMeansDenoisingColored(arr, None, 10, 10, 7, 21)


def _sharpen(arr: np.ndarray) -> np.ndarray:
    blurred = cv2.GaussianBlur(arr, (0, 0), 1.2)
    return cv2.addWeighted(arr, 1.6, blurred, -0.6, 0)


def _binarize(gray: np.ndarray, mode: str) -> np.ndarray:
    if mode == "otsu":
        return cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    block = max(15, int(min(gray.shape[:2]) / 25)) | 1
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, 10)


def preprocess(image: Image.Image, opts: PreprocessOptions) -> Image.Image:
    """Apply the selected steps. With opts.enabled False only manual rotation is applied."""
    arr = pil_to_cv(image)
    if opts.rotation % 360:
        arr = rotate_quarter_turns(arr, opts.rotation)
    if not opts.enabled:
        return cv_to_pil(arr)

    arr = _limit_side(arr, opts.max_side)
    h, w = arr.shape[:2]
    factor = upscale_factor(w, h, opts.upscale)
    if factor > 1.0:
        factor = min(factor, opts.max_side / max(h, w))
        if factor > 1.0:
            arr = cv2.resize(arr, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)

    if opts.grayscale or opts.binarize != "none":
        arr = _to_gray(arr)
        if opts.auto_invert and float(arr.mean()) < 110:   # light text on dark background
            arr = cv2.bitwise_not(arr)
    if opts.denoise:
        arr = _denoise(arr)
    if opts.deskew:
        angle = estimate_skew_angle(arr)
        if abs(angle) >= 0.2:
            arr = rotate_image(arr, angle)
    if opts.sharpen:
        arr = _sharpen(arr)
    if opts.binarize != "none":
        arr = _binarize(_to_gray(arr), opts.binarize)
    return cv_to_pil(arr)
