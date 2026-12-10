#!/usr/bin/env python3
"""
Read-only Bruker 1D/2D NMR metadata & calibrated peak extractor for JMC SI workflows.

Features:
- Scans a Bruker NMR directory tree (read-only; never modifies source files).
- Extracts acquisition metadata (PULPROG, NUC1, SFO1, SOLVENT, NS, TITLE) for 1D & 2D experiments.
- Reads processed 1D Bruker data (pdata/1/1r + procs), auto-calibrates against common deuterated
  solvents, extracts top peaks, and flags common solvent/byproduct interferences (e.g., NHS, DCM, EtOAc).
- Optional cross-check against a molecular formula (checks C count and symmetry/half-molecule H hints).
- Optional clean preview PNG plotting (--plot-dir).

Usage:
  python extract_bruker_nmr.py <nmr_root_dir> [--out-json summary.json] [--plot-dir plots]
                               [--formula JL-03:C18H12Br4N2S2]
"""

import argparse
import json
import os
import re
from typing import Dict, List, Optional, Tuple

import numpy as np

SOLVENT_REFS_1H = {
    "CDCl3": (7.26, 7.20, 7.35),
    "MeOD": (3.31, 3.25, 3.40),
    "CD3OD": (3.31, 3.25, 3.40),
    "DMSO": (2.50, 2.44, 2.58),
    "Acetone": (2.05, 1.98, 2.12),
    "D2O": (4.79, 4.70, 4.90),
}

SOLVENT_REFS_13C = {
    "CDCl3": (77.16, 76.4, 77.9),
    "MeOD": (49.00, 47.0, 50.0),
    "CD3OD": (49.00, 47.0, 50.0),
    "DMSO": (39.52, 38.8, 40.3),
    "Acetone": (29.84, 29.0, 30.8),
}


def get_param(txt: str, key: str, default: str = "") -> str:
    m = re.search(rf"##\${re.escape(key)}=\s*(.+)", txt)
    return m.group(1).strip() if m else default


def classify_experiment(pulprog: str, nuc1: str) -> str:
    p = pulprog.lower()
    if "hsqc" in p:
        return "HSQC"
    if "hmbc" in p:
        return "HMBC"
    if "cosy" in p:
        return "COSY"
    if "noesy" in p:
        return "NOESY"
    if "roesy" in p:
        return "ROESY"
    if "dept" in p:
        if "90" in p:
            return "DEPT-90"
        if "135" in p:
            return "DEPT-135"
        return "DEPT"
    if nuc1 == "1H":
        return "1H"
    if nuc1 == "13C":
        return "13C"
    return f"{nuc1 or 'UNKNOWN'} ({pulprog})"


def read_bruker_1d(exp_dir: str) -> Optional[Dict]:
    procs_path = os.path.join(exp_dir, "pdata", "1", "procs")
    acqus_path = os.path.join(exp_dir, "acqus")
    r1_path = os.path.join(exp_dir, "pdata", "1", "1r")
    if not (os.path.exists(procs_path) and os.path.exists(acqus_path) and os.path.exists(r1_path)):
        return None
    with open(procs_path, "r", errors="ignore") as f:
        ptxt = f.read()
    with open(acqus_path, "r", errors="ignore") as f:
        atxt = f.read()

    offset = float(get_param(ptxt, "OFFSET", "0"))
    sw_p = float(get_param(ptxt, "SW_p", "0"))
    sf = float(get_param(ptxt, "SF", "1"))
    bytordp = int(get_param(ptxt, "BYTORDP", "0"))
    dtypp = int(get_param(ptxt, "DTYPP", "0"))
    nc_proc = int(get_param(ptxt, "NC_proc", "0"))
    nuc1 = get_param(atxt, "NUC1", "").strip("<>")
    solvent = get_param(atxt, "SOLVENT", "").strip("<>")
    pulprog = get_param(atxt, "PULPROG", "").strip("<>")
    ns_val = get_param(atxt, "NS", "")

    endian = "<" if bytordp == 0 else ">"
    dtype = np.int32 if dtypp == 0 else np.float64
    dt = np.dtype(dtype).newbyteorder(endian)
    data = np.fromfile(r1_path, dtype=dt).astype(np.float64) * (2.0 ** nc_proc)
    ppm = np.linspace(offset, offset - sw_p / sf, len(data))

    return {
        "ppm": ppm,
        "data": data,
        "sf": sf,
        "nuc1": nuc1,
        "solvent": solvent,
        "pulprog": pulprog,
        "ns": ns_val,
    }


def calibrate_ppm(ppm: np.ndarray, data: np.ndarray, nuc1: str, solvent: str) -> Tuple[np.ndarray, float, Optional[float]]:
    if nuc1 == "1H" and solvent in SOLVENT_REFS_1H:
        ref, lo, hi = SOLVENT_REFS_1H[solvent]
        m = (ppm >= lo) & (ppm <= hi)
        if np.any(m) and np.max(data[m]) > 0:
            raw = float(ppm[m][np.argmax(data[m])])
            shift = ref - raw
            return ppm + shift, shift, raw
    elif nuc1 == "13C" and solvent in SOLVENT_REFS_13C:
        ref, lo, hi = SOLVENT_REFS_13C[solvent]
        m = (ppm >= lo) & (ppm <= hi)
        if np.any(m) and np.max(data[m]) > 0:
            sub_p, sub_d = ppm[m], data[m]
            mx = np.max(sub_d)
            mask = (sub_d[1:-1] > sub_d[:-2]) & (sub_d[1:-1] >= sub_d[2:]) & (sub_d[1:-1] > mx * 0.45)
            pks = sorted([float(sub_p[i]) for i in np.where(mask)[0] + 1], reverse=True)
            if pks:
                raw = pks[len(pks) // 2]
                shift = ref - raw
                return ppm + shift, shift, raw
    return ppm, 0.0, None


def pick_peaks(ppm: np.ndarray, data: np.ndarray, is_1h: bool, solvent: str) -> List[Tuple[float, float]]:
    if is_1h:
        m = (ppm >= -0.3) & (ppm <= 13.0)
        rel_thresh, min_dist = 0.025, 0.008
    else:
        m = (ppm >= 0.0) & (ppm <= 220.0)
        if solvent in SOLVENT_REFS_13C:
            ref, _, _ = SOLVENT_REFS_13C[solvent]
            m = m & ~((ppm >= ref - 1.5) & (ppm <= ref + 1.5))
        rel_thresh, min_dist = 0.08, 0.10

    sub_p, sub_d = ppm[m], data[m]
    if len(sub_d) < 3 or np.max(sub_d) <= 0:
        return []
    mx = float(np.max(sub_d))
    mask = (sub_d[1:-1] > sub_d[:-2]) & (sub_d[1:-1] >= sub_d[2:]) & (sub_d[1:-1] > mx * rel_thresh)
    idxs = np.where(mask)[0] + 1
    idxs = idxs[np.argsort(sub_d[idxs])[::-1]]
    selected: List[int] = []
    for idx in idxs:
        p = float(sub_p[idx])
        if all(abs(p - float(sub_p[s])) > min_dist for s in selected):
            selected.append(int(idx))
    selected.sort(key=lambda i: sub_p[i], reverse=True)
    return [(round(float(sub_p[i]), 3 if is_1h else 1), round(float(sub_d[i] / mx), 3)) for i in selected[:40]]


def detect_warnings(exp_type: str, solvent: str, ns_val: str, peaks: List[Tuple[float, float]]) -> List[str]:
    warnings: List[str] = []
    p_vals = [p for p, _ in peaks]
    if exp_type == "13C":
        try:
            if int(ns_val) <= 20 and len(peaks) < 4:
                warnings.append(f"Low 13C scan count (NS={ns_val}) with few detected peaks; verify S/N.")
        except ValueError:
            pass
        if any(176.5 <= p <= 179.0 for p in p_vals) and any(29.0 <= p <= 30.2 for p in p_vals):
            warnings.append("Possible succinimide (NHS) byproduct detected (~177.9 and ~29.6 ppm in 13C).")
    if exp_type == "1H" and solvent == "CDCl3":
        if any(2.70 <= p <= 2.80 and rel > 0.5 for p, rel in peaks):
            warnings.append("Strong singlet near 2.75 ppm in CDCl3 (check for succinimide/NHS if NBS was used).")
        if any(5.28 <= p <= 5.33 for p in p_vals):
            warnings.append("Residual CH2Cl2 trace (~5.30 ppm).")
    return warnings


def parse_formula(formula: str) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for elem, num in re.findall(r"([A-Z][a-z]?)(\d*)", formula):
        counts[elem] = counts.get(elem, 0) + (int(num) if num else 1)
    return counts


def plot_1d_preview(ppm: np.ndarray, data: np.ndarray, is_1h: bool, title: str, out_path: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8.2, 3.5), dpi=220)
    lo, hi = (-0.2, 10.5) if is_1h else (0.0, 210.0)
    m = (ppm >= lo) & (ppm <= hi)
    if np.any(m) and np.max(data[m]) > 0:
        ax.plot(ppm[m], data[m] / np.max(data[m]), lw=0.6, color="#111111")
    ax.set_xlim(hi, lo)
    ax.set_xlabel("f1 (ppm)", fontsize=9)
    ax.set_yticks([])
    for sp in ["top", "right", "left"]:
        ax.spines[sp].set_visible(False)
    ax.set_title(title, fontsize=9.5)
    plt.tight_layout()
    plt.savefig(out_path, dpi=220, facecolor="white")
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description="Read-only Bruker NMR metadata & peak extractor.")
    ap.add_argument("nmr_root", help="Root directory containing Bruker NMR folders.")
    ap.add_argument("--out-json", default="", help="Optional path to write JSON summary.")
    ap.add_argument("--plot-dir", default="", help="Optional directory to save calibrated 1D preview PNGs.")
    ap.add_argument("--formula", action="append", default=[],
                    help="Optional compound formula check in format LABEL:FORMULA (e.g., JL-03:C18H12Br4N2S2).")
    args = ap.parse_args()

    formula_map = {}
    for item in args.formula:
        if ":" in item:
            k, v = item.split(":", 1)
            formula_map[k.strip()] = parse_formula(v.strip())

    if args.plot_dir:
        os.makedirs(args.plot_dir, exist_ok=True)

    records = []
    for root, _, files in os.walk(args.nmr_root):
        if "acqus" not in files:
            continue
        rel = os.path.relpath(root, args.nmr_root)
        with open(os.path.join(root, "acqus"), "r", errors="ignore") as f:
            atxt = f.read()
        pulprog = get_param(atxt, "PULPROG").strip("<>")
        nuc1 = get_param(atxt, "NUC1").strip("<>")
        sfo1 = get_param(atxt, "SFO1")
        solvent = get_param(atxt, "SOLVENT").strip("<>")
        ns_val = get_param(atxt, "NS")
        exp_type = classify_experiment(pulprog, nuc1)

        title = ""
        tpath = os.path.join(root, "pdata", "1", "title")
        if os.path.exists(tpath):
            with open(tpath, "r", errors="ignore") as f:
                title = f.read().strip().replace("\n", " | ")

        rec = {
            "rel_path": rel,
            "experiment": exp_type,
            "pulprog": pulprog,
            "nuc1": nuc1,
            "sfo1_mhz": round(float(sfo1), 2) if sfo1 else None,
            "solvent": solvent,
            "ns": ns_val,
            "title": title,
            "has_1r": os.path.exists(os.path.join(root, "pdata", "1", "1r")),
            "calibration_shift_ppm": None,
            "peaks": [],
            "warnings": [],
        }

        if exp_type in ("1H", "13C") and rec["has_1r"]:
            sp = read_bruker_1d(root)
            if sp:
                ppm_cal, shift, _ = calibrate_ppm(sp["ppm"], sp["data"], sp["nuc1"], sp["solvent"])
                peaks = pick_peaks(ppm_cal, sp["data"], exp_type == "1H", sp["solvent"])
                rec["calibration_shift_ppm"] = round(shift, 4)
                rec["peaks"] = peaks
                rec["warnings"] = detect_warnings(exp_type, sp["solvent"], ns_val, peaks)
                if args.plot_dir:
                    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", rel)
                    out_png = os.path.join(args.plot_dir, f"{safe}_{exp_type}.png")
                    plot_1d_preview(ppm_cal, sp["data"], exp_type == "1H",
                                    f"{rel} ({exp_type}, {rec['sfo1_mhz']} MHz, {solvent})", out_png)
                    rec["preview_png"] = out_png
                # Formula C-count check for 13C
                if exp_type == "13C":
                    for label, fdict in formula_map.items():
                        if label.lower() in rel.lower() and "C" in fdict:
                            c_exp = fdict["C"]
                            c_obs = len(peaks)
                            if c_obs != c_exp and c_obs * 2 == c_exp:
                                rec["warnings"].append(
                                    f"Formula {label} has {c_exp} C while {c_obs} signals observed (consistent with symmetric dimer; remember to double half-molecule 1H integrals)."
                                )
                            elif c_obs != c_exp:
                                rec["warnings"].append(
                                    f"Formula {label} has {c_exp} C vs {c_obs} detected 13C peaks (check overlap/impurity/S/N)."
                                )
        elif exp_type in ("1H", "13C") and not rec["has_1r"]:
            rec["warnings"].append("No processed pdata/1/1r found (FID-only; inspect processed .mnova or NMR.txt).")

        records.append(rec)

    if args.out_json:
        with open(args.out_json, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)

    # Concise console summary
    for r in records:
        print(f"[{r['rel_path']}] {r['experiment']} | {r['sfo1_mhz']} MHz | {r['solvent']} | NS={r['ns']} | 1r={r['has_1r']}")
        if r["peaks"]:
            p_str = ", ".join(str(p) for p, _ in r["peaks"][:18])
            print(f"  Calibrated peaks (shift {r['calibration_shift_ppm']:+.4f} ppm): {p_str}")
        for w in r["warnings"]:
            print(f"  [WARN] {w}")


if __name__ == "__main__":
    main()
