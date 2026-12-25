#!/usr/bin/env python3
"""
Create templates/thesis-zh-appendix-template.docx for Chinese thesis appendix formatting:
  - A4 portrait (21.00 x 29.70 cm)
  - Asymmetric binding margins: L=2.50 cm, R=1.92 cm (width 16.58 cm), T=2.54 cm, B=2.30 cm
  - Alternating odd/even headers with thin bottom rule (9 pt SimSun centered)
      * Even page header: 附录1 新化合物的重要谱图 (customizable at build time)
      * Odd page header : 硕士学位论文 (blank or customizable via odd_header / --odd-header)
  - Centered continuous Arabic PAGE field footer (10.5 pt Times New Roman)
  - Clones af1 6-column HRMS table prototype from jmc-si-template.docx so editable Q-TOF tables
    remain seamlessly supported in thesis_zh mode without modifying jmc-si-template.docx.
"""

import copy
import os
import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt


def set_rfonts(r, ascii_font="Times New Roman", east_asia="宋体", hint=None):
    r.font.name = ascii_font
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


def add_bottom_border(p, sz="6", color="000000", space="4"):
    pPr = p._p.get_or_add_pPr()
    pBdr = pPr.find(qn("w:pBdr"))
    if pBdr is None:
        pBdr = OxmlElement("w:pBdr")
        pPr.append(pBdr)
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), sz)
    bottom.set(qn("w:space"), space)
    bottom.set(qn("w:color"), color)
    pBdr.append(bottom)


def fill_header(header_part, text: str):
    p = header_part.paragraphs[0]
    p.text = ""
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run(text)
    r.font.size = Pt(9)
    set_rfonts(r, "Times New Roman", "宋体", hint="eastAsia")
    add_bottom_border(p, sz="6", color="000000", space="3")


def fill_page_footer(footer_part):
    p = footer_part.paragraphs[0]
    p.text = ""
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)

    def make_fld_run(elem=None, txt=None):
        r = p.add_run(txt or "")
        r.font.size = Pt(10.5)
        set_rfonts(r, "Times New Roman", "宋体")
        if elem is not None:
            r._r.append(elem)

    f_begin = OxmlElement("w:fldChar")
    f_begin.set(qn("w:fldCharType"), "begin")
    make_fld_run(f_begin)

    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = " PAGE "
    make_fld_run(it)

    f_sep = OxmlElement("w:fldChar")
    f_sep.set(qn("w:fldCharType"), "separate")
    make_fld_run(f_sep)

    make_fld_run(txt="1")

    f_end = OxmlElement("w:fldChar")
    f_end.set(qn("w:fldCharType"), "end")
    make_fld_run(f_end)


def main():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tpl_dir = os.path.join(base_dir, "templates")
    jmc_tpl = os.path.join(tpl_dir, "jmc-si-template.docx")
    out_tpl = os.path.join(tpl_dir, "thesis-zh-appendix-template.docx")

    doc = docx.Document()
    # Configure Normal style
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    rPr = normal._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs"):
        rFonts.set(qn(attr), "Times New Roman")
    rFonts.set(qn("w:eastAsia"), "宋体")

    # Configure A4 + asymmetric thesis appendix margins
    sec = doc.sections[0]
    sec.page_width = Cm(21.00)
    sec.page_height = Cm(29.70)
    sec.left_margin = Cm(2.50)
    sec.right_margin = Cm(1.92)
    sec.top_margin = Cm(2.54)
    sec.bottom_margin = Cm(2.30)
    sec.header_distance = Cm(1.35)
    sec.footer_distance = Cm(1.50)
    sec.different_first_page_header_footer = False

    # Enable alternating odd/even page headers
    doc.settings.odd_and_even_pages_header_footer = True
    # Ask Word to refresh fields on open
    settings_el = doc.settings.element
    if settings_el.find(qn("w:updateFields")) is None:
        uf = OxmlElement("w:updateFields")
        uf.set(qn("w:val"), "true")
        settings_el.append(uf)

    fill_header(sec.even_page_header, "附录1 新化合物的重要谱图")
    fill_header(sec.header, "学位论文")
    fill_page_footer(sec.even_page_footer)
    fill_page_footer(sec.footer)

    # Copy one prototype 6-column HRMS table (without altering jmc-si-template.docx)
    hrms_proto = None
    if os.path.isfile(jmc_tpl):
        jmc_doc = docx.Document(jmc_tpl)
        for ch in jmc_doc.element.body:
            if ch.tag.split("}")[-1] == "tbl":
                hrms_proto = copy.deepcopy(ch)
                break
    if hrms_proto is not None:
        # Remove w:tblStyle reference to missing 'af1' and ensure clean borders
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        tblPr = hrms_proto.find("w:tblPr", ns)
        if tblPr is not None:
            ts = tblPr.find("w:tblStyle", ns)
            if ts is not None:
                tblPr.remove(ts)
            tblBorders = tblPr.find("w:tblBorders", ns)
            if tblBorders is not None:
                tblPr.remove(tblBorders)
            bdr = OxmlElement("w:tblBorders")
            for side, val in (("top", "single"), ("bottom", "single"), ("insideH", "single"),
                              ("left", "single"), ("right", "single"), ("insideV", "single")):
                el = OxmlElement(f"w:{side}")
                el.set(qn("w:val"), val)
                el.set(qn("w:sz"), "4")
                el.set(qn("w:space"), "0")
                el.set(qn("w:color"), "000000")
                bdr.append(el)
            tblPr.append(bdr)
        sectPr = doc.element.body.find(qn("w:sectPr"))
        doc.element.body.insert(list(doc.element.body).index(sectPr), hrms_proto)

    doc.save(out_tpl)
    print(f"Created thesis template: {out_tpl}")


if __name__ == "__main__":
    main()
