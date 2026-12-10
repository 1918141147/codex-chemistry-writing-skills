#!/usr/bin/env python3
"""
Portable, deterministic NMR asset preparer for JMC SI workflows.

- Pure CLI (no GUI dialog blocking AI agents).
- Launches MestReNova ONCE (-nogui) via mnova_export.qs to:
    1. Extract NMR_extracted.txt (1H 2 decimals, 13C 1 decimal) directly into output_dir
       for transparent provenance auditing.
    2. Normalize all 1D/2D spectra in memory (no Y-axis on 1D, no raw title, 1H=2dp/13C=1dp,
       no multiplet boxes, smart symmetric full-spectrum zoom, 13C ~3/4 peak height;
       source .mnova files are NEVER modified).
- Renders PDFs in a temporary folder (auto-cleaned unless --keep-pdf is set) to cropped PNGs
  at 240 dpi (fast & print-sharp for Word A4 width).
- Falls back cleanly to read-only Bruker scanning (extract_bruker_nmr.py) if Mnova is unavailable.

Usage:
  python prepare_nmr_assets.py --input-dir <folder> --output-dir <out_dir>
                               [--dpi 240] [--recursive] [--keep-pdf] [--mnova-exe <path>]
"""

import argparse
import glob
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from typing import List, Optional

import fitz
from PIL import Image, ImageChops


def find_mnova(explicit_path: str = "") -> Optional[str]:
    candidates: List[str] = []
    if explicit_path:
        candidates.append(explicit_path)
    if os.environ.get("MNOVA_EXE"):
        candidates.append(os.environ["MNOVA_EXE"])
    which = shutil.which("MestReNova.exe") or shutil.which("MestReNova")
    if which:
        candidates.append(which)

    if platform.system() == "Windows":
        try:
            import winreg
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\MestReNova.exe") as k:
                        val, _ = winreg.QueryValueEx(k, "")
                        if val:
                            candidates.append(val)
                except OSError:
                    pass
        except ImportError:
            pass
        for pat in [
            r"C:\Program Files\Mestrelab Research S.L\*\MestReNova.exe",
            r"C:\Program Files (x86)\Mestrelab Research S.L\*\MestReNova.exe",
            r"D:\MestReNova*\MestReNova.exe",
            r"D:\Program Files\Mestrelab Research S.L\*\MestReNova.exe",
        ]:
            candidates.extend(glob.glob(pat))
    elif platform.system() == "Darwin":
        candidates.append("/Applications/MestReNova.app/Contents/MacOS/MestReNova")

    for c in candidates:
        c = c.strip().strip('"')
        if c and os.path.isfile(c):
            return os.path.abspath(c)
    return None


def trim_whitespace(im: Image.Image, pad: int = 14) -> Image.Image:
    bg = Image.new(im.mode, im.size, (255, 255, 255))
    bbox = ImageChops.difference(im, bg).getbbox()
    if not bbox:
        return im
    l, t, r, b = bbox
    return im.crop((max(0, l - pad), max(0, t - pad), min(im.width, r + pad), min(im.height, b + pad)))


def collect_mnova_files(input_dir: str, recursive: bool) -> List[str]:
    if os.path.isfile(input_dir) and input_dir.lower().endswith(".mnova"):
        return [os.path.abspath(input_dir)]
    found: List[str] = []
    if recursive:
        for root, _, files in os.walk(input_dir):
            for f in sorted(files):
                if f.lower().endswith(".mnova") and not f.startswith("~$"):
                    found.append(os.path.join(root, f))
    else:
        for f in sorted(os.listdir(input_dir)):
            full = os.path.join(input_dir, f)
            if os.path.isfile(full) and f.lower().endswith(".mnova") and not f.startswith("~$"):
                found.append(full)
    return found


def main() -> None:
    ap = argparse.ArgumentParser(description="Portable Mnova 14 publication-clean NMR asset preparer.")
    ap.add_argument("--input-dir", required=True, help="Directory containing .mnova files (or a single .mnova file).")
    ap.add_argument("--output-dir", required=True, help="Output directory for NMR_extracted.txt, inventory.tsv, and png/.")
    ap.add_argument("--mnova-exe", default="", help="Optional explicit path to MestReNova.exe.")
    ap.add_argument("--dpi", type=int, default=240, help="PNG rendering DPI (default: 240; crisp for Word A4).")
    ap.add_argument("--recursive", action="store_true", help="Search subdirectories for .mnova files.")
    ap.add_argument("--keep-pdf", action="store_true", help="Keep intermediate vector PDFs in output-dir/pdf.")
    ap.add_argument("--skip-png", action="store_true", help="Only extract NMR_extracted.txt and inventory.tsv without rendering PNGs.")
    args = ap.parse_args()

    out_dir = os.path.abspath(args.output_dir)
    os.makedirs(out_dir, exist_ok=True)
    nmr_txt_path = os.path.join(out_dir, "NMR_extracted.txt")
    inv_out_path = os.path.join(out_dir, "inventory.tsv")

    mnova_files = collect_mnova_files(args.input_dir, args.recursive)
    mnova_exe = find_mnova(args.mnova_exe)

    if not mnova_exe or not mnova_files:
        reason = "MestReNova not found" if not mnova_exe else f"No .mnova files in {args.input_dir}"
        print(f"[INFO] {reason}. Falling back to read-only Bruker scanner (extract_bruker_nmr.py)...")
        bruker_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "extract_bruker_nmr.py")
        cmd = [sys.executable, bruker_script, args.input_dir, "--out-json", os.path.join(out_dir, "bruker_audit.json")]
        subprocess.run(cmd, check=False)
        sys.exit(0)

    script_qs = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mnova_export.qs")
    tmp_ctx = None
    if args.keep_pdf:
        pdf_dir = os.path.join(out_dir, "pdf")
        os.makedirs(pdf_dir, exist_ok=True)
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="mnova_pdf_")
        pdf_dir = tmp_ctx.name

    try:
        used_stems = {}
        req_lines = [pdf_dir.replace("\\", "/"), nmr_txt_path.replace("\\", "/")]
        stems = []
        for path in mnova_files:
            base = os.path.splitext(os.path.basename(path))[0]
            stem = base
            idx = 2
            while stem in used_stems:
                stem = f"{base}_{idx}"
                idx += 1
            used_stems[stem] = path
            stems.append(stem)
            req_lines.append(f"{path.replace(os.sep, '/')}|{stem}")

        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as tf:
            tf.write("\n".join(req_lines) + "\n")
            req_path = tf.name

        try:
            cmd = [mnova_exe, "-nogui", "-w", script_qs, "-sf", f"batchSpectra,{req_path}"]
            print(f"Running Mnova ({mnova_exe}) on {len(mnova_files)} file(s)...")
            subprocess.run(cmd, check=True)
        finally:
            if os.path.exists(req_path):
                os.remove(req_path)

        inv_src = os.path.join(pdf_dir, "inventory.tsv")
        if os.path.exists(inv_src):
            shutil.copyfile(inv_src, inv_out_path)

        if not args.skip_png:
            png_dir = os.path.join(out_dir, "png")
            os.makedirs(png_dir, exist_ok=True)
            for stem in stems:
                pdf_path = os.path.join(pdf_dir, f"{stem}.pdf")
                if not os.path.exists(pdf_path):
                    print(f"[WARN] Missing exported PDF: {pdf_path}")
                    continue
                doc = fitz.open(pdf_path)
                for i, page in enumerate(doc):
                    pix = page.get_pixmap(dpi=args.dpi, alpha=False)
                    im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    im = trim_whitespace(im, pad=14)
                    out_png = os.path.join(png_dir, f"{stem}_p{i + 1}.png")
                    im.save(out_png, dpi=(args.dpi, args.dpi))
                doc.close()
            print(f"PNG spectra saved to: {png_dir}")

        print(f"NMR text extracted to: {nmr_txt_path}")
        print(f"Inventory saved to: {inv_out_path}")
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    main()
