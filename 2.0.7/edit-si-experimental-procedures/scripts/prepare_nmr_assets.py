#!/usr/bin/env python3
"""
Portable, deterministic, READ-ONLY MestReNova 14 NMR asset preparer & standard auditor.

Supports dual profiles:
  - jmc_en    (default): 240 dpi, excludes DEPT pages by default, keeps existing JMC SI contract.
  - thesis_zh          : 300 dpi, keeps BB+DEPT stacked pages, preserves already-processed NMR
                         (zero re-picking, zero re-integration, zero re-referencing), audits against
                         publication standards, and emits nmr_audit.json for build_si_manifest.py.

Includes cross-platform Mnova discovery, serialized mutex locking, running-GUI safety checks,
and whitespace-trimmed vector PDF->PNG rasterization.
"""

import argparse
import contextlib
import glob
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional

import fitz
from PIL import Image, ImageChops


def find_mnova_exe(explicit: str = "") -> Optional[str]:
    """Auto-discover MestReNova across explicit arg, env, PATH, Registry, and common drives."""
    candidates: List[Path] = []
    for raw in (explicit, os.environ.get("MNOVA_EXE", "")):
        if raw:
            candidates.append(Path(raw.strip().strip('"')))
    which = shutil.which("MestReNova.exe") or shutil.which("MestReNova")
    if which:
        candidates.append(Path(which))

    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        cfg = Path(local_app) / "MnovaNMRExporter" / "mnova-path.txt"
        if cfg.is_file():
            try:
                candidates.append(Path(cfg.read_text(encoding="utf-8-sig").strip().strip('"')))
            except Exception:
                pass

    sys_name = platform.system()
    if sys_name == "Windows":
        try:
            import winreg
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                for subkey in (
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\MestReNova.exe",
                    r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\MestReNova.exe",
                ):
                    try:
                        with winreg.OpenKey(hive, subkey) as k:
                            val, _ = winreg.QueryValueEx(k, "")
                            if val:
                                candidates.append(Path(str(val).strip().strip('"')))
                    except OSError:
                        pass
        except ImportError:
            pass
        for drive in ("C", "D", "E"):
            for pat in (
                f"{drive}:\\Program Files\\Mestrelab Research S.L\\*\\MestReNova.exe",
                f"{drive}:\\Program Files (x86)\\Mestrelab Research S.L\\*\\MestReNova.exe",
                f"{drive}:\\MestReNova*\\MestReNova.exe",
                f"{drive}:\\Mnova*\\MestReNova.exe",
            ):
                for hit in sorted(glob.glob(pat), reverse=True):
                    candidates.append(Path(hit))
    elif sys_name == "Darwin":
        candidates.append(Path("/Applications/MestReNova.app/Contents/MacOS/MestReNova"))

    seen = set()
    for cand in candidates:
        key = str(cand).lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            if cand.is_file():
                return str(cand.resolve())
        except PermissionError:
            print(f"[WARN] Sandbox denied access to {cand}", file=sys.stderr)
    return None


def check_mnova_running() -> List[int]:
    if os.name != "nt":
        return []
    try:
        proc = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq MestReNova.exe", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=10, check=False,
        )
        pids: List[int] = []
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line or "No tasks are running" in line or "信息:" in line:
                continue
            parts = [p.strip('"') for p in line.split(",")]
            if len(parts) >= 2 and parts[0].lower() == "mestrenova.exe" and parts[1].isdigit():
                pids.append(int(parts[1]))
        return pids
    except Exception:
        return []


@contextlib.contextmanager
def mnova_mutex_lock(timeout_sec: float = 180.0):
    lock_base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "MnovaNMRExporter"
    lock_base.mkdir(parents=True, exist_ok=True)
    lock_path = lock_base / "si_mnova_export.lock"
    fh = open(lock_path, "a+b")
    acquired = False
    deadline = time.monotonic() + timeout_sec
    try:
        if os.name == "nt":
            import msvcrt
            while True:
                try:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    acquired = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out waiting for Mnova lock: {lock_path}")
                    time.sleep(0.25)
        else:
            import fcntl
            while True:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out waiting for Mnova lock: {lock_path}")
                    time.sleep(0.25)
        yield
    finally:
        if acquired:
            try:
                if os.name == "nt":
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        fh.close()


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


def snapshot_source_stats(paths: List[str]) -> Dict[str, tuple]:
    stats = {}
    for p in paths:
        st = os.stat(p)
        stats[p] = (st.st_size, st.st_mtime_ns)
    return stats


def verify_source_unchanged(before: Dict[str, tuple]) -> List[str]:
    changed = []
    for p, (sz0, mt0) in before.items():
        st = os.stat(p)
        if (st.st_size, st.st_mtime_ns) != (sz0, mt0):
            changed.append(p)
    return changed


def parse_range_arg(val: str) -> Optional[List[float]]:
    if not val:
        return None
    parts = [x.strip() for x in val.split(",")]
    if len(parts) != 2:
        raise ValueError(f"Expected 'lo,hi' range, got: {val}")
    return [float(parts[0]), float(parts[1])]


def render_pdf_pages(pdf_path: str, page_records: List[dict], png_dir: str, stem: str, dpi: int) -> List[dict]:
    doc = fitz.open(pdf_path)
    emitted = []
    try:
        for rec in page_records:
            idx = int(rec["idx"])
            pnum = int(rec["page"])
            tag = str(rec.get("tag", "SPEC"))
            if idx < 0 or idx >= len(doc):
                continue
            pix = doc[idx].get_pixmap(dpi=dpi, alpha=False)
            im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            im = trim_whitespace(im, pad=14)
            out_png = os.path.join(png_dir, f"{stem}_p{pnum}_{tag}.png")
            im.save(out_png, dpi=(dpi, dpi))
            rec["png_path"] = out_png
            rec["png_size_px"] = [im.width, im.height]
            emitted.append({"page": pnum, "tag": tag, "png_path": out_png, "size_px": [im.width, im.height]})
    finally:
        doc.close()
    return emitted


def write_inventory_and_text(audit_payload: dict, inv_path: str, nmr_txt_path: str) -> None:
    inv_lines = [
        "\t".join(["stem", "page", "dim", "tag", "solvent", "freq_f1_mhz", "freq_f2_mhz", "freqs_1d", "pulse_sequences", "item_count", "cal_status", "png_path"])
    ]
    txt_blocks = []
    for res in audit_payload.get("results", []):
        stem = res.get("stem", "")
        if res.get("status") != "OK":
            inv_lines.append(f"{stem}\tERROR\t{res.get('error', '')}")
            continue
        lines = res.get("nmr_text_lines") or []
        if lines:
            txt_blocks.append(stem + "\n" + "\n".join(lines))
        for p in res.get("pages", []):
            f1d = "+".join(
                f"{x.get('mhz')}{'D' if x.get('is_dept') else ''}"
                for x in (p.get("freqs_1d") or [])
                if x.get("mhz")
            )
            inv_lines.append("\t".join([
                stem,
                str(p.get("page", "")),
                str(p.get("dim", "")),
                str(p.get("tag", "")),
                str(p.get("solv", "")),
                str(p.get("freq_f1") or ""),
                str(p.get("freq_f2") or ""),
                f1d,
                "+".join(p.get("pulse_sequences") or []),
                str(p.get("item_count", 0)),
                str(p.get("cal_status", "")),
                str(p.get("png_path", "")),
            ]))
    Path(inv_path).write_text("\n".join(inv_lines) + "\n", encoding="utf-8")
    Path(nmr_txt_path).write_text(("\n\n".join(txt_blocks) + "\n") if txt_blocks else "", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="Read-only Mnova 14 SI/Thesis NMR asset preparer & auditor.")
    ap.add_argument("--input-dir", required=True, help="Directory with .mnova files (or a single .mnova file).")
    ap.add_argument("--output-dir", required=True, help="Output folder for nmr_audit.json, NMR_extracted.txt, inventory.tsv, png/.")
    ap.add_argument("--profile", choices=("jmc_en", "thesis_zh"), default="jmc_en",
                    help="Preset: jmc_en (default, 240 dpi, no DEPT) or thesis_zh (300 dpi, keeps BB+DEPT).")
    ap.add_argument("--mnova-exe", default="", help="Optional explicit path to MestReNova.exe.")
    ap.add_argument("--dpi", type=int, default=0, help="Override PNG DPI (default: 240 jmc_en / 300 thesis_zh).")
    ap.add_argument("--recursive", action="store_true", help="Recursively find .mnova files.")
    ap.add_argument("--keep-pdf", action="store_true", help="Keep intermediate vector PDFs in output-dir/pdf.")
    ap.add_argument("--save-mnova", action="store_true", help="Save a separate display-cleaned .mnova copy in output-dir/mnova_copy/.")
    ap.add_argument("--skip-png", action="store_true", help="Audit & extract text/metadata without rendering PNGs.")
    ap.add_argument("--include-dept", action="store_true", help="Force keeping DEPT / BB+DEPT pages (auto-on for thesis_zh).")
    ap.add_argument("--keep-duplicates", action="store_true", help="Keep duplicate NMR pages instead of deduplicating.")
    ap.add_argument("--keep-impurities", action="store_true", help="Keep grey Impurity/Artifact/CS_Ref ticks visible.")
    ap.add_argument("--show-title", action="store_true", help="Keep top-left raw filename titles visible.")
    ap.add_argument("--show-yaxis", action="store_true", help="Keep 1D Y-axis ticks visible.")
    ap.add_argument("--show-multiplets", action="store_true", help="Keep 1D multiplet J-boxes/curves visible.")
    ap.add_argument("--auto-multiplets", choices=("off", "auto", "force"), default="off",
                    help="1H multiplet text fallback: off (strict read-only, default), auto (fill empty or partial <80%% coverage while preserving manual multiplets), force (recompute all in memory). Conservative whitelist: s, br s, d, dd, t, q; others -> m.")
    ap.add_argument("--link-traces", action="store_true", help="Link external 1D traces onto 2D F2/F1 axes.")
    ap.add_argument("--no-2d", action="store_true", help="Export 1D spectra only.")
    ap.add_argument("--range-1h", default="", help="Optional fixed 1H zoom 'lo,hi' in ppm.")
    ap.add_argument("--range-13c", default="", help="Optional fixed 13C zoom 'lo,hi' in ppm.")
    ap.add_argument("--timeout-sec", type=float, default=180.0, help="Mnova CLI timeout in seconds.")
    args = ap.parse_args()

    dpi = args.dpi if args.dpi > 0 else (300 if args.profile == "thesis_zh" else 240)
    include_dept = args.include_dept or (args.profile == "thesis_zh")

    out_dir = os.path.abspath(args.output_dir)
    os.makedirs(out_dir, exist_ok=True)
    nmr_txt_path = os.path.join(out_dir, "NMR_extracted.txt")
    inv_out_path = os.path.join(out_dir, "inventory.tsv")
    audit_path = os.path.join(out_dir, "nmr_audit.json")

    mnova_files = collect_mnova_files(args.input_dir, args.recursive)
    mnova_exe = find_mnova_exe(args.mnova_exe)

    if not mnova_exe or not mnova_files:
        reason = "MestReNova not found" if not mnova_exe else f"No .mnova files in {args.input_dir}"
        print(f"[INFO] {reason}. Falling back to read-only Bruker scanner (extract_bruker_nmr.py)...")
        bruker_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "extract_bruker_nmr.py")
        cmd = [sys.executable, bruker_script, args.input_dir, "--out-json", os.path.join(out_dir, "bruker_audit.json")]
        subprocess.run(cmd, check=False)
        sys.exit(0)

    before_stats = snapshot_source_stats(mnova_files)
    script_qs = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mnova_export.qs")

    tmp_ctx = None
    if args.keep_pdf:
        pdf_dir = os.path.join(out_dir, "pdf")
        os.makedirs(pdf_dir, exist_ok=True)
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="mnova_pdf_")
        pdf_dir = tmp_ctx.name

    mnova_copy_dir = ""
    if args.save_mnova:
        mnova_copy_dir = os.path.join(out_dir, "mnova_copy")
        os.makedirs(mnova_copy_dir, exist_ok=True)

    try:
        used_stems: Dict[str, str] = {}
        file_entries = []
        for path in mnova_files:
            base = os.path.splitext(os.path.basename(path))[0]
            stem = base
            idx = 2
            while stem in used_stems:
                stem = f"{base}_{idx}"
                idx += 1
            used_stems[stem] = path
            entry = {
                "source_path": path.replace("\\", "/"),
                "stem": stem,
                "output_pdf": os.path.join(pdf_dir, f"{stem}.pdf").replace("\\", "/"),
            }
            if mnova_copy_dir:
                entry["output_mnova"] = os.path.join(mnova_copy_dir, f"{stem}_SI_clean.mnova").replace("\\", "/")
            file_entries.append(entry)

        req_payload = {
            "output_json": audit_path.replace("\\", "/"),
            "options": {
                "profile": args.profile,
                "preserve_processed": True,
                "include_dept": include_dept,
                "keep_duplicates": args.keep_duplicates,
                "hide_title": not args.show_title,
                "hide_1d_yaxis": not args.show_yaxis,
                "drop_impurities": not args.keep_impurities,
                "show_multiplets": args.show_multiplets,
                "auto_multiplets": args.auto_multiplets,
                "link_traces": args.link_traces,
                "include_2d": not args.no_2d,
                "range_1h": parse_range_arg(args.range_1h),
                "range_13c": parse_range_arg(args.range_13c),
            },
            "files": file_entries,
        }

        with mnova_mutex_lock(timeout_sec=args.timeout_sec):
            running = check_mnova_running()
            if running:
                raise RuntimeError(
                    f"MNOVA_GUI_RUNNING: MestReNova is currently running (PIDs: {running}). "
                    "Close Mnova GUI before headless export (source files are never killed or modified)."
                )
            req_id = uuid.uuid4().hex[:10]
            req_path = os.path.join(pdf_dir, f"req_{req_id}.json")
            res_path = req_path + ".result"
            Path(req_path).write_text(json.dumps(req_payload, ensure_ascii=False, indent=2), encoding="utf-8")
            try:
                cmd = [mnova_exe, "-nogui", "-w", script_qs, "-sf", f"runExport,{req_path}"]
                print(f"Running Mnova ({mnova_exe}) [{args.profile}, {dpi} dpi, preserve_processed=True] on {len(mnova_files)} file(s)...")
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=args.timeout_sec, check=False)
                deadline = time.monotonic() + 30.0
                while not os.path.isfile(res_path) and time.monotonic() < deadline:
                    time.sleep(0.15)
                if not os.path.isfile(res_path):
                    raise RuntimeError(f"Mnova exited ({proc.returncode}) without result file. stderr={proc.stderr.strip()}")
                res = json.loads(Path(res_path).read_text(encoding="utf-8-sig"))
                if res.get("status") != "OK":
                    raise RuntimeError(f"Mnova export error: {res.get('error')}")
            finally:
                for p in (req_path, res_path):
                    if os.path.exists(p):
                        os.remove(p)

        audit_payload = json.loads(Path(audit_path).read_text(encoding="utf-8-sig"))

        if not args.skip_png:
            png_dir = os.path.join(out_dir, "png")
            os.makedirs(png_dir, exist_ok=True)
            for res in audit_payload.get("results", []):
                if res.get("status") != "OK":
                    continue
                pdf_p = res.get("saved_pdf") or os.path.join(pdf_dir, f"{res['stem']}.pdf")
                if not os.path.isfile(pdf_p):
                    print(f"[WARN] Missing exported PDF for {res['stem']}: {pdf_p}")
                    continue
                render_pdf_pages(pdf_p, res.get("pages", []), png_dir, res["stem"], dpi=dpi)
            print(f"PNG spectra ({dpi} dpi) saved to: {png_dir}")

        changed = verify_source_unchanged(before_stats)
        audit_payload["source_preservation_ok"] = (len(changed) == 0)
        audit_payload["source_changed_files"] = changed
        audit_payload["profile"] = args.profile
        audit_payload["dpi"] = dpi
        Path(audit_path).write_text(json.dumps(audit_payload, ensure_ascii=False, indent=2), encoding="utf-8")

        write_inventory_and_text(audit_payload, inv_out_path, nmr_txt_path)

        print(f"Audit report saved to: {audit_path}")
        print(f"Inventory saved to   : {inv_out_path}")
        print(f"NMR text saved to    : {nmr_txt_path}")
        print(f"Source unchanged     : {audit_payload['source_preservation_ok']}")
        for res in audit_payload.get("results", []):
            if res.get("status") != "OK":
                print(f"  [ERROR] {res.get('stem')}: {res.get('error')}")
                continue
            print(f"  [{res['stem']}] {res['orig_page_count']}p -> {res['final_page_count']}p ({res.get('elapsed_ms')} ms)")
            for p in res.get("pages", []):
                w_str = f" | WARN: {'; '.join(p['warnings'])}" if p.get("warnings") else ""
                m_str = ""
                if p.get("tag") == "1H" and p.get("multiplet_mode"):
                    m_str = f" mult={p['multiplet_mode']}({p.get('manual_multiplet_count', 0)}m+{p.get('auto_filled_multiplet_count', 0)}a)"
                print(f"    p{p['page']} {p['tag']:11s} solv={p.get('solv') or '-'} cal={p.get('cal_status', '-')}{m_str}{w_str}")
        if changed:
            sys.exit(2)
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    main()
