"""Build the standalone application with PyInstaller.

    python scripts/build.py                 # folder build (recommended): dist/OfflineOCR/
    python scripts/build.py --onefile       # single exe (slower start, unpacks to a temp folder)
    python scripts/build.py --no-bundled-tesseract   # rely on a Tesseract installed on the target PC

Before building with the bundled engine run:  python scripts/prepare_vendor.py
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

NAME = "OfflineOCR"
VENDOR = ROOT / "vendor" / "tesseract"


def check_vendor() -> None:
    exe = VENDOR / ("tesseract.exe" if sys.platform.startswith("win") else "tesseract")
    if not exe.is_file():
        sys.exit(f"ERROR: {exe} not found. Run 'python scripts/prepare_vendor.py' first "
                 "(or use --no-bundled-tesseract).")
    if not (VENDOR / "tessdata" / "eng.traineddata").is_file():
        sys.exit("ERROR: vendor/tesseract/tessdata/eng.traineddata is missing.")
    try:
        out = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=30,
                             env={**os.environ, "TESSDATA_PREFIX": str(VENDOR / "tessdata")})
    except OSError as exc:
        sys.exit(f"ERROR: the bundled Tesseract cannot run on this machine: {exc}")
    if out.returncode != 0:
        sys.exit("ERROR: the bundled Tesseract exited with an error:\n" + (out.stderr or out.stdout))
    print("Bundled engine OK:", (out.stdout or out.stderr).splitlines()[0])


def make_icon() -> Path:
    from ui.app_icon import make_icon_image
    ico = ROOT / "assets" / "icon.ico"
    ico.parent.mkdir(exist_ok=True)
    make_icon_image(256).save(ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return ico


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--onefile", action="store_true")
    ap.add_argument("--no-bundled-tesseract", action="store_true")
    ap.add_argument("--console", action="store_true", help="keep a console window (useful for debugging)")
    args = ap.parse_args()

    try:
        import PyInstaller.__main__ as pyi
    except ImportError:
        sys.exit("PyInstaller is not installed: pip install -r requirements-dev.txt")

    if not args.no_bundled_tesseract:
        check_vendor()
    ico = make_icon()
    sep = os.pathsep
    cmd = [str(ROOT / "main.py"), "--noconfirm", "--clean", "--name", NAME,
           "--icon", str(ico), "--paths", str(ROOT),
           "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build_tmp"),
           "--specpath", str(ROOT / "build_tmp"),
           "--onefile" if args.onefile else "--onedir",
           "--console" if args.console else "--windowed",
           "--exclude-module", "tkinter", "--exclude-module", "matplotlib",
           "--exclude-module", "PySide6.QtWebEngineCore", "--exclude-module", "PySide6.QtQml",
           "--exclude-module", "PySide6.QtQuick", "--exclude-module", "PySide6.QtNetwork",
           "--hidden-import", "PySide6.QtSvg"]
    if sys.platform.startswith("win"):
        cmd += ["--hidden-import", "pynput.keyboard._win32", "--hidden-import", "pynput.mouse._win32"]
    elif sys.platform == "darwin":
        cmd += ["--hidden-import", "pynput.keyboard._darwin", "--hidden-import", "pynput.mouse._darwin"]
    else:
        cmd += ["--hidden-import", "pynput.keyboard._xorg", "--hidden-import", "pynput.mouse._xorg"]
    if not args.no_bundled_tesseract:
        cmd += ["--add-data", f"{VENDOR}{sep}tesseract"]
    print("Running PyInstaller...")
    pyi.run(cmd)
    target = ROOT / "dist" / (NAME if args.onefile else f"{NAME}")
    print(f"\nBuild finished: {target}")
    print("Verify with:  dist/OfflineOCR/OfflineOCR --check   (use --console build to see output on Windows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
