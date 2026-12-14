"""High-level OCR pipeline: orientation -> preprocessing -> recognition -> formatting."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from PIL import Image

from image_processing.preprocess import PreprocessOptions, preprocess, rotate_pil_clockwise
from ocr.engine import TesseractEngine
from ocr.errors import OcrCancelled, TesseractNotFoundError
from ocr.postprocess import OutputOptions, format_text


@dataclass
class OcrRequest:
    image: Image.Image
    language: str = "eng"
    psm: int = 3
    timeout: int = 120
    preprocess: PreprocessOptions = field(default_factory=PreprocessOptions)
    auto_orientation: bool = False
    preserve_spacing: bool = False
    output: OutputOptions = field(default_factory=OutputOptions)


@dataclass
class OcrResult:
    text: str
    confidence: float | None
    processed_image: Image.Image
    duration: float
    language: str
    warnings: list[str] = field(default_factory=list)


def run_ocr(engine: TesseractEngine, request: OcrRequest, cancel: threading.Event | None = None,
            on_stage: Callable[[str], None] | None = None) -> OcrResult:
    started = time.monotonic()
    stage = on_stage or (lambda _msg: None)
    cancel = cancel or threading.Event()
    warnings: list[str] = []

    if not engine.available:
        raise TesseractNotFoundError()

    image = request.image
    if request.preprocess.enabled and request.auto_orientation:
        stage("Detecting orientation...")
        angle = engine.detect_orientation(image, cancel)
        if cancel.is_set():
            raise OcrCancelled()
        if angle is None:
            warnings.append("Orientation could not be detected (needs osd.traineddata and enough text).")
        elif angle:
            image = rotate_pil_clockwise(image, angle)

    stage("Preparing image...")
    processed = preprocess(image, request.preprocess)
    if cancel.is_set():
        raise OcrCancelled()

    stage("Recognizing text...")
    rec = engine.recognize(processed, request.language, request.psm, request.timeout,
                           request.preserve_spacing, cancel)
    if cancel.is_set():
        raise OcrCancelled()

    text = format_text(rec.text, request.output)
    if not text.strip():
        text = ""
        warnings.append("No text was detected. Try the preprocessing options, another page "
                        "segmentation mode, or a clearer image.")
    return OcrResult(text=text, confidence=rec.confidence, processed_image=processed,
                     duration=time.monotonic() - started, language=request.language, warnings=warnings)


def request_from_settings(settings, image: Image.Image, rotation: int = 0) -> OcrRequest:
    """Build an OcrRequest from a Settings snapshot (safe to call from any thread)."""
    return OcrRequest(
        image=image,
        language=settings.language,
        psm=settings.psm,
        timeout=settings.ocr_timeout,
        preprocess=PreprocessOptions(
            enabled=settings.preprocess_enabled, grayscale=settings.grayscale, denoise=settings.denoise,
            binarize=settings.binarize, sharpen=settings.sharpen, upscale=settings.upscale,
            deskew=settings.deskew, auto_invert=settings.auto_invert, rotation=rotation),
        auto_orientation=settings.auto_orientation,
        preserve_spacing=settings.output_preserve_spacing,
        output=OutputOptions(join_lines=settings.output_join_lines,
                             collapse_blank_lines=settings.output_collapse_blank_lines,
                             strip_trailing_spaces=settings.output_strip_trailing_spaces),
    )
