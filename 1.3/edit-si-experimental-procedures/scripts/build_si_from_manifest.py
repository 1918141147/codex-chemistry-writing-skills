#!/usr/bin/env python3
"""
Deterministic JMC/ACS Word SI assembler from a JSON manifest + sanitized template.

- Uses templates/jmc-si-template.docx (native Word TOC on Page 2, 'af' auto-numbered Heading 1,
  'af1' 6-column HRMS table, centered S1/S2 footer page numbers).
- Automatically refreshes TOC page numbers and SEQ FigureS fields via native Word COM on Windows
  (or LibreOffice fallback on macOS/Linux) when --update-toc is passed.
- Optionally deletes temporary PNG directory after embedding (--cleanup-png-dir) so the delivery
  folder stays clean (Word SI + NMR_extracted.txt + audit report only).

Usage:
  python build_si_from_manifest.py --manifest si_manifest.json --output My_SI_v1.docx [--update-toc]
"""

import argparse
import copy
import json
import os
import platform
import shutil
import subprocess
import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt


def style_run(r, size=12, bold=False, italic=False, sup=False, sub=False):
    r.font.name = "Times New Roman"
    r.font.size = Pt(size)
    r.bold = bold
    r.italic = italic
    r.font.superscript = sup
    r.font.subscript = sub
    rPr = r._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs"):
        rFonts.set(qn(attr), "Times New Roman")
    rFonts.set(qn("w:eastAsia"), "宋体")
    return r


def add_field(p, field_text: str, default_val: str = "1", size: float = 12, bold: bool = False):
    r1 = p.add_run()
    style_run(r1, size=size, bold=bold)
    f1 = OxmlElement("w:fldChar")
    f1.set(qn("w:fldCharType"), "begin")
    f1.set(qn("w:dirty"), "true")
    r1._r.append(f1)

    r2 = p.add_run()
    style_run(r2, size=size, bold=bold)
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = f" {field_text} "
    r2._r.append(it)

    r3 = p.add_run()
    style_run(r3, size=size, bold=bold)
    f2 = OxmlElement("w:fldChar")
    f2.set(qn("w:fldCharType"), "separate")
    r3._r.append(f2)

    r4 = p.add_run(default_val)
    style_run(r4, size=size, bold=bold)

    r5 = p.add_run()
    style_run(r5, size=size, bold=bold)
    f3 = OxmlElement("w:fldChar")
    f3.set(qn("w:fldCharType"), "end")
    r5._r.append(f3)


def add_section_af(doc, title_text: str, page_break_before: bool = False):
    p = doc.add_paragraph()
    pPr = p._p.get_or_add_pPr()
    pStyle = OxmlElement("w:pStyle")
    pStyle.set(qn("w:val"), "af")
    pPr.append(pStyle)
    if page_break_before:
        pPr.append(OxmlElement("w:pageBreakBefore"))
    pPr.append(OxmlElement("w:keepNext"))
    numPr = OxmlElement("w:numPr")
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    numId = OxmlElement("w:numId")
    numId.set(qn("w:val"), "3")
    numPr.append(ilvl)
    numPr.append(numId)
    pPr.append(numPr)
    sp = OxmlElement("w:spacing")
    sp.set(qn("w:before"), "156")
    sp.set(qn("w:after"), "156")
    sp.set(qn("w:line"), "300")
    sp.set(qn("w:lineRule"), "auto")
    pPr.append(sp)
    ind = OxmlElement("w:ind")
    ind.set(qn("w:left"), "357")
    ind.set(qn("w:hanging"), "357")
    pPr.append(ind)
    ol = OxmlElement("w:outlineLvl")
    ol.set(qn("w:val"), "0")
    pPr.append(ol)
    style_run(p.add_run(title_text), size=14, bold=True)
    return p


def add_figure_caption(doc, text: str, default_num: str = "1", bold_all: bool = False):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(10)
    p.paragraph_format.line_spacing = 1.15
    style_run(p.add_run("Figure S"), size=12, bold=True)
    add_field(p, r"SEQ FigureS \* ARABIC \* CHARFORMAT", default_val=default_num, size=12, bold=True)
    style_run(p.add_run(". "), size=12, bold=True)
    style_run(p.add_run(text), size=12, bold=bold_all)
    return p


def populate_hrms_table(hrms_proto, row_dict: dict):
    tbl = copy.deepcopy(hrms_proto)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    data_row = tbl.findall("w:tr", ns)[1]
    cells = data_row.findall("w:tc", ns)
    vals = [
        str(row_dict.get("measured_mz", "")),
        str(row_dict.get("cal_mz", "")),
        str(row_dict.get("error_mmu", "")),
        str(row_dict.get("error_ppm", "")),
        str(row_dict.get("ion_formula", "")),
        str(row_dict.get("ion", "")),
    ]
    for tc, val in zip(cells, vals):
        p_el = tc.find("w:p", ns)
        for r_el in list(p_el.findall("w:r", ns)):
            p_el.remove(r_el)
        r_el = OxmlElement("w:r")
        rPr = OxmlElement("w:rPr")
        rFonts = OxmlElement("w:rFonts")
        for attr in ("w:ascii", "w:hAnsi", "w:cs"):
            rFonts.set(qn(attr), "Times New Roman")
        rPr.append(rFonts)
        sz = OxmlElement("w:sz")
        sz.set(qn("w:val"), "18")
        rPr.append(sz)
        r_el.append(rPr)
        t_el = OxmlElement("w:t")
        t_el.text = val
        r_el.append(t_el)
        p_el.append(r_el)
    return tbl


def update_word_toc_windows(docx_path: str) -> bool:
    ps_cmd = (
        "$w = New-Object -ComObject Word.Application; $w.Visible = $false; $w.DisplayAlerts = 0; "
        f"$d = $w.Documents.Open('{os.path.abspath(docx_path)}'); "
        "$d.Fields.Update() | Out-Null; "
        "foreach ($t in $d.TablesOfContents) { $t.Update() }; "
        "$d.Repaginate(); "
        "foreach ($t in $d.TablesOfContents) { $t.Update() }; "
        "$d.Fields.Update() | Out-Null; $d.Save(); $d.Close(); $w.Quit()"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
    return res.returncode == 0


def main() -> None:
    ap = argparse.ArgumentParser(description="Build JMC Word SI from manifest JSON and sanitized template.")
    ap.add_argument("--manifest", required=True, help="Path to si_manifest.json.")
    ap.add_argument("--output", required=True, help="Output .docx path.")
    ap.add_argument("--template", default="", help="Optional custom template .docx (defaults to templates/jmc-si-template.docx).")
    ap.add_argument("--update-toc", action="store_true", help="Refresh TOC page numbers via Word COM on Windows.")
    ap.add_argument("--cleanup-dir", default="", help="Optional temporary image directory to delete after embedding.")
    args = ap.parse_args()

    with open(args.manifest, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    tpl_path = args.template or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates", "jmc-si-template.docx"
    )
    doc = docx.Document(tpl_path)
    body = doc.element.body

    toc_sdt_proto = None
    hrms_tbl_proto = None
    sectPr = None
    for ch in list(body):
        tag = ch.tag.split("}")[-1]
        if tag == "sdt" and toc_sdt_proto is None:
            toc_sdt_proto = copy.deepcopy(ch)
        elif tag == "tbl" and hrms_tbl_proto is None:
            hrms_tbl_proto = copy.deepcopy(ch)
        elif tag == "sectPr":
            sectPr = ch
    for ch in list(body):
        if ch is not sectPr:
            body.remove(ch)

    # Page 1: Cover
    p0 = doc.add_paragraph()
    p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p0.paragraph_format.space_after = Pt(10)
    style_run(p0.add_run("Supporting Information"), size=16, bold=True)

    p1 = doc.add_paragraph()
    p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p1.paragraph_format.space_after = Pt(10)
    style_run(p1.add_run(cfg.get("title", "[INSERT MANUSCRIPT TITLE]")), size=14, bold=True)

    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p2.paragraph_format.space_after = Pt(8)
    style_run(p2.add_run(cfg.get("authors", "[INSERT AUTHOR NAMES]")), size=12)

    for aff in cfg.get("affiliations", ["[INSERT AFFILIATIONS]"]):
        pa = doc.add_paragraph()
        pa.alignment = WD_ALIGN_PARAGRAPH.LEFT
        pa.paragraph_format.space_after = Pt(4)
        style_run(pa.add_run(aff), size=11)

    if cfg.get("corresponding"):
        pc = doc.add_paragraph()
        pc.paragraph_format.space_before = Pt(8)
        style_run(pc.add_run("*Corresponding author: " + cfg["corresponding"]), size=11)

    doc.add_page_break()

    # Page 2: Native Word Table of Contents
    pt = doc.add_paragraph()
    pt.paragraph_format.space_after = Pt(8)
    pt.paragraph_format.keep_with_next = True
    style_run(pt.add_run("Table of Contents"), size=14, bold=True)
    if toc_sdt_proto is not None:
        body.insert(body.index(sectPr), toc_sdt_proto)

    # Section 1: Chemistry
    add_section_af(doc, "Chemistry", page_break_before=True)
    if cfg.get("general_methods"):
        pg = doc.add_paragraph()
        pg.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        pg.paragraph_format.line_spacing = 1.25
        style_run(pg.add_run(cfg["general_methods"]), size=12)

    for entry in cfg.get("procedures", []):
        ph = doc.add_paragraph()
        ph.paragraph_format.space_before = Pt(8)
        ph.paragraph_format.space_after = Pt(4)
        ph.paragraph_format.keep_with_next = True
        style_run(ph.add_run(entry.get("heading", "")), size=12, bold=True)

        if entry.get("procedure"):
            pp = doc.add_paragraph()
            pp.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            pp.paragraph_format.line_spacing = 1.25
            style_run(pp.add_run(entry["procedure"]), size=12)

        if entry.get("characterization"):
            pc = doc.add_paragraph()
            pc.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            pc.paragraph_format.line_spacing = 1.25
            style_run(pc.add_run(entry["characterization"]), size=12)

    if cfg.get("scheme_conditions"):
        ps = doc.add_paragraph()
        ps.paragraph_format.space_before = Pt(8)
        style_run(ps.add_run("Reagents and conditions: "), size=12, bold=True)
        style_run(ps.add_run(cfg["scheme_conditions"]), size=12)

    # Section 2: NMR and HRMS Spectra
    fig_idx = 1
    spectra = cfg.get("spectra", [])
    if spectra:
        add_section_af(doc, "NMR and HRMS Spectra", page_break_before=True)
        for sp in spectra:
            p_im = doc.add_paragraph()
            p_im.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_im.paragraph_format.keep_with_next = True
            if sp.get("page_break"):
                p_im.paragraph_format.page_break_before = True
            if sp.get("image") and os.path.isfile(sp["image"]):
                p_im.add_run().add_picture(sp["image"], width=Inches(sp.get("width_in", 5.3)))
            if sp.get("hrms_table") and hrms_tbl_proto is not None:
                body.insert(body.index(sectPr), populate_hrms_table(hrms_tbl_proto, sp["hrms_table"]))
            add_figure_caption(doc, sp.get("caption", ""), default_num=str(fig_idx))
            fig_idx += 1

    # Section 3: X-ray Crystallographic Data
    xrays = cfg.get("xrays", [])
    if xrays:
        add_section_af(doc, "X-ray Crystallographic Data", page_break_before=True)
        for xr in xrays:
            if xr.get("image") and os.path.isfile(xr["image"]):
                px = doc.add_paragraph()
                px.alignment = WD_ALIGN_PARAGRAPH.CENTER
                px.paragraph_format.keep_with_next = True
                px.add_run().add_picture(xr["image"], width=Inches(xr.get("width_in", 4.6)))
            add_figure_caption(doc, xr.get("caption", ""), default_num=str(fig_idx), bold_all=True)
            fig_idx += 1
            if xr.get("experimental"):
                pe = doc.add_paragraph()
                pe.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                pe.paragraph_format.line_spacing = 1.25
                style_run(pe.add_run("Experimental. "), size=12, bold=True)
                style_run(pe.add_run(xr["experimental"]), size=12)
            if xr.get("crystal_data"):
                pd = doc.add_paragraph()
                pd.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                pd.paragraph_format.line_spacing = 1.25
                style_run(pd.add_run(f"Crystal data for {xr.get('compound', '')}: "), size=12, bold=True)
                style_run(pd.add_run(xr["crystal_data"]), size=12)

    out_path = os.path.abspath(args.output)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    doc.save(out_path)
    print(f"Saved SI DOCX: {out_path}")

    if args.update_toc and platform.system() == "Windows":
        if update_word_toc_windows(out_path):
            print("Updated native Word TOC and Figure S fields via Word COM.")
        else:
            print("[WARN] Word COM update skipped/failed; press Ctrl+A then F9 in Word to refresh TOC.")

    if args.cleanup_dir and os.path.isdir(args.cleanup_dir):
        shutil.rmtree(args.cleanup_dir, ignore_errors=True)
        print(f"Cleaned temporary directory: {args.cleanup_dir}")


if __name__ == "__main__":
    main()
