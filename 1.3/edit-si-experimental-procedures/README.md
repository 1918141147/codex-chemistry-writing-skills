# Edit SI Experimental Procedures (Portable Chemistry SI Skill)

中英双语说明 | Bilingual Guide for **Antigravity / Codex / Claude Code / Cursor**

## Overview / 简介
A portable, deterministic Agent Skill for drafting and assembling *Journal of Medicinal Chemistry* (JMC) / ACS organic synthesis Supporting Information (`.docx`) directly from raw experimental notes, `.mnova` / Bruker NMR data, HRMS reports, and X-ray CIF files.

本技能用于从原始合成实验记录、`.mnova` / Bruker 核磁数据、HRMS 报告及 X-ray CIF 文件直接整理并组装 JMC / ACS 标准 Word 版 Supporting Information（`.docx`），将所有确定性导出与排版动作收拢进脚本，跨电脑、跨不同 Agent 均可稳定复用。

## Key Highlights / 核心亮点
- **Zero-modification Mnova 14 batch normalization (`scripts/mnova_export.qs` + `scripts/prepare_nmr_assets.py`)**:
  - Hides top-left raw file titles and 1D Y-axis ticks (while keeping 2D F1 vertical axes);
  - Standardizes peak decimals automatically (**¹H = 2 decimals, ¹³C = 1 decimal**);
  - Removes multiplet callout boxes & overlapping multiplet integrals while keeping top peak picks, regular bottom integrals, and structure insets;
  - Applies **smart full-spectrum symmetric zoom** (high-field ~0 ppm, low-field padded past the leftmost peak) and normalizes **¹³C compound peak height to ~3/4 height**;
  - Simultaneously writes `NMR_extracted.txt` for transparent provenance auditing and cleans up temporary PDFs automatically.
- **Sanitized JMC Word SI template (`templates/jmc-si-template.docx` + `scripts/build_si_from_manifest.py`)**:
  - Dedicated Page 2 native Word Table of Contents (`TOC \o "1-3" \h \z \u`) with automatic Word COM page-number refresh on Windows;
  - Continuous `SEQ FigureS` numbering, `S1, S2...` centered footer page numbers, and 6-column editable HRMS report tables.

## Installation / 安装方式
Install Python dependencies (`python -m pip install -r scripts/requirements.txt`), then copy the entire `edit-si-experimental-procedures/` folder into your agent's skill directory:
- **Codex**: `~/.codex/skills/edit-si-experimental-procedures/`
- **Claude Code**: `~/.claude/skills/edit-si-experimental-procedures/`
- **Antigravity**: `~/.gemini/config/plugins/<your-plugin>/skills/edit-si-experimental-procedures/` or `<workspace>/.agents/skills/edit-si-experimental-procedures/`

## Quick CLI Usage / 命令行速查
```bash
# 1. Extract NMR_extracted.txt + publication-clean 240 dpi PNGs (read-only)
python scripts/prepare_nmr_assets.py --input-dir "<nmr_folder>" --output-dir "<work_dir>"

# 2. Optional read-only Bruker purity & formula audit
python scripts/extract_bruker_nmr.py "<bruker_folder>" --formula "CMPD:C18H12Br4N2S2"

# 3. Assemble Word SI with Page 2 native TOC refresh & clean temporary PNGs
python scripts/build_si_from_manifest.py --manifest si_manifest.json --output SI_v1.docx --update-toc --cleanup-dir "<work_dir>/png"
```
