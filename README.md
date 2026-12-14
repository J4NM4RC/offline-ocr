# Offline OCR

This application was developed to address a recurring problem I encounter during webinars: capturing screenshots of the presenter's slides for later review, then manually retyping their content into notes. Offline OCR allows the user to select any region of the screen, or open a saved image, and receive editable text within seconds. The project was built with the assistance of Claude as a hands-on exercise in understanding how a desktop application is structured, from screen capture and image preprocessing to running Tesseract and building the PySide6 interface. After completing it, I discovered that Windows includes a built-in OCR feature, which taught me to verify whether an existing solution is available before building one from scratch. I chose to keep the project because of the technical understanding it provided.
Everything runs **locally**: no cloud OCR, no AI services, no network requests, no telemetry, no update checks. It has been tested on Windows only.

Stack: Python 3, PySide6, Tesseract OCR (local program), Pillow + OpenCV, MSS, PyInstaller.

## Features
- Open PNG/JPG/JPEG/BMP/TIFF (first page of multi-page TIFFs), drag and drop onto the window, or paste from the clipboard.
- Global shortcut (default **Ctrl+Shift+O**) -> drag a rectangle anywhere on screen (multi-monitor aware) -> text appears automatically. **Esc** or right-click cancels.
- Large editable result area; Copy all / Copy selected / Select all / Clear (undoable) / Save as TXT / Run OCR again; optional auto-copy with a subtle confirmation.
- Optional preprocessing: grayscale, noise reduction, Otsu/adaptive binarization, sharpening, upscaling, deskew, manual rotation, automatic orientation detection (needs `osd.traineddata`), automatic inversion of light-on-dark text. A switch processes the original image untouched; a "Processed" toggle shows what the engine received.
- Installed language packs are listed and can be combined (e.g. `eng+fra`). Nothing is ever downloaded.
- Page segmentation mode, timeout, output formatting (join wrapped lines, collapse blank lines, trailing spaces, preserve spacing), shortcuts and theme (light/dark/system) are configurable and saved locally.
- Optional local history (off by default; text only, SQLite with secure delete).
- OCR runs in a background thread: the UI stays responsive, jobs can be cancelled (Esc), a new job supersedes an old one so results never mix.

## Quick start (Windows)
1. Install Python 3.10+ (tested with 3.12) from python.org.
2. Install Tesseract: download the Windows installer (UB Mannheim build) once, while online, and install it (default folder is fine). Keep `English` and `Orientation and script detection` ticked.
3. In a terminal inside this folder:
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```
Check the engine without opening the window: `python main.py --check`.


## Tests
```
pip install -r requirements-dev.txt
python -m pytest -q
```
OCR tests need Tesseract and are skipped (not faked) if it is missing. Tests use a temporary data folder and never touch your real settings.

## Languages while offline
Download `<lang>.traineddata` on any connected computer (official `tessdata_fast` or `tessdata_best` repositories), copy it to the offline PC, and place it in the tessdata folder shown under **Settings > Engine & languages** (button *Open tessdata folder*). Press *Refresh*. For the packaged app this is `<app folder>\_internal\tesseract\tessdata`; or better, add the files to `vendor/tesseract/tessdata` before building.

## Packaging (Windows)
```
pip install -r requirements-dev.txt
python scripts/prepare_vendor.py --langs eng,osd      # copies the installed Tesseract + chosen languages to vendor/tesseract
python scripts/build.py                               # -> dist/OfflineOCR/OfflineOCR.exe  (folder build, recommended)
```
Options: `--onefile` (single exe, slower start; unpacks itself to a temporary folder at every launch), `--console` (shows console output for debugging), `--no-bundled-tesseract` (target PC must have Tesseract installed or the user points the app to it in Settings).
`build.py` refuses to build if the bundled engine is missing or does not run, so a finished build cannot silently depend on the development PC.

### Testing the packaged app without internet
1. Copy the whole `dist/OfflineOCR` folder to a clean PC (or VM) **that has no Python and no Tesseract installed**; disconnect it from the network.
2. Run `OfflineOCR.exe`; open **Settings > Engine & languages**: it must show the Tesseract path inside the app folder and the languages you bundled. (A `--console` build also supports `OfflineOCR.exe --check`.)
3. Open an image, then try the capture shortcut. Optionally watch with Resource Monitor / `netstat` that the app opens no connections.

### Packaging on macOS and Linux
Untested. Windows is the only supported platform for now.

### Portable mode
Create an empty file `portable.flag` next to `OfflineOCR.exe`; settings and history are then stored in `data/` beside it instead of `%APPDATA%\OfflineOCR`.

## Privacy and files the app creates
- Screenshots and source images are **never saved**. They live in memory only.
- During recognition the preprocessed image is written to a temporary folder `offline_ocr_*` in the system temp directory and deleted right after (also on cancel/error). Folders left by a crash are removed at the next start. In `--onefile` builds PyInstaller additionally unpacks the app into a temporary `_MEI*` folder.
- `settings.json` (preferences), `history.txt` (only if you enable history; text only) and technical log `offline-ocr.log` (errors only, never recognized text) live in the data folder: `%APPDATA%\OfflineOCR`, `~/Library/Application Support/OfflineOCR` or `~/.config/offline-ocr`.
- Text you save to TXT is written only where you choose.

## Troubleshooting
| Symptom | Fix |
|---|---|
| Banner "Tesseract OCR was not found" | Install Tesseract, or Settings > Engine & languages > Browse to `tesseract.exe`. |
| "Language data not installed: xxx" | Copy `xxx.traineddata` into the tessdata folder (see above) or pick another language. |
| Empty or garbage result | Try PSM 6 (single block) or 11 (sparse text), enable upscaling / binarization, rotate the image, check the language. |
| Dark-mode screenshots read badly | Keep "Invert light-on-dark text" ticked (default). |
| Capture shortcut does nothing | Another app may own the shortcut - change it in Settings. |
| Capture is black | Some protected content (DRM video) is intentionally not capturable; the app does not try to bypass this. |
| Esc does not close the capture overlay on Windows | Windows may refuse keyboard focus to a window opened from a background shortcut; right-click cancels. |
| Settings reset to defaults | The file was damaged; a copy is kept as `settings.json.corrupt`. |
| Tesseract fails with non-ASCII folder names | Put the tessdata folder in a path with plain ASCII characters. |

## Known limitations
- Tesseract is designed for printed text; handwriting is poor. Multi-page TIFF/PDF batch processing is not included (first TIFF page only).
- The progress bar is indeterminate (Tesseract reports no percentage); jobs can be cancelled.
- The global shortcut is a keyboard listener (pynput): the key combination is not blocked for other programs.
- Developed and tested on Windows only. macOS and Linux are untested; the code includes some platform-specific handling, but it has not been verified there.

## Project layout
```
main.py                entry point (--check prints engine status)
ui/                    main window, settings dialog, history page, theme, icons, widgets, workers
ocr/                   Tesseract integration (engine.py), pipeline (service.py), formatting, errors
image_processing/      loader.py (validation), preprocess.py
screen_capture/        capture.py (MSS + Qt fallback), selector.py (drag-select overlay)
services/              clipboard, files, history (SQLite), global hotkey, Qt image helpers
settings/              validated JSON settings
scripts/               prepare_vendor.py, build.py
tests/                 pytest suite
```
