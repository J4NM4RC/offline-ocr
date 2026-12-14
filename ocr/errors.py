"""OCR error types. Messages are written to be shown directly to the user."""


class OcrError(Exception):
    """Base class for all OCR failures."""


class TesseractNotFoundError(OcrError):
    def __init__(self, detail: str = ""):
        msg = (
            "The Tesseract OCR engine was not found. Install Tesseract (or point the app to "
            "tesseract.exe under Settings > Engine), then try again."
        )
        super().__init__(f"{msg} {detail}".strip())


class LanguageDataMissingError(OcrError):
    def __init__(self, missing: list[str], tessdata_dir: str | None):
        self.missing = missing
        self.tessdata_dir = tessdata_dir
        where = f" in '{tessdata_dir}'" if tessdata_dir else ""
        files = ", ".join(f"{m}.traineddata" for m in missing)
        super().__init__(
            f"Language data not installed: {', '.join(missing)}. Copy {files} into the tessdata "
            f"folder{where} (see Settings > Engine for offline instructions) or choose another language."
        )


class OcrCancelled(OcrError):
    def __init__(self):
        super().__init__("OCR was cancelled.")


class OcrTimeoutError(OcrError):
    def __init__(self, seconds: int):
        super().__init__(
            f"OCR took longer than {seconds} seconds and was stopped. Try a smaller image or "
            "raise the timeout in Settings > OCR."
        )
