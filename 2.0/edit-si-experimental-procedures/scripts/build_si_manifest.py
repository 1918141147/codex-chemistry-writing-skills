#!/usr/bin/env python3
"""
Deterministic SI / Chinese Thesis Appendix manifest builder from nmr_audit.json
plus optional IR, HRMS, UV, ECD, and X-ray crystallographic records.

Profiles:
  - jmc_en    (default): 1H -> 13C -> HSQC -> COSY -> HMBC -> NOESY/ROESY -> HRMS -> IR/UV/ECD
                         English left-aligned captions ("Figure S{n}."), 2 per page.
  - thesis_zh          : Fixed 4-page / 8-figure Chinese thesis appendix rhythm:
                           Page 1: 1H-NMR + 13C-NMR (BB+DEPT) [fallback: standalone 13C]
                           Page 2: HSQC + HMBC
                           Page 3: 1H-1H COSY + NOESY [fallback: ROESY]
                           Page 4: IR + HR-ESI-MS / HR-EI-MS (portrait tall table auto solo page)
                           Optional UV / ECD paired 2 per page + X-ray crystal figures/tables.
"""

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

SOLVENT_MARKUP = {
    "cdcl3": "CDCl_{3}",
    "chloroformd": "CDCl_{3}",
    "chloroform": "CDCl_{3}",
    "meod": "CD_{3}OD",
    "cd3od": "CD_{3}OD",
    "methanol": "CD_{3}OD",
    "methanold4": "CD_{3}OD",
    "dmso": "DMSO-d_{6}",
    "dmsod6": "DMSO-d_{6}",
    "acetone": "Acetone-d_{6}",
    "acetoned6": "Acetone-d_{6}",
    "cd3cn": "CD_{3}CN",
    "mecn": "CD_{3}CN",
    "d2o": "D_{2}O",
    "c6d6": "C_{6}D_{6}",
    "pyridine": "C_{5}D_{5}N",
    "pyridined5": "C_{5}D_{5}N",
}


def fmt_solvent(raw: str, markup: bool = True) -> str:
    if not raw:
        return "solvent"
    k = re.sub(r"[^a-z0-9]", "", raw.lower())
    val = SOLVENT_MARKUP.get(k, raw)
    if not markup:
        return val.replace("_{", "").replace("}", "")
    return val


def image_aspect(path: str) -> Optional[Tuple[int, int, float]]:
    if not path or not os.path.isfile(path):
        return None
    with Image.open(path) as im:
        w, h = im.size
        return w, h, (h / w if w > 0 else 1.0)


def parse_formula(formula: str) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for elem, num in re.findall(r"([A-Z][a-z]?)(\d*)", formula):
        counts[elem] = counts.get(elem, 0) + (int(num) if num else 1)
    return counts


def validate_hrms_record(cpd_id: str, hrms: dict) -> List[str]:
    warns: List[str] = []
    ion = str(hrms.get("ion") or "").replace(" ", "")
    pol = str(hrms.get("polarity") or "").lower()
    cal_mz = hrms.get("cal_mz")
    meas_mz = hrms.get("measured_mz")
    ion_formula = str(hrms.get("ion_formula") or "").replace(" ", "")

    if pol == "positive" and ion.endswith("-"):
        warns.append(f"{cpd_id} HRMS conflict: positive polarity paired with negative ion '{ion}'.")
    if pol == "negative" and ion.endswith("+"):
        warns.append(f"{cpd_id} HRMS conflict: negative polarity paired with positive ion '{ion}'.")

    if ion_formula and ("[M+H]+" in ion or "[M-H]-" in ion):
        fc = parse_formula(ion_formula)
        if "C" in fc and "H" in fc:
            n_count = fc.get("N", 0)
            h_count = fc.get("H", 0)
            if (n_count % 2 == 0) and (h_count % 2 == 0):
                warns.append(
                    f"{cpd_id} HRMS check: ion '{ion}' with formula '{ion_formula}' has even N ({n_count}) and even H ({h_count}) "
                    "(verify whether neutral formula was used instead of ion formula)."
                )

    if cal_mz is not None and meas_mz is not None:
        try:
            c_v, m_v = float(cal_mz), float(meas_mz)
            calc_ppm = (m_v - c_v) / c_v * 1e6
            rep_ppm = hrms.get("error_ppm")
            if rep_ppm not in (None, ""):
                try:
                    if abs(float(rep_ppm) - calc_ppm) > 0.35:
                        warns.append(
                            f"{cpd_id} HRMS ppm mismatch: reported {rep_ppm} ppm vs calculated {calc_ppm:+.2f} ppm "
                            f"(calcd {c_v}, found {m_v})."
                        )
                except ValueError:
                    pass
            elif abs(calc_ppm) > 5.0:
                warns.append(f"{cpd_id} HRMS mass error {calc_ppm:+.2f} ppm exceeds ±5 ppm.")
        except ValueError:
            warns.append(f"{cpd_id} HRMS non-numeric m/z values (calcd={cal_mz}, found={meas_mz}).")
    return warns


def pick_best_nmr_pages(pages: List[dict], profile: str) -> List[Tuple[str, dict]]:
    by_tag: Dict[str, List[dict]] = {}
    for p in pages:
        by_tag.setdefault(p.get("tag", "OTHER"), []).append(p)

    selected: List[Tuple[str, dict]] = []
    if profile == "thesis_zh":
        if "1H" in by_tag:
            selected.append(("1H", by_tag["1H"][0]))
        if "13C_BB_DEPT" in by_tag:
            selected.append(("13C_BB_DEPT", by_tag["13C_BB_DEPT"][0]))
        elif "13C" in by_tag:
            selected.append(("13C", by_tag["13C"][0]))
        for slot in ("HSQC", "HMBC", "COSY"):
            if slot in by_tag:
                selected.append((slot, by_tag[slot][0]))
        if "NOESY" in by_tag:
            selected.append(("NOESY", by_tag["NOESY"][0]))
        elif "ROESY" in by_tag:
            selected.append(("ROESY", by_tag["ROESY"][0]))
    else:
        for slot in ("1H", "13C", "HSQC", "COSY", "HMBC", "NOESY", "ROESY"):
            if slot in by_tag:
                selected.append((slot, by_tag[slot][0]))
    return selected


def build_nmr_caption(profile: str, cpd_id: str, slot: str, p: dict, is_new: bool = True) -> str:
    raw_solv = str(p.get("solv") or "").strip()
    solv = fmt_solvent(raw_solv, markup=True) if raw_solv else "==[待核溶剂]=="
    f1d = p.get("freqs_1d") or []
    f1 = p.get("freq_f1")
    f2 = p.get("freq_f2")

    # Build compact yellow-highlighted warning tag ONLY for genuinely missing data (not minor drift/offset)
    warns = p.get("warnings") or []
    short_flags: List[str] = []
    for w in warns:
        if "no saved integrals" in w.lower():
            short_flags.append("缺少积分" if profile == "thesis_zh" else "no integrals")
        elif "no saved peaks" in w.lower():
            short_flags.append("缺少峰标" if profile == "thesis_zh" else "no peaks")
    flag_suffix = ""
    if short_flags:
        joined = "；".join(short_flags) if profile == "thesis_zh" else "; ".join(short_flags)
        flag_suffix = f" ==[待核：{joined}]==" if profile == "thesis_zh" else f" ==[CHECK: {joined}]=="

    if profile == "thesis_zh":
        pw = "新化合物" if is_new else "化合物"
        if slot == "1H":
            f_txt = f"{f1} MHz" if f1 else "==[待核MHz]=="
            return f"{pw}**{cpd_id}**的^{{1}}H-NMR谱（{f_txt}, {solv}）{flag_suffix}"
        if slot == "13C_BB_DEPT":
            bb_f = [x.get("mhz") for x in f1d if not x.get("is_dept") and x.get("mhz")]
            dp_f = [x.get("mhz") for x in f1d if x.get("is_dept") and x.get("mhz")]
            parts = [str(x) for x in (bb_f[:1] + dp_f[:1])]
            freq_txt = "+".join(parts) if parts else (str(f1) if f1 else "")
            f_disp = f"{freq_txt} MHz" if freq_txt else "==[待核MHz]=="
            return f"{pw}**{cpd_id}**的^{{13}}C-NMR（BB+DEPT）谱（{f_disp}, {solv}）{flag_suffix}"
        if slot == "13C":
            f_txt = f"{f1} MHz" if f1 else "==[待核MHz]=="
            return f"{pw}**{cpd_id}**的^{{13}}C-NMR谱（{f_txt}, {solv}）{flag_suffix}"
        if slot in ("HSQC", "HMBC"):
            h_mhz = f2 if str(p.get("nuc_f2", "")).upper() == "1H" else f1
            c_mhz = f1 if str(p.get("nuc_f1", "")).upper() == "13C" else f2
            cond = f"（{h_mhz}, {c_mhz} MHz, {solv}）" if (h_mhz and c_mhz) else f"（==[待核MHz]==, {solv}）"
            return f"{pw}**{cpd_id}**的{slot}谱{cond}{flag_suffix}"
        if slot == "COSY":
            h_mhz = f2 or f1
            f_txt = f"{h_mhz} MHz" if h_mhz else "==[待核MHz]=="
            return f"{pw}**{cpd_id}**的^{{1}}H-^{{1}}H COSY谱（{f_txt}, {solv}）{flag_suffix}"
        if slot in ("NOESY", "ROESY", "TOCSY"):
            h_mhz = f2 or f1
            f_txt = f"{h_mhz} MHz" if h_mhz else "==[待核MHz]=="
            return f"{pw}**{cpd_id}**的{slot}谱（{f_txt}, {solv}）{flag_suffix}"
        return f"{pw}**{cpd_id}**的{slot}谱（{solv}）{flag_suffix}"
    else:
        if slot == "1H":
            f_txt = f"{f1} MHz" if f1 else "==[MISSING MHz]=="
            return f"^{{1}}H NMR spectrum of **{cpd_id}** ({f_txt}, {solv}).{flag_suffix}"
        if slot == "13C":
            f_txt = f"{f1} MHz" if f1 else "==[MISSING MHz]=="
            return f"^{{13}}C NMR spectrum of **{cpd_id}** ({f_txt}, {solv}).{flag_suffix}"
        if slot in ("HSQC", "HMBC"):
            return f"{slot} spectrum of **{cpd_id}** ({solv}).{flag_suffix}"
        if slot in ("COSY", "NOESY", "ROESY", "TOCSY"):
            h_mhz = f2 or f1
            f_txt = f"{h_mhz} MHz" if h_mhz else "==[MISSING MHz]=="
            return f"{slot} spectrum of **{cpd_id}** ({f_txt}, {solv}).{flag_suffix}"
        return f"{slot} spectrum of **{cpd_id}** ({solv}).{flag_suffix}"


def _add_simple_image_slot(entries: List[dict], all_warnings: List[str], cpd_id: str, cfg_val: Any, slot: str,
                           profile: str, is_new: bool, max_w: float, max_h: float, zh_label: str, en_label: str) -> None:
    if not cfg_val:
        return
    img = cfg_val if isinstance(cfg_val, str) else cfg_val.get("image", "")
    if img and os.path.isfile(img):
        pw = "新化合物" if is_new else "化合物"
        cap = f"{pw}**{cpd_id}**的{zh_label}" if profile == "thesis_zh" else f"{en_label} of **{cpd_id}**."
        entries.append({
            "slot": slot,
            "compound": cpd_id,
            "image": img,
            "max_width_in": max_w,
            "max_height_in": max_h,
            "caption": cap,
        })
    else:
        all_warnings.append(f"[{cpd_id}] Missing {slot} image: {img}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Build si_manifest.json from nmr_audit.json + optional IR/HRMS/UV/ECD/X-ray extras.")
    ap.add_argument("--audit", required=True, help="Path to nmr_audit.json emitted by prepare_nmr_assets.py.")
    ap.add_argument("--output", required=True, help="Output path for si_manifest.json.")
    ap.add_argument("--profile", choices=("jmc_en", "thesis_zh"), default="",
                    help="Override profile (defaults to profile recorded in nmr_audit.json).")
    ap.add_argument("--extras", default="", help="Optional JSON mapping compound stem -> {id, is_new, ir, hrms, uv, ecd}.")
    ap.add_argument("--title", default="", help="Appendix heading (thesis_zh) or manuscript title (jmc_en).")
    ap.add_argument("--odd-header", default="", help="Odd-page header text for thesis_zh.")
    ap.add_argument("--even-header", default="", help="Even-page header text for thesis_zh.")
    ap.add_argument("--start-page", type=int, default=1, help="Starting page number (thesis_zh).")
    args = ap.parse_args()

    audit = json.loads(Path(args.audit).read_text(encoding="utf-8-sig"))
    profile = args.profile or audit.get("profile") or "jmc_en"
    extras = json.loads(Path(args.extras).read_text(encoding="utf-8-sig")) if args.extras else {}

    meta_global = extras.get("_meta", {}) if isinstance(extras, dict) else {}
    cpd_extras = extras.get("compounds", extras) if isinstance(extras, dict) else {}

    manifest: Dict[str, Any] = {
        "profile": profile,
        "title": args.title or meta_global.get("title") or (
            "附录1 新化合物的重要谱图" if profile == "thesis_zh" else "[INSERT MANUSCRIPT TITLE]"
        ),
        "authors": meta_global.get("authors", ""),
        "affiliations": meta_global.get("affiliations", []),
        "corresponding": meta_global.get("corresponding", ""),
        "odd_header": args.odd_header or meta_global.get("odd_header", "学位论文"),
        "even_header": args.even_header or meta_global.get("even_header", "附录1 新化合物的重要谱图"),
        "start_page": args.start_page if args.start_page != 1 else int(meta_global.get("start_page", 1)),
        "general_methods": meta_global.get("general_methods", ""),
        "procedures": meta_global.get("procedures", []),
        "scheme_conditions": meta_global.get("scheme_conditions", ""),
        "spectra": [],
        "xrays": meta_global.get("xrays", []),
        "audit_warnings": [],
    }

    all_warnings: List[str] = []
    if not audit.get("source_preservation_ok", True):
        all_warnings.append("Source .mnova preservation check FAILED: " + ", ".join(audit.get("source_changed_files", [])))

    nmr_by_stem = {r.get("stem", ""): r for r in audit.get("results", [])}
    ordered_stems = list(dict.fromkeys(list(nmr_by_stem.keys()) + (list(cpd_extras.keys()) if isinstance(cpd_extras, dict) else [])))

    global_first_page = True
    for stem in ordered_stems:
        res = nmr_by_stem.get(stem)
        ex = cpd_extras.get(stem, {}) if isinstance(cpd_extras, dict) else {}
        if not isinstance(ex, dict):
            ex = {}
        cpd_id = str(ex.get("id") or stem)
        is_new = bool(ex.get("is_new", True))
        compound_entries: List[dict] = []

        if res:
            if res.get("status") != "OK":
                all_warnings.append(f"[{stem}] Mnova export failed: {res.get('error')}")
            else:
                for p in res.get("pages", []):
                    for w in (p.get("warnings") or []):
                        all_warnings.append(f"[{cpd_id} p{p.get('page')} {p.get('tag')}] {w}")
                for slot, p in pick_best_nmr_pages(res.get("pages", []), profile=profile):
                    png = p.get("png_path", "")
                    if not png or not os.path.isfile(png):
                        all_warnings.append(f"[{cpd_id}] Missing PNG for slot {slot} (page {p.get('page')}).")
                        continue
                    compound_entries.append({
                        "slot": slot,
                        "compound": cpd_id,
                        "image": png,
                        "max_width_in": 6.20 if profile == "thesis_zh" else 5.60,
                        "max_height_in": 4.25 if profile == "thesis_zh" else 4.05,
                        "caption": build_nmr_caption(profile, cpd_id, slot, p, is_new=is_new),
                    })

        # Add IR before HRMS in thesis_zh (Page 4 top)
        if profile == "thesis_zh":
            _add_simple_image_slot(
                compound_entries, all_warnings, cpd_id, ex.get("ir"), "IR", profile, is_new,
                max_w=6.30, max_h=3.10, zh_label="IR谱图", en_label="IR spectrum",
            )

        # HRMS (single target-mass trace + editable 6-col table below; flows normally 2 per page!)
        hrms_cfg = ex.get("hrms")
        if hrms_cfg:
            h_img = hrms_cfg if isinstance(hrms_cfg, str) else hrms_cfg.get("image", "")
            h_type = str(hrms_cfg.get("type") or "HR-ESI-MS") if isinstance(hrms_cfg, dict) else "HR-ESI-MS"
            h_table = hrms_cfg.get("table") if isinstance(hrms_cfg, dict) else None
            h_warns = validate_hrms_record(cpd_id, h_table) if h_table else []
            if h_warns:
                all_warnings.extend(h_warns)
            h_flag = ""
            if h_warns:
                h_flag = " ==[待核：HRMS数值/离子式]==" if profile == "thesis_zh" else " ==[CHECK: HRMS]=="
            elif not h_table:
                h_flag = " ==[待补HRMS表格]==" if profile == "thesis_zh" else " ==[INSERT HRMS TABLE]=="
            if h_img and os.path.isfile(h_img):
                pw = "新化合物" if is_new else "化合物"
                h_cap = f"{pw}**{cpd_id}**的{h_type}谱图{h_flag}" if profile == "thesis_zh" else f"{h_type} spectrum of **{cpd_id}**.{h_flag}"
                entry_h: Dict[str, Any] = {
                    "slot": "HRMS",
                    "compound": cpd_id,
                    "image": h_img,
                    "caption": h_cap,
                    "is_solo_page": False,
                    "max_width_in": 6.20 if profile == "thesis_zh" else 5.65,
                    "max_height_in": 3.25 if h_table else 4.05,
                }
                if h_table:
                    if h_warns:
                        h_table = dict(h_table)
                        h_table["highlight_row"] = True
                    entry_h["hrms_table"] = h_table
                compound_entries.append(entry_h)
            else:
                all_warnings.append(f"[{cpd_id}] Missing HRMS image: {h_img}")

        # In jmc_en, place IR after HRMS
        if profile != "thesis_zh":
            _add_simple_image_slot(
                compound_entries, all_warnings, cpd_id, ex.get("ir"), "IR", profile, is_new,
                max_w=5.70, max_h=3.20, zh_label="IR谱图", en_label="IR spectrum",
            )

        # Optional UV & ECD spectra (both profiles)
        _add_simple_image_slot(
            compound_entries, all_warnings, cpd_id, ex.get("uv"), "UV", profile, is_new,
            max_w=6.00 if profile == "thesis_zh" else 5.60, max_h=3.80,
            zh_label="UV谱图", en_label="UV spectrum",
        )
        _add_simple_image_slot(
            compound_entries, all_warnings, cpd_id, ex.get("ecd"), "ECD", profile, is_new,
            max_w=6.00 if profile == "thesis_zh" else 5.60, max_h=3.80,
            zh_label="ECD谱图", en_label="ECD spectrum",
        )

        # Append all compound entries to a continuous stream (strict 2 figures/page, zero forced orphan pages!)
        manifest["spectra"].extend(compound_entries)

    # Recompute clean 2-per-page pairing across the full stream
    pair_pos = 0
    for idx_all, item in enumerate(manifest["spectra"]):
        force_break = (pair_pos >= 2)
        if force_break:
            pair_pos = 0
        if profile == "thesis_zh" and idx_all < 2:
            item["max_height_in"] = min(float(item.get("max_height_in", 4.25)), 3.70)
        item["page_break"] = force_break
        pair_pos += 1

    manifest["audit_warnings"] = all_warnings
    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Saved manifest ({profile}): {out_p} ({len(manifest['spectra'])} figure(s), {len(manifest['xrays'])} X-ray entry/entries)")
    if all_warnings:
        print(f"Audit warnings ({len(all_warnings)}):")
        for w in all_warnings:
            print("  -", w)


if __name__ == "__main__":
    main()
