#!/usr/bin/env python3
"""
Deterministic Word SI / Chinese Thesis Appendix assembler from si_manifest.json.

Dual profiles (switch via --profile or manifest["profile"]):
  - jmc_en    (default): templates/jmc-si-template.docx, Page 1 cover + Page 2 native Word TOC
                         + Chemistry + NMR/HRMS/IR/UV/ECD Spectra ("Figure S{n}.")
                         + X-ray Crystallographic Data.
  - thesis_zh          : templates/thesis-zh-appendix-template.docx, A4 asymmetric margins
                         (L=2.50, R=1.92 cm), alternating odd/even headers with bottom rule,
                         continuous Arabic PAGE footer, centered 16 pt SimHei heading, centered
                         rich-text Chinese captions ("图 S{n}. 新化合物**1-1**的..."), 2-per-page
                         auto-fit via max_width_in / max_height_in, plus optional X-ray crystal
                         figures and compact three-line crystallographic parameter tables.

Inline rich-text markup (supported in BOTH profiles; plain text works unchanged):
  **bold**   -> bold run (e.g. compound identifier)
  *italic*   -> italic run (e.g. m/z, J, R, space group)
  ^{text}    -> true Word superscript (e.g. ^{1}H, ^{13}C, [M + H]^{+})
  _{text}    -> true Word subscript   (e.g. CDCl_{3}, C_{20}H_{33}O_{2})
"""

import argparse
import copy
import json
import os
import platform
import re
import shutil
import subprocess
import docx
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt
from PIL import Image


def is_cjk(ch: str) -> bool:
    code = ord(ch)
    return (0x4E00 <= code <= 0x9FFF) or (0x3000 <= code <= 0x303F) or (0xFF00 <= code <= 0xFFEF)


def style_run(r, size=12, bold=False, italic=False, sup=False, sub=False, ascii_font="Times New Roman", east_asia="宋体", hint=None, highlight_yellow=False):
    r.font.name = ascii_font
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
        rFonts.set(qn(attr), ascii_font)
    rFonts.set(qn("w:eastAsia"), east_asia)
    if hint:
        rFonts.set(qn("w:hint"), hint)
    if highlight_yellow:
        hl = OxmlElement("w:highlight")
        hl.set(qn("w:val"), "yellow")
        rPr.append(hl)
    return r


def add_rich_text(p, text: str, size: float = 12, base_bold: bool = False, base_italic: bool = False):
    if not text:
        return
    token_re = re.compile(r"(==[^=]+==|\*\*[^*]+\*\*|\^\{[^}]+\}|_\{[^}]+\}|\*[^*]+\*)")
    pos = 0
    segments = []
    for m in token_re.finditer(text):
        if m.start() > pos:
            segments.append((text[pos:m.start()], base_bold, base_italic, False, False, False))
        tok = m.group(0)
        if tok.startswith("==") and tok.endswith("=="):
            segments.append((tok[2:-2], base_bold, base_italic, False, False, True))
        elif tok.startswith("**") and tok.endswith("**"):
            segments.append((tok[2:-2], True, base_italic, False, False, False))
        elif tok.startswith("^{") and tok.endswith("}"):
            segments.append((tok[2:-1], base_bold, base_italic, True, False, False))
        elif tok.startswith("_{") and tok.endswith("}"):
            segments.append((tok[2:-1], base_bold, base_italic, False, True, False))
        elif tok.startswith("*") and tok.endswith("*"):
            segments.append((tok[1:-1], base_bold, True, False, False, False))
        pos = m.end()
    if pos < len(text):
        segments.append((text[pos:], base_bold, base_italic, False, False, False))

    for seg_txt, bld, itl, sup, sub, hl in segments:
        if not seg_txt:
            continue
        cur = seg_txt[0]
        cur_cjk = is_cjk(cur)
        for ch in seg_txt[1:]:
            cjk = is_cjk(ch)
            if cjk == cur_cjk:
                cur += ch
            else:
                style_run(p.add_run(cur), size=size, bold=bld, italic=itl, sup=sup, sub=sub,
                          hint=("eastAsia" if cur_cjk else None), highlight_yellow=hl)
                cur = ch
                cur_cjk = cjk
        style_run(p.add_run(cur), size=size, bold=bld, italic=itl, sup=sup, sub=sub,
                  hint=("eastAsia" if cur_cjk else None), highlight_yellow=hl)


def add_field(p, field_text: str, default_val: str = "1", size: float = 12, bold: bool = False):
    for kind, txt in (("begin", None), ("instr", f" {field_text} "), ("separate", None), ("val", default_val), ("end", None)):
        r = p.add_run(txt if kind == "val" else "")
        style_run(r, size=size, bold=bold)
        if kind in ("begin", "separate", "end"):
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), kind)
            if kind == "begin":
                fc.set(qn("w:dirty"), "true")
            r._r.append(fc)
        elif kind == "instr":
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = txt
            r._r.append(it)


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


def add_figure_caption(doc, text: str, default_num: str = "1", bold_all: bool = False, profile: str = "jmc_en"):
    p = doc.add_paragraph()
    if profile == "thesis_zh":
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(8)
        p.paragraph_format.line_spacing = 1.15
        style_run(p.add_run("图"), size=12, bold=False, hint="eastAsia")
        style_run(p.add_run(" S"), size=12, bold=True)
        add_field(p, r"SEQ FigureS \* ARABIC \* CHARFORMAT", default_val=default_num, size=12, bold=True)
        style_run(p.add_run(". "), size=12, bold=True)
        add_rich_text(p, text, size=12, base_bold=bold_all)
    else:
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(10)
        p.paragraph_format.line_spacing = 1.15
        style_run(p.add_run("Figure S"), size=12, bold=True)
        add_field(p, r"SEQ FigureS \* ARABIC \* CHARFORMAT", default_val=default_num, size=12, bold=True)
        style_run(p.add_run(". "), size=12, bold=True)
        add_rich_text(p, text, size=12, base_bold=bold_all)
    return p


def add_three_line_crystal_table_zh(doc, compound_id: str, rows: list, table_num: int):
    """Add compact academic three-line crystallographic parameter table for thesis_zh."""
    pt = doc.add_paragraph()
    pt.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pt.paragraph_format.space_before = Pt(8)
    pt.paragraph_format.space_after = Pt(4)
    pt.paragraph_format.keep_with_next = True
    style_run(pt.add_run("表"), size=10.5, bold=True, hint="eastAsia")
    style_run(pt.add_run(" S"), size=10.5, bold=True)
    add_field(pt, r"SEQ TableS \* ARABIC \* CHARFORMAT", default_val=str(table_num), size=10.5, bold=True)
    style_run(pt.add_run(". "), size=10.5, bold=True)
    add_rich_text(pt, f"化合物**{compound_id}**的晶体学数据", size=10.5, base_bold=True)

    tbl = doc.add_table(rows=len(rows) + 1, cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False

    # Apply three-line borders (top 1.5 pt, header bottom 0.75 pt, bottom 1.5 pt, no verticals)
    tblPr = tbl._tbl.tblPr
    old_b = tblPr.find(qn("w:tblBorders"))
    if old_b is not None:
        tblPr.remove(old_b)
    bdr = OxmlElement("w:tblBorders")
    for side, val, sz in (
        ("top", "single", "12"), ("bottom", "single", "12"),
        ("left", "none", "0"), ("right", "none", "0"),
        ("insideH", "none", "0"), ("insideV", "none", "0"),
    ):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), val)
        el.set(qn("w:sz"), sz)
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "000000")
        bdr.append(el)
    tblPr.append(bdr)

    widths = (Cm(6.0), Cm(8.5))
    def fill_cell(cell, text_val, w, bold=False, bottom_rule=False):
        cell.width = w
        tcPr = cell._tc.get_or_add_tcPr()
        tcW = tcPr.find(qn("w:tcW"))
        if tcW is None:
            tcW = OxmlElement("w:tcW")
            tcPr.append(tcW)
        tcW.set(qn("w:w"), str(int(w.twips)))
        tcW.set(qn("w:type"), "dxa")
        tcMar = OxmlElement("w:tcMar")
        for mside, mval in (("top", "22"), ("bottom", "22"), ("left", "80"), ("right", "80")):
            mel = OxmlElement(f"w:{mside}")
            mel.set(qn("w:w"), mval)
            mel.set(qn("w:type"), "dxa")
            tcMar.append(mel)
        tcPr.append(tcMar)
        if bottom_rule:
            tcB = OxmlElement("w:tcBorders")
            bt = OxmlElement("w:bottom")
            bt.set(qn("w:val"), "single")
            bt.set(qn("w:sz"), "6")
            bt.set(qn("w:space"), "0")
            bt.set(qn("w:color"), "000000")
            tcB.append(bt)
            tcPr.append(tcB)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(0.5)
        p.paragraph_format.space_after = Pt(0.5)
        p.paragraph_format.line_spacing = 1.0
        add_rich_text(p, text_val, size=9.5, base_bold=bold)

    fill_cell(tbl.rows[0].cells[0], "参数", widths[0], bold=True, bottom_rule=True)
    fill_cell(tbl.rows[0].cells[1], "数值", widths[1], bold=True, bottom_rule=True)
    # Prevent row splitting across pages
    for idx, (k, v) in enumerate(rows, start=1):
        trPr = tbl.rows[idx]._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:cantSplit"))
        fill_cell(tbl.rows[idx].cells[0], str(k), widths[0])
        fill_cell(tbl.rows[idx].cells[1], str(v), widths[1])


def compute_fit_size_in(img_path: str, max_w: float, max_h: float = 0.0) -> float:
    if max_h <= 0 or not os.path.isfile(img_path):
        return max_w
    with Image.open(img_path) as im:
        w, h = im.size
    if w <= 0 or h <= 0:
        return max_w
    scale = min(max_w / w, max_h / h)
    return round(w * scale, 3)


def _append_rich_xml_runs(p_el, text: str, sz_half_pt: str = "18", highlight_yellow: bool = False):
    token_re = re.compile(r"(\^\{[^}]+\}|_\{[^}]+\})")
    pos = 0
    parts = []
    for m in token_re.finditer(text):
        if m.start() > pos:
            parts.append((text[pos:m.start()], None))
        tok = m.group(0)
        parts.append((tok[2:-1], "superscript" if tok.startswith("^{") else "subscript"))
        pos = m.end()
    if pos < len(text):
        parts.append((text[pos:], None))
    for seg, va in parts:
        if not seg:
            continue
        r_el = OxmlElement("w:r")
        rPr = OxmlElement("w:rPr")
        rFonts = OxmlElement("w:rFonts")
        for attr in ("w:ascii", "w:hAnsi", "w:cs"):
            rFonts.set(qn(attr), "Times New Roman")
        rPr.append(rFonts)
        sz = OxmlElement("w:sz")
        sz.set(qn("w:val"), sz_half_pt)
        rPr.append(sz)
        if va:
            v = OxmlElement("w:vertAlign")
            v.set(qn("w:val"), va)
            rPr.append(v)
        if highlight_yellow:
            hl = OxmlElement("w:highlight")
            hl.set(qn("w:val"), "yellow")
            rPr.append(hl)
        r_el.append(rPr)
        t_el = OxmlElement("w:t")
        t_el.set(qn("xml:space"), "preserve")
        t_el.text = seg
        r_el.append(t_el)
        p_el.append(r_el)


def populate_hrms_table(hrms_proto, row_dict: dict):
    tbl = copy.deepcopy(hrms_proto)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    data_row = tbl.findall("w:tr", ns)[1]
    cells = data_row.findall("w:tc", ns)
    hl_row = bool(row_dict.get("highlight_row"))
    ion_formula = str(row_dict.get("ion_formula", ""))
    if ion_formula and "_{" not in ion_formula:
        ion_formula = re.sub(r"([A-Za-z])(\d+)", r"\1_{\2}", ion_formula)
    ion_str = str(row_dict.get("ion", ""))
    if ion_str and "^{" not in ion_str:
        ion_str = re.sub(r"([+-])$", r"^{\1}", ion_str)
    vals = [
        str(row_dict.get("measured_mz", "")),
        str(row_dict.get("cal_mz", "")),
        str(row_dict.get("error_mmu", "")),
        str(row_dict.get("error_ppm", "")),
        ion_formula,
        ion_str,
    ]
    for tc, val in zip(cells, vals):
        p_el = tc.find("w:p", ns)
        for r_el in list(p_el.findall("w:r", ns)):
            p_el.remove(r_el)
        is_blank = (val.strip() == "")
        _append_rich_xml_runs(p_el, val if not is_blank else "[待补]", sz_half_pt="18",
                              highlight_yellow=(hl_row or is_blank))
    return tbl


def set_header_text(header_part, text: str):
    if not header_part.paragraphs:
        return
    p = header_part.paragraphs[0]
    for r in list(p.runs):
        p._p.remove(r._r)
    style_run(p.add_run(text), size=9, bold=False, hint="eastAsia")


def set_start_page_number(sectPr, start_page: int):
    if start_page <= 0:
        return
    pgNum = sectPr.find(qn("w:pgNumType"))
    if pgNum is None:
        pgNum = OxmlElement("w:pgNumType")
        sectPr.append(pgNum)
    pgNum.set(qn("w:start"), str(start_page))


def sanitize_doc_metadata(doc):
    cp = doc.core_properties
    cp.author = ""
    cp.last_modified_by = ""
    cp.comments = ""
    cp.keywords = ""
    cp.subject = ""
    cp.category = ""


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


def build_thesis_zh(doc, cfg: dict, hrms_tbl_proto, sectPr):
    sec = doc.sections[0]
    if cfg.get("even_header") is not None:
        set_header_text(sec.even_page_header, str(cfg["even_header"]))
    if cfg.get("odd_header") is not None:
        set_header_text(sec.header, str(cfg["odd_header"]))
    start_page = int(cfg.get("start_page") or 1)
    if start_page > 1:
        set_start_page_number(sectPr, start_page)

    ph = doc.add_paragraph()
    ph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    ph.paragraph_format.space_before = Pt(0)
    ph.paragraph_format.space_after = Pt(10)
    ph.paragraph_format.keep_with_next = True
    ol = OxmlElement("w:outlineLvl")
    ol.set(qn("w:val"), "0")
    ph._p.get_or_add_pPr().append(ol)
    style_run(ph.add_run(cfg.get("title", "附录1 新化合物的重要谱图")), size=16, bold=False,
              ascii_font="Times New Roman", east_asia="黑体", hint="eastAsia")

    fig_idx = 1
    for sp in cfg.get("spectra", []):
        p_im = doc.add_paragraph()
        p_im.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_im.paragraph_format.space_before = Pt(4 if sp.get("page_break") else 6)
        p_im.paragraph_format.space_after = Pt(1)
        p_im.paragraph_format.keep_with_next = True
        if sp.get("page_break"):
            p_im.paragraph_format.page_break_before = True
        img_path = sp.get("image", "")
        if img_path and os.path.isfile(img_path):
            max_w = float(sp.get("max_width_in") or sp.get("width_in") or 6.20)
            max_h = float(sp.get("max_height_in") or 0.0)
            pic_w = compute_fit_size_in(img_path, max_w, max_h)
            p_im.add_run().add_picture(img_path, width=Inches(pic_w))
        if sp.get("hrms_table") and hrms_tbl_proto is not None:
            tbl = populate_hrms_table(hrms_tbl_proto, sp["hrms_table"])
            body = doc.element.body
            body.insert(body.index(sectPr), tbl)
            for tr in tbl.findall(qn("w:tr")):
                for tc in tr.findall(qn("w:tc")):
                    for pel in tc.findall(qn("w:p")):
                        pel.get_or_add_pPr().append(OxmlElement("w:keepNext"))
        add_figure_caption(doc, sp.get("caption", ""), default_num=str(fig_idx), profile="thesis_zh")
        fig_idx += 1

    # Optional X-ray Crystallographic section in Chinese thesis appendix (own Word section for independent header!)
    xrays = cfg.get("xrays", [])
    tbl_idx = 1
    if xrays:
        if cfg.get("spectra"):
            sec2 = doc.add_section(WD_SECTION.NEW_PAGE)
            sec2.page_width = sec.page_width
            sec2.page_height = sec.page_height
            sec2.left_margin = sec.left_margin
            sec2.right_margin = sec.right_margin
            sec2.top_margin = sec.top_margin
            sec2.bottom_margin = sec.bottom_margin
            sec2.header_distance = sec.header_distance
            sec2.footer_distance = sec.footer_distance
            sec2.different_first_page_header_footer = False
            sec2.header.is_linked_to_previous = False
            sec2.even_page_header.is_linked_to_previous = False
            sec2.footer.is_linked_to_previous = True
            sec2.even_page_footer.is_linked_to_previous = True
            # Copy exact bottom-rule style from section 1 headers and set Appendix 2 title on even header
            def _write_sec_header(hdr_part, src_hdr_part, txt_val):
                p_dst = hdr_part.paragraphs[0]
                p_dst.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_dst.paragraph_format.space_before = Pt(0)
                p_dst.paragraph_format.space_after = Pt(0)
                src_pPr = src_hdr_part.paragraphs[0]._p.find(qn("w:pPr"))
                if src_pPr is not None:
                    src_bdr = src_pPr.find(qn("w:pBdr"))
                    if src_bdr is not None:
                        dst_pPr = p_dst._p.get_or_add_pPr()
                        old_b = dst_pPr.find(qn("w:pBdr"))
                        if old_b is not None:
                            dst_pPr.remove(old_b)
                        dst_pPr.append(copy.deepcopy(src_bdr))
                for r in list(p_dst.runs):
                    p_dst._p.remove(r._r)
                style_run(p_dst.add_run(txt_val), size=9, bold=False, hint="eastAsia")
            _write_sec_header(sec2.header, sec.header, str(cfg.get("odd_header", "学位论文")))
            _write_sec_header(sec2.even_page_header, sec.even_page_header, "附录2 单晶X射线衍射数据")
        for xi, xr in enumerate(xrays):
            if xi == 0:
                pxh = doc.add_paragraph()
                pxh.alignment = WD_ALIGN_PARAGRAPH.CENTER
                pxh.paragraph_format.space_before = Pt(0)
                pxh.paragraph_format.space_after = Pt(10)
                pxh.paragraph_format.keep_with_next = True
                ol2 = OxmlElement("w:outlineLvl")
                ol2.set(qn("w:val"), "0")
                pxh._p.get_or_add_pPr().append(ol2)
                style_run(pxh.add_run("附录2 单晶X射线衍射数据"), size=16, bold=False,
                          ascii_font="Times New Roman", east_asia="黑体", hint="eastAsia")
            elif xi > 0:
                doc.add_page_break()
            if xr.get("image") and os.path.isfile(xr["image"]):
                px = doc.add_paragraph()
                px.alignment = WD_ALIGN_PARAGRAPH.CENTER
                px.paragraph_format.keep_with_next = True
                pic_w = compute_fit_size_in(xr["image"], 4.60, 3.05)
                px.add_run().add_picture(xr["image"], width=Inches(pic_w))
                add_figure_caption(doc, xr.get("caption", f"化合物**{xr.get('compound', '')}**的单晶结构图"),
                                   default_num=str(fig_idx), profile="thesis_zh")
                fig_idx += 1
            rows_zh = xr.get("table_rows_zh") or []
            if rows_zh:
                add_three_line_crystal_table_zh(doc, str(xr.get("compound", "")), rows_zh, tbl_idx)
                tbl_idx += 1


def build_jmc_en(doc, cfg: dict, toc_sdt_proto, hrms_tbl_proto, sectPr):
    body = doc.element.body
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

    pt = doc.add_paragraph()
    pt.paragraph_format.space_after = Pt(8)
    pt.paragraph_format.keep_with_next = True
    style_run(pt.add_run("Table of Contents"), size=14, bold=True)
    if toc_sdt_proto is not None:
        body.insert(body.index(sectPr), toc_sdt_proto)

    if cfg.get("general_methods") or cfg.get("procedures") or cfg.get("scheme_conditions"):
        add_section_af(doc, "Chemistry", page_break_before=True)
        if cfg.get("general_methods"):
            pg = doc.add_paragraph()
            pg.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            pg.paragraph_format.line_spacing = 1.25
            add_rich_text(pg, cfg["general_methods"], size=12)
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
                add_rich_text(pp, entry["procedure"], size=12)
            if entry.get("characterization"):
                pc = doc.add_paragraph()
                pc.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                pc.paragraph_format.line_spacing = 1.25
                add_rich_text(pc, entry["characterization"], size=12)
        if cfg.get("scheme_conditions"):
            ps = doc.add_paragraph()
            ps.paragraph_format.space_before = Pt(8)
            style_run(ps.add_run("Reagents and conditions: "), size=12, bold=True)
            add_rich_text(ps, cfg["scheme_conditions"], size=12)

    fig_idx = 1
    spectra = cfg.get("spectra", [])
    if spectra:
        add_section_af(doc, "NMR, HRMS, and Optical Spectra", page_break_before=True)
        for sp in spectra:
            p_im = doc.add_paragraph()
            p_im.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_im.paragraph_format.keep_with_next = True
            if sp.get("page_break"):
                p_im.paragraph_format.page_break_before = True
            img_path = sp.get("image", "")
            if img_path and os.path.isfile(img_path):
                max_w = float(sp.get("max_width_in") or sp.get("width_in") or 5.3)
                max_h = float(sp.get("max_height_in") or 0.0)
                pic_w = compute_fit_size_in(img_path, max_w, max_h)
                p_im.add_run().add_picture(img_path, width=Inches(pic_w))
            if sp.get("hrms_table") and hrms_tbl_proto is not None:
                tbl = populate_hrms_table(hrms_tbl_proto, sp["hrms_table"])
                body.insert(body.index(sectPr), tbl)
                for tr in tbl.findall(qn("w:tr")):
                    for tc in tr.findall(qn("w:tc")):
                        for pel in tc.findall(qn("w:p")):
                            pel.get_or_add_pPr().append(OxmlElement("w:keepNext"))
            add_figure_caption(doc, sp.get("caption", ""), default_num=str(fig_idx), profile="jmc_en")
            fig_idx += 1

    xrays = cfg.get("xrays", [])
    if xrays:
        add_section_af(doc, "X-ray Crystallographic Data", page_break_before=True)
        for xr in xrays:
            xh = doc.add_paragraph()
            xh.paragraph_format.space_before = Pt(8)
            xh.paragraph_format.space_after = Pt(4)
            xh.paragraph_format.keep_with_next = True
            add_rich_text(xh, f"**X-ray Crystallographic Data for {xr.get('compound', '')}**", size=12, base_bold=True)
            if xr.get("image") and os.path.isfile(xr["image"]):
                px = doc.add_paragraph()
                px.alignment = WD_ALIGN_PARAGRAPH.CENTER
                px.paragraph_format.keep_with_next = True
                pic_w = compute_fit_size_in(xr["image"], float(xr.get("width_in", 4.6)), 3.6)
                px.add_run().add_picture(xr["image"], width=Inches(pic_w))
                add_figure_caption(doc, xr.get("caption", ""), default_num=str(fig_idx), bold_all=True, profile="jmc_en")
                fig_idx += 1
            if xr.get("experimental"):
                pe = doc.add_paragraph()
                pe.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                pe.paragraph_format.line_spacing = 1.25
                style_run(pe.add_run("Experimental. "), size=12, bold=True)
                add_rich_text(pe, xr["experimental"], size=12)
            if xr.get("crystal_data"):
                pd = doc.add_paragraph()
                pd.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                pd.paragraph_format.line_spacing = 1.25
                add_rich_text(pd, f"**Crystal data for {xr.get('compound', '')}:** {xr['crystal_data']}", size=12)


def main() -> None:
    ap = argparse.ArgumentParser(description="Build JMC Word SI or Chinese Thesis Appendix from si_manifest.json.")
    ap.add_argument("--manifest", required=True, help="Path to si_manifest.json.")
    ap.add_argument("--output", required=True, help="Output .docx path.")
    ap.add_argument("--profile", choices=("jmc_en", "thesis_zh"), default="",
                    help="Override profile (defaults to manifest['profile'] or 'jmc_en').")
    ap.add_argument("--template", default="", help="Optional custom template .docx.")
    ap.add_argument("--update-toc", action="store_true", help="Refresh TOC page numbers and SEQ FigureS fields via Word COM on Windows.")
    ap.add_argument("--cleanup-dir", default="", help="Optional temporary image directory to delete after embedding.")
    args = ap.parse_args()

    with open(args.manifest, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    profile = args.profile or cfg.get("profile") or "jmc_en"
    tpl_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates")
    default_tpl = os.path.join(
        tpl_dir,
        "thesis-zh-appendix-template.docx" if profile == "thesis_zh" else "jmc-si-template.docx",
    )
    tpl_path = args.template or default_tpl
    if not os.path.isfile(tpl_path):
        raise FileNotFoundError(f"Template not found: {tpl_path}")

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

    if profile == "thesis_zh":
        build_thesis_zh(doc, cfg, hrms_tbl_proto, sectPr)
    else:
        build_jmc_en(doc, cfg, toc_sdt_proto, hrms_tbl_proto, sectPr)

    sanitize_doc_metadata(doc)
    out_path = os.path.abspath(args.output)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    doc.save(out_path)
    print(f"Saved DOCX [{profile}]: {out_path}")

    if args.update_toc and platform.system() == "Windows":
        if update_word_toc_windows(out_path):
            print("Updated native Word fields/TOC/Figure S numbering via Word COM.")
        else:
            print("[WARN] Word COM update skipped/failed; press Ctrl+A then F9 in Word to refresh fields.")

    if args.cleanup_dir and os.path.isdir(args.cleanup_dir):
        shutil.rmtree(args.cleanup_dir, ignore_errors=True)
        print(f"Cleaned temporary directory: {args.cleanup_dir}")


if __name__ == "__main__":
    main()
