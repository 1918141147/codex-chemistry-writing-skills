#!/usr/bin/env python3
"""
Pure-Python read-only Crystallographic Information File (.cif) parser for SI & thesis assembly.

Extracts standard single-crystal diffraction and refinement fields without external dependencies,
preserves exact CIF precision and (esd) uncertainties, and emits both:
  - jmc_en prose: Experimental + Crystal data for **X**:
  - thesis_zh table rows: compact Chinese crystal-data three-line table + caption fields.
"""

import argparse
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple


MISSING_TOKENS = {"", "?", ".", "n/a", "none"}


def _clean_val(raw: str) -> str:
    val = raw.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        val = val[1:-1].strip()
    if val.lower() in MISSING_TOKENS:
        return ""
    val = val.replace(r"CuK\a", "Cu Kα").replace(r"MoK\a", "Mo Kα").replace(r"\a", "α").replace(r"\b", "β").replace(r"\g", "γ")
    return re.sub(r"\s+", " ", val)


def parse_cif_tags(cif_text: str) -> Dict[str, str]:
    """Parse single-value CIF tags (supports quoted strings and semicolon multiline blocks)."""
    tags: Dict[str, str] = {}
    lines = cif_text.splitlines()
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if stripped.startswith("loop_"):
            # Skip loop block until next non-indented tag or EOF
            i += 1
            while i < n:
                s2 = lines[i].strip()
                if s2.startswith("_"):
                    i += 1
                    continue
                break
            while i < n:
                s3 = lines[i].strip()
                if not s3:
                    i += 1
                    continue
                if s3.startswith("loop_") or (s3.startswith("_") and not s3.startswith(";")):
                    break
                i += 1
            continue
        if stripped.startswith("_"):
            m = re.match(r"^(_[^\s]+)(?:\s+(.*))?$", stripped)
            if m:
                key, rest = m.group(1), (m.group(2) or "")
                if rest:
                    val = _clean_val(rest)
                    if val:
                        tags[key] = val
                elif i + 1 < n and lines[i + 1].startswith(";"):
                    i += 2
                    block = []
                    while i < n and not lines[i].startswith(";"):
                        block.append(lines[i].strip())
                        i += 1
                    val = _clean_val(" ".join(block))
                    if val:
                        tags[key] = val
                elif i + 1 < n and not lines[i + 1].strip().startswith("_"):
                    val = _clean_val(lines[i + 1])
                    if val:
                        tags[key] = val
                    i += 1
        i += 1
    return tags


def _first(tags: Dict[str, str], *keys: str) -> str:
    for k in keys:
        if tags.get(k):
            return tags[k]
    return ""


def _formula_markup(formula: str) -> str:
    compact = re.sub(r"\s+", "", formula)
    if not compact:
        return ""
    return re.sub(r"([A-Za-z])(\d+(?:\.\d+)?)", r"\1_{\2}", compact)


def _format_dims(tags: Dict[str, str]) -> str:
    d_max = _first(tags, "_exptl_crystal_size_max")
    d_mid = _first(tags, "_exptl_crystal_size_mid")
    d_min = _first(tags, "_exptl_crystal_size_min")
    if d_max and d_mid and d_min:
        return f"{d_max} × {d_mid} × {d_min} mm^{{3}}"
    return ""


def parse_cif_file(cif_path: str | Path, compound_id: str = "") -> Dict[str, object]:
    p = Path(cif_path)
    text = p.read_text(encoding="utf-8", errors="ignore")
    tags = parse_cif_tags(text)

    formula_raw = _first(tags, "_chemical_formula_sum")
    formula_mk = _formula_markup(formula_raw)
    mw = _first(tags, "_chemical_formula_weight")
    crystal_sys = _first(tags, "_space_group_crystal_system", "_symmetry_cell_setting")
    space_group = _first(tags, "_space_group_name_H-M_alt", "_symmetry_space_group_name_H-M")
    sg_no = _first(tags, "_space_group_IT_number", "_symmetry_Int_Tables_number")

    a = _first(tags, "_cell_length_a")
    b = _first(tags, "_cell_length_b")
    c = _first(tags, "_cell_length_c")
    alpha = _first(tags, "_cell_angle_alpha")
    beta = _first(tags, "_cell_angle_beta")
    gamma = _first(tags, "_cell_angle_gamma")
    vol = _first(tags, "_cell_volume")
    z_val = _first(tags, "_cell_formula_units_Z")
    temp_k = _first(tags, "_diffrn_ambient_temperature")
    density = _first(tags, "_exptl_crystal_density_diffrn")
    mu = _first(tags, "_exptl_absorpt_coefficient_mu")
    f000 = _first(tags, "_exptl_crystal_F_000")

    colour = _first(tags, "_exptl_crystal_colour")
    habit = _first(tags, "_exptl_crystal_description")
    dims = _format_dims(tags)
    instrument = _first(tags, "_diffrn_measurement_device_type", "_diffrn_measurement_device")
    rad_type = _first(tags, "_diffrn_radiation_type")
    wavelength = _first(tags, "_diffrn_radiation_wavelength")
    solution = _first(tags, "_computing_structure_solution")
    refinement = _first(tags, "_computing_structure_refinement")

    refl_meas = _first(tags, "_diffrn_reflns_number")
    refl_indep = _first(tags, "_reflns_number_total")
    refl_gt = _first(tags, "_reflns_number_gt")
    r_int = _first(tags, "_diffrn_reflns_av_R_equivalents")
    r1_gt = _first(tags, "_refine_ls_R_factor_gt")
    wr2_gt = _first(tags, "_refine_ls_wR_factor_gt")
    r1_all = _first(tags, "_refine_ls_R_factor_all")
    wr2_all = _first(tags, "_refine_ls_wR_factor_ref")
    gof = _first(tags, "_refine_ls_goodness_of_fit_ref")
    flack = _first(tags, "_refine_ls_abs_structure_Flack")
    ccdc = _first(tags, "_database_code_depnum_ccdc_archive")
    id_code = _first(tags, "_audit_creation_method", "_chemical_name_common")

    missing: List[str] = []
    for label, val in (
        ("formula", formula_raw), ("space_group", space_group),
        ("a", a), ("b", b), ("c", c), ("volume", vol),
        ("temperature", temp_k), ("R1_gt", r1_gt), ("wR2_all", wr2_all),
    ):
        if not val:
            missing.append(label)

    # JMC English Experimental & Crystal data paragraphs
    exp_parts: List[str] = []
    desc_bits = [x for x in (colour, habit) if x]
    if desc_bits or dims:
        lead = f"A single crystal of {' '.join(desc_bits) if desc_bits else 'the title compound'}"
        if dims:
            lead += f" (dimensions {dims})"
        exp_parts.append(lead + " was selected for X-ray diffraction analysis.")
    if instrument or rad_type or wavelength or temp_k:
        rad_str = f"{rad_type} radiation (λ = {wavelength} Å)" if (rad_type and wavelength) else (f"{rad_type} radiation" if rad_type else (f"λ = {wavelength} Å" if wavelength else ""))
        meas_bits = [x for x in (f"on a {instrument} diffractometer" if instrument else "", f"using {rad_str}" if rad_str else "", f"at {temp_k} K" if temp_k else "") if x]
        exp_parts.append("Data were collected " + " ".join(meas_bits) + ".")
    if solution or refinement:
        sr_bits = [x for x in (f"solved with {solution}" if solution else "", f"refined with {refinement}" if refinement else "") if x]
        exp_parts.append("The structure was " + " and ".join(sr_bits) + ".")

    sg_disp = f"*{space_group}*" if space_group else ""
    if sg_disp and sg_no:
        sg_disp += f" (no. {sg_no})"
    cd_items: List[str] = []
    if formula_mk:
        cd_items.append(f"{formula_mk}" + (f" (*M* = {mw} g/mol)" if mw else ""))
    if crystal_sys:
        cd_items.append(crystal_sys)
    if sg_disp:
        cd_items.append(f"space group {sg_disp}")
    if a and b and c:
        cd_items.append(f"*a* = {a} Å, *b* = {b} Å, *c* = {c} Å")
    if alpha and beta and gamma:
        cd_items.append(f"α = {alpha}°, β = {beta}°, γ = {gamma}°")
    if vol:
        cd_items.append(f"*V* = {vol} Å^{{3}}")
    if temp_k:
        cd_items.append(f"*T* = {temp_k} K")
    if z_val:
        cd_items.append(f"*Z* = {z_val}")
    if mu:
        cd_items.append(f"μ({rad_type or 'radiation'}) = {mu} mm^{{-1}}")
    if density:
        cd_items.append(f"*D*_{{calc}} = {density} g/cm^{{3}}")
    if refl_meas:
        cd_items.append(f"{refl_meas} reflections measured")
    if refl_indep:
        ind_str = f"{refl_indep} independent reflections"
        if r_int:
            ind_str += f" (*R*_{{int}} = {r_int})"
        cd_items.append(ind_str)
    if r1_gt or wr2_gt:
        r_obs = [x for x in (f"*R*_{{1}} = {r1_gt}" if r1_gt else "", f"*wR*_{{2}} = {wr2_gt}" if wr2_gt else "") if x]
        cd_items.append(f"final {', '.join(r_obs)} (*I* > 2σ(*I*))")
    if r1_all or wr2_all:
        r_all = [x for x in (f"*R*_{{1}} = {r1_all}" if r1_all else "", f"*wR*_{{2}} = {wr2_all}" if wr2_all else "") if x]
        cd_items.append(f"{', '.join(r_all)} (all data)")
    if gof:
        cd_items.append(f"goodness of fit = {gof}")
    if flack:
        cd_items.append(f"Flack parameter = {flack}")
    if ccdc:
        cd_items.append(f"CCDC {ccdc}")

    # Compact Chinese thesis table rows: ALWAYS include core crystallographic rows,
    # yellow-highlighting any missing field as ==[待补充]== so reviewers spot gaps immediately!
    def _zh_req(val: str) -> str:
        return val if val else "==[待补充]=="

    table_rows_zh: List[Tuple[str, str]] = [
        ("分子式", _zh_req(formula_mk)),
        ("分子量", _zh_req(mw)),
        ("温度 / K", _zh_req(temp_k)),
        ("晶系", _zh_req(crystal_sys)),
        ("空间群", _zh_req(f"{space_group}" + (f" (No. {sg_no})" if sg_no else "") if space_group else "")),
        ("晶胞长度 (a, b, c) / Å", _zh_req(f"{a}, {b}, {c}" if (a and b and c) else "")),
        ("晶胞角度 (α, β, γ) / °", _zh_req(f"{alpha}, {beta}, {gamma}" if (alpha and beta and gamma) else "")),
        ("晶胞体积 V / Å^{3}", _zh_req(vol)),
        ("晶胞内分子数 Z", _zh_req(z_val)),
        ("计算密度 ρ_{calc} / (g·cm^{-3})", _zh_req(density)),
        ("吸收系数 μ / mm^{-1}", _zh_req(mu)),
    ]
    if f000:
        table_rows_zh.append(("F(000)", f000))
    if dims:
        table_rows_zh.append(("晶体尺寸", dims))
    if rad_type or wavelength:
        table_rows_zh.append(("辐射源", f"{rad_type} (λ = {wavelength} Å)".strip()))
    if instrument:
        table_rows_zh.append(("衍射仪", instrument))
    if refl_meas:
        table_rows_zh.append(("收集衍射点数", refl_meas))
    if refl_indep:
        table_rows_zh.append(("独立衍射点数 (R_{int})", f"{refl_indep}" + (f" ({r_int})" if r_int else "")))
    if refl_gt:
        table_rows_zh.append(("可观察衍射点数 [I ≥ 2σ(I)]", refl_gt))
    table_rows_zh.append(("最终偏差因子 [I ≥ 2σ(I)]", _zh_req(f"R_{{1}} = {r1_gt}, wR_{{2}} = {wr2_gt}".strip(", ") if (r1_gt or wr2_gt) else "")))
    table_rows_zh.append(("最终偏差因子（全部数据）", _zh_req(f"R_{{1}} = {r1_all}, wR_{{2}} = {wr2_all}".strip(", ") if (r1_all or wr2_all) else "")))
    table_rows_zh.append(("拟优因子 (GOF)", _zh_req(gof)))
    if flack:
        table_rows_zh.append(("Flack 参数", flack))
    if ccdc:
        table_rows_zh.append(("CCDC 编号", ccdc))

    return {
        "compound": compound_id or p.stem,
        "cif_path": str(p.resolve()),
        "formula": formula_raw,
        "formula_markup": formula_mk,
        "mw": mw,
        "crystal_system": crystal_sys,
        "space_group": space_group,
        "space_group_no": sg_no,
        "flack": flack,
        "ccdc": ccdc,
        "temperature_k": temp_k,
        "experimental_en": " ".join(exp_parts),
        "crystal_data_en": "; ".join(cd_items) + ("." if cd_items else ""),
        "table_rows_zh": table_rows_zh,
        "missing_fields": missing,
        "note": id_code,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Parse a .cif file into SI/thesis JSON.")
    ap.add_argument("cif", help="Path to .cif file.")
    ap.add_argument("--compound", default="", help="Compound identifier.")
    ap.add_argument("--output", default="", help="Optional JSON output path.")
    args = ap.parse_args()
    data = parse_cif_file(args.cif, compound_id=args.compound)
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"Saved CIF summary: {args.output}")
    else:
        print(text)


if __name__ == "__main__":
    main()
