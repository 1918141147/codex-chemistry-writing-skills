# Codex Chemistry Writing Skills 1.3

[中文](#中文) · [English](#english)

## 中文

本版重点升级了 Supporting Information（SI）技能 **`edit-si-experimental-procedures`**，将谱图导出、NMR 数据提取与 Word 原生目录排版收拢为可移植的确定性脚本管线，跨电脑、跨不同 Agent（Codex / Antigravity / Claude Code / Cursor）均可稳定复现；`jmc-manuscript-workflow` 保持 1.2 版规则不变。

- **Mnova 14 只读批导出与出版级规范化（`scripts/mnova_export.qs` + `scripts/prepare_nmr_assets.py`）**：
  - 纯命令行调用（无 GUI 弹窗阻塞 Agent），自动探测 Windows/macOS 上的 MestReNova，**全程仅在内存中规范化，绝不修改原 `.mnova` 文件**；
  - **自动提取 `NMR_extracted.txt`**：在清空视觉框前先提取 ¹H（含多重峰与正确 *J* 偶合常数，统一保留 **2 位小数**）与 ¹³C（统一保留 **1 位小数**）文本，便于交叉核对；
  - **统一谱图视觉规范**：隐藏左上角原始文件名标题、仅隐藏 1D 谱图的 Y 轴刻度（2D 完整保留 F1 纵轴）、统一标峰小数位（¹H 2 位 / ¹³C 1 位）、清除多重峰方框与重叠紫线（保留顶部峰标、常规积分与分子结构插图）；
  - **智能全谱视野与峰高控制**：¹H/¹³C 自动取对称全谱范围（高场贴近 0 ppm、低场按最左端信号自动留白），**2D 谱（COSY / HSQC / HMBC / NOESY）F1/F2 轴自动对齐同一化合物的一维 ¹H/¹³C 范围**，并将 **¹³C 化合物最高峰高度归一化至画布约 3/4**（避免溶剂峰压扁样品信号）；
  - 临时矢量 PDF 在系统临时目录中渲染为 240 dpi 裁边 PNG 并自动清理；若无 Mnova 环境，自动降级调用 `scripts/extract_bruker_nmr.py` 只读扫描 Bruker 原始数据。
- **脱敏 Word SI 母版与一键组装（`templates/jmc-si-template.docx` + `scripts/build_si_from_manifest.py`）**：
  - 内置脱敏 JMC/ACS Word SI 母版（A4、Times New Roman + 宋体、第 2 页独立 **Word 原生自动目录 `TOC \o "1-3" \h \z \u`**、自动编号 `af` 一级标题、6 列表格样式的 HRMS 报告表、`SEQ FigureS` 自动图号及居中 `S1, S2...` 页脚）；
  - 支持读取结构化 `si_manifest.json` 一键生成 Word SI，Windows 下自动调用 Word COM 刷新第 2 页真实目录页码与图号，并在嵌图后自动清理临时图片目录。

在 Codex 的 Skill Installer 中选择本仓库的 [主文技能](./jmc-manuscript-workflow/) 或 [SI 技能](./edit-si-experimental-procedures/)。也可以下载 Release 的 ZIP，解压后复制对应的技能目录。历史版本见 [1.2](../1.2/) 和 [1.1](../1.1/)。

## English

This release upgrades **`edit-si-experimental-procedures`** with a portable, deterministic script pipeline for read-only NMR extraction, publication-clean spectrum rendering, and native Word SI assembly across different machines and AI agents (Codex, Antigravity, Claude Code, Cursor); `jmc-manuscript-workflow` remains at version 1.2.

- **Read-only Mnova 14 batch normalization & NMR text extraction (`scripts/mnova_export.qs` + `scripts/prepare_nmr_assets.py`)**:
  - Pure CLI workflow (no GUI dialogs) with automatic MestReNova discovery on Windows/macOS; operates **strictly in memory without ever modifying source `.mnova` files**;
  - **Extracts `NMR_extracted.txt`** (¹H with multiplet *J*-couplings to **2 decimals**, ¹³C to **1 decimal**) before clearing multiplet callout boxes;
  - **Enforces uniform publication-clean styling**: hides top-left raw file titles, hides Y-axis ticks on 1D spectra only (2D retains F1 axes), standardizes peak decimals (¹H = 2, ¹³C = 1), and clears multiplet boxes/overlapping multiplet integrals while keeping peak picks, regular integrals, and structure insets;
  - **Smart symmetric full-spectrum zoom & height normalization**: sets ¹H/¹³C windows automatically from ~0 ppm to the leftmost compound signal + padding, **synchronizes 2D F1/F2 axes to the same compound's 1D ¹H/¹³C ranges**, and scales **¹³C compound peak heights to ~3/4 of the plot height**;
  - Renders vector PDFs in a temporary directory (auto-cleaned) to cropped 240 dpi PNGs, and falls back to `scripts/extract_bruker_nmr.py` for read-only Bruker scanning when Mnova is unavailable.
- **Sanitized JMC Word SI template & manifest assembler (`templates/jmc-si-template.docx` + `scripts/build_si_from_manifest.py`)**:
  - Bundles a sanitized JMC/ACS Word template (A4, Times New Roman + SimSun, dedicated Page 2 native Word `TOC \o "1-3" \h \z \u`, auto-numbered `af` headings, 6-column `af1` HRMS table, `SEQ FigureS` numbering, and centered `S1, S2...` footer page numbers);
  - Assembles `.docx` from `si_manifest.json`, refreshes real Page 2 TOC page numbers via Word COM on Windows, and optionally cleans up temporary PNG folders after embedding.

In the Codex Skill Installer, choose this repository and the [manuscript skill](./jmc-manuscript-workflow/) or the [SI skill](./edit-si-experimental-procedures/). You can also download the release ZIP and copy the selected skill folder. See [1.2](../1.2/) and [1.1](../1.1/) for previous versions.
