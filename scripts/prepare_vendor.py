"""Copy an installed Tesseract into vendor/tesseract so build.py can bundle it.

Run this once on a machine where Tesseract is installed (Windows: UB Mannheim installer).
Only the languages you list are copied, which keeps the final app small.

    python scripts/prepare_vendor.py --langs eng,osd
    python scripts/prepare_vendor.py --source "C:\\Program Files\\Tesseract-OCR" --langs eng,osd,fra
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ocr.engine import EXE_NAME, locate_tesseract, locate_tessdata  # noqa: E402

SKIP_NAMES = {"tessdata", "doc", "docs", "share"}
SKIP_PREFIXES = ("unins",)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", help="folder containing tesseract(.exe); default: auto-detect")
    ap.add_argument("--langs", default="eng,osd", help="comma separated traineddata names to include")
    ap.add_argument("--dest", default=str(ROOT / "vendor" / "tesseract"))
    args = ap.parse_args()

    exe = locate_tesseract(str(Path(args.source) / EXE_NAME) if args.source else "")
    if not exe:
        print("Tesseract was not found. Install it first or pass --source.", file=sys.stderr)
        return 1
    src = exe.parent
    tessdata = locate_tessdata(exe, str(Path(args.source) / "tessdata") if args.source else "")
    if not tessdata:
        print("Could not find the tessdata folder.", file=sys.stderr)
        return 1
    dest = Path(args.dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    print(f"Copying program files from {src}")
    for item in src.iterdir():
        if item.name.lower() in SKIP_NAMES or item.name.lower().startswith(SKIP_PREFIXES):
            continue
        if sys.platform.startswith("win") or item.name == EXE_NAME:
            if item.is_dir():
                shutil.copytree(item, dest / item.name)
            else:
                shutil.copy2(item, dest / item.name)
    out_data = dest / "tessdata"
    out_data.mkdir()
    missing = []
    for lang in [l.strip() for l in args.langs.split(",") if l.strip()]:
        f = tessdata / f"{lang}.traineddata"
        if f.is_file():
            shutil.copy2(f, out_data / f.name)
            print(f"  + {f.name}")
        else:
            missing.append(lang)
    for sub in ("configs", "tessconfigs"):
        if (tessdata / sub).is_dir():
            shutil.copytree(tessdata / sub, out_data / sub)
    if missing:
        print(f"WARNING: language data not found for: {', '.join(missing)}", file=sys.stderr)
    if not (out_data / "eng.traineddata").exists():
        print("WARNING: eng.traineddata is not included; English OCR will not work.", file=sys.stderr)
    print(f"Done. Bundle folder: {dest}")
    if not sys.platform.startswith("win"):
        print("Note: on macOS/Linux the copied executable still depends on system shared libraries; "
              "see README 'Packaging on macOS and Linux'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
