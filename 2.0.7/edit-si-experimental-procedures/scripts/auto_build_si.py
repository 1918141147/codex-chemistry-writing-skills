#!/usr/bin/env python3
"""
One-command plug-and-play SI / Chinese Thesis Appendix builder.

Accepts separate folders (or single files) for processed NMR (.mnova), HRMS (PDF/image),
IR (PDF/image), ECD/UV (PDF/image), and single-crystal X-ray (.cif + ORTEP image),
matches files deterministically by compound ID (never guesses ambiguous mappings),
converts PDFs/BMPs to crisp trimmed PNGs, parses CIFs and Q-TOF HRMS report tables,
and outputs a clean Word document in either profile:
  - thesis_zh : Chinese natural-product thesis appendix (A4 asymmetric, odd/even headers,
                4-page/8-figure rhythm + optional ECD/UV + X-ray table & figure)
  - jmc_en    : JMC / ACS Supporting Information (Cover, native Word TOC, Chemistry,
                NMR/HRMS/IR/ECD/UV Spectra, X-ray Crystallographic Data)

Usage example:
  python auto_build_si.py \\
    --nmr-dir "<nmr_folder>" \\
    --hrms-dir "<hrms_folder>" \\
    --ir-dir "<ir_folder>" \\
    --ecd-dir "<ecd_folder>" \\
    --xray-dir "<xray_folder>" \\
    --profile thesis_zh \\
    --output "<out_dir>/Appendix_v1.docx" \\
    --update-toc
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import fitz
from PIL import Image, ImageChops

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from parse_cif import parse_cif_file  # noqa: E402

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
DOC_IMG_EXTS = IMAGE_EXTS | {".pdf"}
HRMS_EXTS = DOC_IMG_EXTS | {".docx"}

STRIP_TOKENS = [
    "hresims", "hreims", "hr-esi-ms", "hr-ei-ms", "hresi", "hrei",
    "hrms", "esih", "esil", "esi", "eims", "ei", "qtof", "msms", "ms",
    "ftir", "ir", "ecd", "cd", "uvvis", "uv", "ortep", "xray", "cif",
    "nmr", "mnova", "si_clean", "clean", "report", "analysis", "copy",
]


def norm_key(s: str) -> str:
    """Normalize a filename stem or compound ID for deterministic matching."""
    x = s.lower()
    # Remove duplicate suffixes like (1), _c1, -c1
    x = re.sub(r"\(\d+\)$", "", x)
    x = re.sub(r"[-_]?c\d+$", "", x)
    tokens = [t for t in re.split(r"[^a-z0-9]+", x) if t]
    # Remove generic modality tokens only when other tokens remain
    filtered = [t for t in tokens if t not in STRIP_TOKENS]
    use = filtered if filtered else tokens
    return "".join(use)


def strip_for_match(stem: str) -> Tuple[str, List[str]]:
    low = stem.lower()
    low = re.sub(r"\(\d+\)$", "", low)
    low = re.sub(r"[-_]?c\d+$", "", low)
    raw_tokens = [t for t in re.split(r"[^a-z0-9]+", low) if t]
    kept = [t for t in raw_tokens if t not in STRIP_TOKENS]
    return "".join(kept if kept else raw_tokens), (kept if kept else raw_tokens)


def collect_files(path_arg: str, exts: set, recursive: bool = True) -> List[Path]:
    if not path_arg:
        return []
    p = Path(path_arg)
    if not p.exists():
        return []
    if p.is_file():
        return [p] if p.suffix.lower() in exts else []
    found: List[Path] = []
    if recursive:
        for dp, _, fns in os.walk(p):
            if "__MACOSX" in dp:
                continue
            for fn in sorted(fns):
                if fn.startswith("~$") or fn.startswith("."):
                    continue
                fp = Path(dp) / fn
                if fp.suffix.lower() in exts:
                    found.append(fp)
    else:
        for fn in sorted(os.listdir(p)):
            if fn.startswith("~$") or fn.startswith("."):
                continue
            fp = p / fn
            if fp.is_file() and fp.suffix.lower() in exts:
                found.append(fp)
    return found


def trim_whitespace(im: Image.Image, pad: int = 12) -> Image.Image:
    rgb = im.convert("RGB")
    bg = Image.new("RGB", rgb.size, (255, 255, 255))
    bbox = ImageChops.difference(rgb, bg).getbbox()
    if not bbox:
        return rgb
    l, t, r, b = bbox
    return rgb.crop((max(0, l - pad), max(0, t - pad), min(rgb.width, r + pad), min(rgb.height, b + pad)))


def convert_to_png(src: Path, dst_dir: Path, tag: str, dpi: int = 300) -> str:
    dst_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", src.stem)
    out = dst_dir / f"{safe_stem}_{tag}.png"
    if src.suffix.lower() == ".pdf":
        doc = fitz.open(str(src))
        try:
            page = doc[0]
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            im = trim_whitespace(im, pad=12)
            im.save(str(out), dpi=(dpi, dpi))
        finally:
            doc.close()
    else:
        with Image.open(str(src)) as im:
            rgb = im.convert("RGB")
            if src.suffix.lower() in (".bmp", ".tif", ".tiff"):
                rgb = trim_whitespace(rgb, pad=10)
            rgb.save(str(out), dpi=(dpi, dpi))
    return str(out)


def parse_hrms_pdf_info(src: Path) -> Tuple[str, Optional[dict]]:
    """Infer HR-ESI-MS / HR-EI-MS label and (if text-layer Agilent Q-TOF report) editable table row."""
    name_low = src.stem.lower()
    text = ""
    if src.suffix.lower() == ".pdf":
        try:
            doc = fitz.open(str(src))
            text = "\n".join(pg.get_text("text") for pg in doc[:2])
            doc.close()
        except Exception:
            text = ""
    blob = (name_low + " " + text.lower())
    if "ei full ms" in blob or re.search(r"\b(hrei|ei\d{6}|hr[-_]?ei)\b", blob):
        h_type = "HR-EI-MS"
    else:
        h_type = "HR-ESI-MS"

    table = None
    if text and ("formula calculator" in text.lower() or "calc m/z" in text.lower()):
        # Extract first clear Agilent Formula Calculator Results row if all 6 columns match
        m = re.search(
            r"(\d{2,4}\.\d{3,5})\s+(\d{2,4}\.\d{3,5})\s+([-+]?\d+\.\d+)\s+([-+]?\d+\.\d+)\s+([A-Z][A-Za-z0-9\s]{2,25}?)\s+(\(?\[?M[^\r\n]{0,12}[+-])",
            text,
        )
        if m:
            pol = "negative" if ("- scan" in text.lower() or m.group(6).strip().endswith("-")) else "positive"
            table = {
                "measured_mz": m.group(1),
                "cal_mz": m.group(2),
                "error_mmu": m.group(3),
                "error_ppm": m.group(4),
                "ion_formula": re.sub(r"\s+", "", m.group(5)),
                "ion": m.group(6).strip(),
                "polarity": pol,
            }
    return h_type, table


def parse_hrms_docx_table(src: Path) -> Tuple[str, Optional[dict]]:
    """Extract HRMS type, polarity, and 6-column table row from a Word (.docx) HRMS report."""
    import docx as _docx
    h_type = "HR-EI-MS" if re.search(r"(^|[^a-z])(hrei|ei)([^a-z]|$)", src.stem.lower()) else "HR-ESI-MS"
    table_row = None
    try:
        d = _docx.Document(str(src))
        full_txt = "\n".join(p.text for p in d.paragraphs)
        if re.search(r"\bpolarity\s*[:：]\s*[-−]", full_txt, re.I) or "negative" in full_txt.lower():
            pol = "negative"
        elif re.search(r"\bpolarity\s*[:：]\s*\+", full_txt, re.I) or "positive" in full_txt.lower():
            pol = "positive"
        else:
            pol = ""
        if "ei full ms" in full_txt.lower():
            h_type = "HR-EI-MS"
        for tbl in d.tables:
            if len(tbl.rows) >= 2 and len(tbl.rows[0].cells) >= 6:
                hdr = " ".join(c.text.lower() for c in tbl.rows[0].cells)
                if "m/z" in hdr and ("formula" in hdr or "ion" in hdr):
                    vals = [c.text.strip().replace("\n", " ") for c in tbl.rows[1].cells[:6]]
                    if not pol:
                        pol = "negative" if vals[5].endswith("-") else "positive"
                    table_row = {
                        "measured_mz": vals[0],
                        "cal_mz": vals[1],
                        "error_mmu": vals[2],
                        "error_ppm": vals[3],
                        "ion_formula": re.sub(r"\s+", "", vals[4]),
                        "ion": vals[5],
                        "polarity": pol,
                    }
                    break
    except Exception:
        pass
    return h_type, table_row


def batch_convert_docx_to_pdf_windows(docx_to_pdf: List[Tuple[str, str]]) -> Dict[str, bool]:
    """Convert multiple .docx HRMS reports to PDF in a single Word COM session."""
    results: Dict[str, bool] = {src: False for src, _ in docx_to_pdf}
    if not docx_to_pdf or os.name != "nt":
        return results
    # Write mapping JSON to temp file to avoid shell escaping issues with Unicode paths
    import tempfile as _tf
    fd, map_path = _tf.mkstemp(suffix=".json")
    os.close(fd)
    try:
        Path(map_path).write_text(
            json.dumps([{"src": os.path.abspath(s), "dst": os.path.abspath(d)} for s, d in docx_to_pdf], ensure_ascii=False),
            encoding="utf-8",
        )
        ps = (
            f"$items = Get-Content -LiteralPath '{map_path}' -Raw -Encoding UTF8 | ConvertFrom-Json; "
            "$w = New-Object -ComObject Word.Application; $w.Visible = $false; $w.DisplayAlerts = 0; "
            "try { foreach ($it in $items) { "
            "  try { $doc = $w.Documents.Open($it.src, $false, $true); $doc.ExportAsFixedFormat($it.dst, 17); $doc.Close($false) } "
            "  catch { Write-Warning ('Failed: ' + $it.src + ' :: ' + $_.Exception.Message) } "
            "} } finally { $w.Quit() }"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=False)
        for src, dst in docx_to_pdf:
            results[src] = os.path.isfile(dst) and os.path.getsize(dst) > 0
    finally:
        if os.path.exists(map_path):
            os.remove(map_path)
    return results


def _pick_single_hrms_trace_clip(page, target_mz: Optional[float] = None) -> Optional[fitz.Rect]:
    """
    Detect multi-trace HRMS report pages (e.g., full-scan + zoomed target-ion trace) and return
    a tight crop around the SINGLE trace matching target_mz with the narrowest m/z window.
    """
    words = page.get_text("words")
    # Locate bottom boundary above Formula Calculator table (if present)
    cut_bot = page.rect.height - 20
    fc_hits = page.search_for("Formula Calculator")
    if fc_hits:
        cut_bot = min(r.y0 for r in fc_hits) - 4

    # Locate top boundary below 'MS spectra' / 'User Spectra' header (if present)
    cut_top = 0.0
    for marker in ("MS spectra", "User Spectra"):
        mh = page.search_for(marker)
        if mh:
            cand_top = max(r.y1 for r in mh) + 4
            if cand_top < cut_bot - 120:
                cut_top = max(cut_top, cand_top)

    # Find horizontal separator bands where EMF plots live via 'Spectrum from' or IMG anchors
    spec_anchors = []
    for h in page.search_for("Spectrum from"):
        if cut_top <= h.y0 <= cut_bot:
            spec_anchors.append(h.y0)
    if not spec_anchors:
        for inf in page.get_image_info():
            bb = inf["bbox"]
            # Small intensity-label images inside EMF traces live near trace bottom
            if cut_top <= bb[1] <= cut_bot and (bb[3] - bb[1]) < 30 and (bb[2] - bb[0]) < 30:
                spec_anchors.append(bb[1])
    spec_anchors.sort()

    # Check if there are 2+ stacked traces
    # Cluster anchors separated by > 100 pt
    bands = []
    if len(spec_anchors) >= 2:
        # Use image/title y-coordinates to build top/bottom crop windows
        # Prefer actual mid-gap split between two distinct 'Spectrum' or small IMG clusters
        clusters = [[spec_anchors[0]]]
        for y in spec_anchors[1:]:
            if y - clusters[-1][-1] > 100:
                clusters.append([y])
            else:
                clusters[-1].append(y)
        if len(clusters) >= 2:
            # Check if anchors are bottom-anchored (tiny rotated EMF 'Intensity' icons) vs top-anchored ('Spectrum from')
            is_top_anchored = bool(page.search_for("Spectrum from"))
            if is_top_anchored:
                for ci in range(len(clusters)):
                    y0 = max(cut_top, clusters[ci][0] - 4)
                    y1 = (clusters[ci + 1][0] - 8) if (ci + 1 < len(clusters)) else cut_bot
                    bands.append((y0, y1))
            else:
                # Bottom/mid-anchored: split midway between last icon of band i and top of band i+1
                # Better: measure vertical span from cut_top to cut_bot
                mid_y = 0.5 * (cut_top + cut_bot)
                bands.append((cut_top, mid_y))
                bands.append((mid_y, cut_bot))

    if len(bands) >= 2:
        scored = []
        for bi, (y0, y1) in enumerate(bands):
            # Look at words inside this band for numeric m/z tick labels & target_mz presence
            nums = []
            has_target_exact = False
            for w in words:
                wx0, wy0, wx1, wy1, wt = w[0], w[1], w[2], w[3], w[4]
                if not (y0 <= 0.5 * (wy0 + wy1) <= y1):
                    continue
                if target_mz is not None:
                    m_pk = re.search(r"(\d{2,4}\.\d{3,5})", wt)
                    if m_pk and abs(float(m_pk.group(1)) - target_mz) <= 0.05:
                        has_target_exact = True
                # Collect integer x-axis ticks (exclude huge intensity numbers / tiny decimals)
                if re.fullmatch(r"\d{2,4}", wt.strip()):
                    val = float(wt.strip())
                    if 40 <= val <= 3000:
                        nums.append(val)
            # Estimate horizontal span from axis-row tick labels (bottom 35% of band)
            axis_y0 = y0 + 0.65 * (y1 - y0)
            axis_ticks = []
            for w in words:
                wy_mid = 0.5 * (w[1] + w[3])
                if axis_y0 <= wy_mid <= y1 and re.fullmatch(r"\d{2,4}", w[4].strip()):
                    val = float(w[4].strip())
                    if 40 <= val <= 3000:
                        axis_ticks.append(val)
            if len(axis_ticks) >= 3:
                lo_t, hi_t = min(axis_ticks), max(axis_ticks)
                span = hi_t - lo_t
                in_rng = (target_mz is not None) and (lo_t - 2 <= target_mz <= hi_t + 2)
            else:
                span = (max(nums) - min(nums)) if len(nums) >= 2 else 9999.0
                in_rng = has_target_exact
            # Prefer: contains target_mz -> narrowest span (zoomed molecular-ion window!)
            scored.append((0 if in_rng else 1, 0 if has_target_exact else 1, span, y0, y1))
        scored.sort()
        _, _, _, by0, by1 = scored[0]
        # Guarantee zero bleed of a second trace's 'Spectrum from' header at the bottom edge
        for h_extra in page.search_for("Spectrum from"):
            if (by0 + 40) < h_extra.y0 < by1:
                by1 = h_extra.y0 - 6
        return fitz.Rect(0, max(0.0, by0), page.rect.width, min(page.rect.height, by1))

    # Single-trace PDF fallback: crop above 'Formula Calculator' and below header if present
    if cut_bot < page.rect.height - 25 or cut_top > 0:
        return fitz.Rect(0, max(0.0, cut_top), page.rect.width, min(page.rect.height, cut_bot))
    return None


def render_hrms_pdf_to_png(pdf_path: Path, out_png: Path, dpi: int = 300, crop_above_table: bool = False,
                           target_mz: Optional[float] = None) -> str:
    """Render page 1 of HRMS PDF to a trimmed PNG, isolating the single zoomed target-mass trace when available."""
    doc = fitz.open(str(pdf_path))
    try:
        page = doc[0]
        clip = _pick_single_hrms_trace_clip(page, target_mz=target_mz) if crop_above_table else None
        if clip is None and crop_above_table:
            hits = page.search_for("Formula Calculator")
            if hits:
                cut_y = min(r.y0 for r in hits) - 4
                if cut_y > 120:
                    clip = fitz.Rect(0, 0, page.rect.width, cut_y)
        pix = page.get_pixmap(dpi=dpi, alpha=False, clip=clip)
        im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        im = trim_whitespace(im, pad=12)
        im.save(str(out_png), dpi=(dpi, dpi))
    finally:
        doc.close()
    return str(out_png)


def match_file_to_compound(fp: Path, candidates: List[Tuple[str, str, List[str]]]) -> Tuple[Optional[str], str]:
    """
    Match file stem against list of (compound_stem, norm_key, tokens).
    Never guesses ambiguous multi-hits: returns (None, reason) if 0 or >1 equal-best matches.
    """
    fn_low = fp.stem.lower()
    fn_norm, fn_tokens = strip_for_match(fp.stem)
    fn_alnum = re.sub(r"[^a-z0-9]+", "", fn_low)

    # Tier 1: exact normalized match
    exact = [c[0] for c in candidates if c[1] and c[1] == fn_norm]
    if len(exact) == 1:
        return exact[0], "exact"
    if len(exact) > 1:
        return None, f"ambiguous exact match: {exact}"

    # Tier 2: longest unambiguous compound key (>= 3 chars) appearing in filename
    sub_hits = []
    for c_stem, c_norm, c_tokens in candidates:
        if len(c_norm) >= 3 and c_norm in fn_alnum:
            sub_hits.append((len(c_norm), c_stem))
    if sub_hits:
        max_len = max(h[0] for h in sub_hits)
        best = sorted(set(h[1] for h in sub_hits if h[0] == max_len))
        if len(best) == 1:
            return best[0], "substring"
        return None, f"ambiguous substring match: {best}"

    # Tier 3: unambiguous ancestor-folder name match (handles nested X-ray/olex2/temp layouts)
    for anc in list(fp.parents)[:3]:
        par_alnum = re.sub(r"[^a-z0-9]+", "", anc.name.lower())
        if not par_alnum:
            continue
        par_hits = [(len(c[1]), c[0]) for c in candidates if len(c[1]) >= 3 and c[1] in par_alnum]
        if par_hits:
            max_len = max(h[0] for h in par_hits)
            best = sorted(set(h[1] for h in par_hits if h[0] == max_len))
            if len(best) == 1:
                return best[0], "parent_folder"
            return None, f"ambiguous parent-folder match: {best}"

    return None, "unmatched"


def main() -> None:
    ap = argparse.ArgumentParser(description="One-command SI / Chinese Thesis Appendix builder from modality folders.")
    ap.add_argument("--nmr-dir", default="", help="Folder (or single .mnova) containing processed NMR data.")
    ap.add_argument("--hrms-dir", default="", help="Folder (or file) containing HRMS PDFs or report images.")
    ap.add_argument("--ir-dir", default="", help="Folder (or file) containing IR PDFs or images.")
    ap.add_argument("--ecd-dir", default="", help="Folder (or file) containing ECD/UV PDFs or images.")
    ap.add_argument("--xray-dir", default="", help="Folder containing .cif files and crystal structure images.")
    ap.add_argument("--compound-map", default="", help="Optional JSON mapping raw stem -> display ID or {id, is_new}.")
    ap.add_argument("--profile", choices=("thesis_zh", "jmc_en"), default="thesis_zh",
                    help="Output style: thesis_zh (Chinese thesis appendix) or jmc_en (JMC/ACS English SI).")
    ap.add_argument("--output", required=True, help="Output .docx path.")
    ap.add_argument("--title", default="", help="Appendix heading (thesis_zh) or manuscript title (jmc_en).")
    ap.add_argument("--authors", default="", help="Authors line (jmc_en).")
    ap.add_argument("--affiliation", action="append", default=[], help="Affiliation line (repeatable, jmc_en).")
    ap.add_argument("--odd-header", default="", help="Odd-page header text (thesis_zh).")
    ap.add_argument("--even-header", default="", help="Even-page header text (thesis_zh).")
    ap.add_argument("--start-page", type=int, default=1, help="Starting page number (thesis_zh).")
    ap.add_argument("--dpi", type=int, default=0, help="Override image DPI (default: 300 thesis_zh / 240 jmc_en).")
    ap.add_argument("--range-1h", default="", help="Optional fixed 1H zoom 'lo,hi' in ppm.")
    ap.add_argument("--range-13c", default="", help="Optional fixed 13C zoom 'lo,hi' in ppm.")
    ap.add_argument("--keep-impurities", action="store_true", help="Keep grey non-compound NMR ticks visible.")
    ap.add_argument("--auto-multiplets", choices=("off", "auto", "force"), default="off",
                    help="Pass through to prepare_nmr_assets.py for 1H multiplet text fallback.")
    ap.add_argument("--keep-duplicates", action="store_true", help="Keep duplicate NMR pages.")
    ap.add_argument("--keep-png", action="store_true", help="Keep converted PNG images in output folder.")
    ap.add_argument("--keep-pdf", action="store_true", help="Keep intermediate Mnova vector PDFs.")
    ap.add_argument("--save-mnova", action="store_true", help="Save separate display-cleaned .mnova copies.")
    ap.add_argument("--link-traces", action="store_true", help="Link 1D traces onto 2D axes.")
    ap.add_argument("--update-toc", action="store_true", help="Refresh Word TOC & SEQ FigureS fields via Word COM on Windows.")
    ap.add_argument("--dry-run-manifest", action="store_true", help="Stop after writing si_manifest.json and matching_report.md.")
    ap.add_argument("--debug-artifacts", action="store_true", help="Keep intermediate JSON/TSV/matching_report.md alongside DOCX + NMR_extracted.txt.")
    args = ap.parse_args()

    out_docx = Path(args.output).resolve()
    out_dir = out_docx.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    dpi = args.dpi if args.dpi > 0 else (300 if args.profile == "thesis_zh" else 240)

    cmap_raw = json.loads(Path(args.compound_map).read_text(encoding="utf-8-sig")) if args.compound_map else {}
    def display_info(stem: str) -> Tuple[str, bool]:
        val = cmap_raw.get(stem)
        if isinstance(val, dict):
            return str(val.get("id") or stem), bool(val.get("is_new", True))
        if isinstance(val, str) and val.strip():
            return val.strip(), True
        return stem, True

    tmp_ctx = None
    if args.keep_png:
        asset_dir = out_dir / "_assets_png"
        asset_dir.mkdir(parents=True, exist_ok=True)
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="si_assets_")
        asset_dir = Path(tmp_ctx.name)

    nmr_out_dir = out_dir if args.keep_png else (asset_dir / "nmr")
    nmr_out_dir.mkdir(parents=True, exist_ok=True)
    audit_path = nmr_out_dir / "nmr_audit.json"

    report_lines: List[str] = [
        f"# Asset Matching & Audit Report ({args.profile})",
        "",
    ]

    try:
        # 1. Prepare NMR assets (strictly read-only on source .mnova)
        stems: List[str] = []
        if args.nmr_dir:
            cmd_nmr = [
                sys.executable, os.path.join(SCRIPT_DIR, "prepare_nmr_assets.py"),
                "--input-dir", args.nmr_dir,
                "--output-dir", str(nmr_out_dir),
                "--profile", args.profile,
                "--dpi", str(dpi),
                "--recursive",
            ]
            for flag, on in (
                ("--keep-impurities", args.keep_impurities),
                ("--keep-duplicates", args.keep_duplicates),
                ("--keep-pdf", args.keep_pdf),
                ("--save-mnova", args.save_mnova),
                ("--link-traces", args.link_traces),
            ):
                if on:
                    cmd_nmr.append(flag)
            if args.range_1h:
                cmd_nmr.extend(["--range-1h", args.range_1h])
            if args.range_13c:
                cmd_nmr.extend(["--range-13c", args.range_13c])
            if args.auto_multiplets != "off":
                cmd_nmr.extend(["--auto-multiplets", args.auto_multiplets])
            subprocess.run(cmd_nmr, check=True)
            if audit_path.is_file():
                # Always keep NMR_extracted.txt in out_dir; keep audit/inventory JSON/TSV only with --debug-artifacts
                txt_src = nmr_out_dir / "NMR_extracted.txt"
                if txt_src.is_file() and nmr_out_dir != out_dir:
                    shutil.copyfile(txt_src, out_dir / "NMR_extracted.txt")
                if args.debug_artifacts:
                    for fn in ("nmr_audit.json", "inventory.tsv"):
                        sp = nmr_out_dir / fn
                        if sp.is_file() and nmr_out_dir != out_dir:
                            shutil.copyfile(sp, out_dir / fn)
                audit_data = json.loads(audit_path.read_text(encoding="utf-8-sig"))
                stems = [r["stem"] for r in audit_data.get("results", []) if r.get("status") == "OK"]
            else:
                # Bruker fallback ran
                audit_data = {"profile": args.profile, "source_preservation_ok": True, "results": []}
                audit_path.write_text(json.dumps(audit_data, ensure_ascii=False, indent=2), encoding="utf-8")
                bruker_p = nmr_out_dir / "bruker_audit.json"
                if args.debug_artifacts and bruker_p.is_file() and nmr_out_dir != out_dir:
                    shutil.copyfile(bruker_p, out_dir / "bruker_audit.json")
                report_lines.append("- **Note**: No `.mnova` processed files were used (or Mnova was unavailable); ran read-only Bruker metadata fallback (`bruker_audit.json`). Process/calibrate NMR in MestReNova first for publication spectrum figures.")
        else:
            audit_data = {"profile": args.profile, "source_preservation_ok": True, "results": []}
            audit_path.write_text(json.dumps(audit_data, ensure_ascii=False, indent=2), encoding="utf-8")

        # Seed candidate list from NMR stems + compound map keys + standalone CIF stems if NMR is empty
        all_seed_stems = list(dict.fromkeys(stems + list(cmap_raw.keys())))
        cif_files = collect_files(args.xray_dir, {".cif"})
        if not all_seed_stems and cif_files:
            all_seed_stems = [cf.stem for cf in cif_files]
        # Also allow compound-only stems from HRMS/IR/ECD when NMR dir wasn't passed
        if not all_seed_stems:
            for d_arg in (args.hrms_dir, args.ir_dir, args.ecd_dir):
                for fp in collect_files(d_arg, DOC_IMG_EXTS):
                    k, _ = strip_for_match(fp.stem)
                    if k and fp.stem not in all_seed_stems:
                        all_seed_stems.append(fp.stem)

        candidates = [(st, *strip_for_match(st)) for st in all_seed_stems]
        extras_cpds: Dict[str, dict] = {}
        for st in all_seed_stems:
            cid, is_new = display_info(st)
            extras_cpds[st] = {"id": cid, "is_new": is_new}

        report_lines.append("## Matched Assets")
        unmatched_lines: List[str] = []

        # 2. Match HRMS files (PDF, images, AND .docx instrument reports!)
        # Sort matches so Tier-1 exact matches ALWAYS win before Tier-2 substring / Tier-3 ancestor matches!
        tier_rank = {"exact": 0, "substring": 1, "parent_folder": 2}
        hrms_files = collect_files(args.hrms_dir, HRMS_EXTS)
        hrms_scored = []
        for fp in hrms_files:
            m_stem, reason = match_file_to_compound(fp, candidates)
            hrms_scored.append((tier_rank.get(reason, 9), fp.name.lower(), fp, m_stem, reason))
        hrms_scored.sort(key=lambda x: (x[0], x[1]))

        docx_hrms_queue: List[Tuple[str, Path, Path, str, Optional[dict], str]] = []
        for _, _, fp, m_stem, reason in hrms_scored:
            if m_stem is None:
                unmatched_lines.append(f"- HRMS `{fp.name}` — {reason}")
                continue
            if "hrms" in extras_cpds[m_stem]:
                unmatched_lines.append(f"- HRMS `{fp.name}` — extra candidate for `{m_stem}` (already matched `{Path(extras_cpds[m_stem]['hrms']['source']).name}`); skipped.")
                continue
            if fp.suffix.lower() == ".docx":
                h_type, h_tbl = parse_hrms_docx_table(fp)
                safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", fp.stem)
                tmp_pdf = asset_dir / "hrms" / f"{safe_stem}.pdf"
                tmp_pdf.parent.mkdir(parents=True, exist_ok=True)
                docx_hrms_queue.append((m_stem, fp, tmp_pdf, h_type, h_tbl, reason))
                extras_cpds[m_stem]["hrms"] = {"source": str(fp)}  # reserve slot
            else:
                h_type, h_tbl = parse_hrms_pdf_info(fp)
                t_mz = None
                if h_tbl and h_tbl.get("measured_mz"):
                    try:
                        t_mz = float(h_tbl["measured_mz"])
                    except ValueError:
                        t_mz = None
                if fp.suffix.lower() == ".pdf" and h_tbl:
                    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", fp.stem)
                    out_png = asset_dir / "hrms" / f"{safe_stem}_HRMS.png"
                    png_p = render_hrms_pdf_to_png(fp, out_png, dpi=dpi, crop_above_table=True, target_mz=t_mz)
                else:
                    png_p = convert_to_png(fp, asset_dir / "hrms", "HRMS", dpi=dpi)
                extras_cpds[m_stem]["hrms"] = {"type": h_type, "image": png_p, "source": str(fp)}
                if h_tbl:
                    extras_cpds[m_stem]["hrms"]["table"] = h_tbl
                report_lines.append(f"- `{m_stem}` ← HRMS `{fp.name}` ({h_type}, {reason}{' + parsed table' if h_tbl else ''})")

        if docx_hrms_queue:
            print(f"Converting {len(docx_hrms_queue)} HRMS .docx report(s) via Word COM (single batch)...")
            conv_map = batch_convert_docx_to_pdf_windows([(str(q[1]), str(q[2])) for q in docx_hrms_queue])
            for m_stem, fp, tmp_pdf, h_type, h_tbl, reason in docx_hrms_queue:
                safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", fp.stem)
                out_png = asset_dir / "hrms" / f"{safe_stem}_HRMS.png"
                if conv_map.get(str(fp)) and tmp_pdf.is_file():
                    t_mz = None
                    if h_tbl and h_tbl.get("measured_mz"):
                        try:
                            t_mz = float(h_tbl["measured_mz"])
                        except ValueError:
                            t_mz = None
                    png_p = render_hrms_pdf_to_png(tmp_pdf, out_png, dpi=dpi, crop_above_table=bool(h_tbl), target_mz=t_mz)
                    extras_cpds[m_stem]["hrms"] = {"type": h_type, "image": png_p, "source": str(fp)}
                    if h_tbl:
                        extras_cpds[m_stem]["hrms"]["table"] = h_tbl
                    report_lines.append(f"- `{m_stem}` ← HRMS `{fp.name}` ({h_type}, {reason}{' + parsed table' if h_tbl else ''})")
                else:
                    extras_cpds[m_stem].pop("hrms", None)
                    unmatched_lines.append(f"- HRMS `.docx` `{fp.name}` — Word COM conversion unavailable or failed (install Microsoft Word or export PDF first).")

        # 3. Match IR files
        for fp in collect_files(args.ir_dir, DOC_IMG_EXTS):
            m_stem, reason = match_file_to_compound(fp, candidates)
            if m_stem is None:
                unmatched_lines.append(f"- IR `{fp.name}` — {reason}")
                continue
            if "ir" in extras_cpds[m_stem]:
                unmatched_lines.append(f"- IR `{fp.name}` — extra candidate for `{m_stem}`; skipped.")
                continue
            png_p = convert_to_png(fp, asset_dir / "ir", "IR", dpi=dpi)
            extras_cpds[m_stem]["ir"] = {"image": png_p, "source": str(fp)}
            report_lines.append(f"- `{m_stem}` ← IR `{fp.name}` ({reason})")

        # 4. Match ECD / UV files (supports multiple per compound if UV + ECD)
        for fp in collect_files(args.ecd_dir, DOC_IMG_EXTS):
            m_stem, reason = match_file_to_compound(fp, candidates)
            if m_stem is None:
                unmatched_lines.append(f"- ECD/UV `{fp.name}` — {reason}")
                continue
            name_low = fp.stem.lower()
            is_uv = ("uv" in name_low) and ("ecd" not in name_low) and not re.search(r"(^|[^a-z])cd([^a-z]|$)", name_low)
            key = "uv" if is_uv else "ecd"
            if key in extras_cpds[m_stem]:
                unmatched_lines.append(f"- {key.upper()} `{fp.name}` — extra candidate for `{m_stem}`; skipped.")
                continue
            png_p = convert_to_png(fp, asset_dir / key, key.upper(), dpi=dpi)
            extras_cpds[m_stem][key] = {"image": png_p, "source": str(fp)}
            report_lines.append(f"- `{m_stem}` ← {key.upper()} `{fp.name}` ({reason})")

        # 5. Match X-ray CIFs + crystal images (rank duplicates by completeness: fewest missing_fields wins!)
        xray_imgs = collect_files(args.xray_dir, IMAGE_EXTS)
        cifs_by_stem: Dict[str, List[Tuple[Path, dict, str]]] = {}
        unmatched_cifs: List[Path] = []
        for cf in cif_files:
            m_stem, reason = match_file_to_compound(cf, candidates)
            if m_stem is None:
                unmatched_cifs.append(cf)
                continue
            cid, _ = display_info(m_stem)
            parsed = parse_cif_file(cf, compound_id=cid)
            cifs_by_stem.setdefault(m_stem, []).append((cf, parsed, reason))

        xrays_list: List[dict] = []
        matched_x_imgs = set()
        for m_stem, opts in cifs_by_stem.items():
            # Rank: fewest missing fields, prefer non-temp path only as tie-breaker, then larger file
            opts.sort(key=lambda item: (
                len(item[1].get("missing_fields", [])),
                1 if ("olex2" in str(item[0]).lower() and "temp" in str(item[0]).lower()) else 0,
                -item[0].stat().st_size,
            ))
            cf, parsed, reason = opts[0]
            cid, _ = display_info(m_stem)
            # Find crystal image relative to compound folder (check parent, grandparent, or stem-parent)
            search_roots = {cf.parent, cf.parent.parent}
            if "olex2" in str(cf).lower():
                search_roots.add(cf.parent.parent.parent)
            x_img_path = ""
            same_tree = [im for im in xray_imgs if im.parent in search_roots and im not in matched_x_imgs]
            if len(same_tree) == 1:
                x_img_path = convert_to_png(same_tree[0], asset_dir / "xray", "XRAY", dpi=dpi)
                matched_x_imgs.add(same_tree[0])
            else:
                for im in xray_imgs:
                    if im in matched_x_imgs:
                        continue
                    im_stem, _ = match_file_to_compound(im, candidates)
                    if im_stem == m_stem:
                        x_img_path = convert_to_png(im, asset_dir / "xray", "XRAY", dpi=dpi)
                        matched_x_imgs.add(im)
                        break
            parsed["image"] = x_img_path
            parsed["caption"] = (
                f"化合物**{cid}**的单晶结构图" if args.profile == "thesis_zh"
                else f"X-ray crystal structure of **{cid}**."
            )
            parsed["experimental"] = parsed["experimental_en"]
            parsed["crystal_data"] = parsed["crystal_data_en"]
            xrays_list.append(parsed)
            note_dup = f", picked best of {len(opts)} CIFs" if len(opts) > 1 else ""
            report_lines.append(f"- `{m_stem}` ← CIF `{cf.name}` ({reason}{note_dup}{', + image' if x_img_path else ', no image'})")
            if parsed["missing_fields"]:
                unmatched_lines.append(f"- CIF `{cf.name}` ({m_stem}) missing fields: {', '.join(parsed['missing_fields'])}")

        for cf in unmatched_cifs:
            unmatched_lines.append(f"- CIF `{cf.name}` — unmatched")

        # Report unmatched images left over in xray-dir
        for im in xray_imgs:
            if im not in matched_x_imgs:
                unmatched_lines.append(f"- X-ray image `{im.name}` — unmatched")

        # 6. Build manifest via build_si_manifest.py
        extras_obj = {
            "_meta": {
                "title": args.title or (
                    "附录1 新化合物的重要谱图" if args.profile == "thesis_zh" else "[INSERT MANUSCRIPT TITLE]"
                ),
                "authors": args.authors or "[INSERT AUTHOR NAMES]",
                "affiliations": args.affiliation or ["[INSERT AFFILIATIONS]"],
                "odd_header": args.odd_header or "学位论文",
                "even_header": args.even_header or "附录1 新化合物的重要谱图",
                "start_page": args.start_page,
                "xrays": xrays_list,
            },
            "compounds": extras_cpds,
        }
        keep_meta = args.debug_artifacts or args.dry_run_manifest
        meta_dir = out_dir if keep_meta else asset_dir
        extras_path = meta_dir / "extras_auto.json"
        extras_path.write_text(json.dumps(extras_obj, ensure_ascii=False, indent=2), encoding="utf-8")

        manifest_path = meta_dir / "si_manifest.json"
        cmd_man = [
            sys.executable, os.path.join(SCRIPT_DIR, "build_si_manifest.py"),
            "--audit", str(audit_path),
            "--extras", str(extras_path),
            "--profile", args.profile,
            "--output", str(manifest_path),
        ]
        subprocess.run(cmd_man, check=True)

        # Append warnings from manifest to matching report (persisted only with --debug-artifacts / --dry-run-manifest)
        man_data = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        if unmatched_lines:
            report_lines.extend(["", "## Unmatched / Ambiguous Items (Review Required)", *unmatched_lines])
        if man_data.get("audit_warnings"):
            report_lines.extend(["", "## Analytical Data Audit Warnings", *[f"- {w}" for w in man_data["audit_warnings"]]])
        if keep_meta:
            rep_path = out_dir / "matching_report.md"
            rep_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
            print(f"Matching report saved to: {rep_path}")
        elif unmatched_lines:
            print(f"Unmatched/skipped items ({len(unmatched_lines)}):")
            for ul in unmatched_lines:
                print(" ", ul)

        if args.dry_run_manifest:
            print("Dry run finished (skipped Word build).")
            return

        # 7. Build final Word document
        cmd_doc = [
            sys.executable, os.path.join(SCRIPT_DIR, "build_si_from_manifest.py"),
            "--manifest", str(manifest_path),
            "--output", str(out_docx),
            "--profile", args.profile,
        ]
        if args.update_toc:
            cmd_doc.append("--update-toc")
        subprocess.run(cmd_doc, check=True)

        # Remove intermediate extras_auto.json so output stays spotless
        if extras_path.exists():
            os.remove(extras_path)
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    main()
