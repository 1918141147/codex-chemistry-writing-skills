# Version 2.0 Release Notes / 2.0 版本更新说明

[中文](#中文) · [English](#english)

## 中文

`2.0` 将 **`edit-si-experimental-procedures`** 全面升级为支持**双主题版式 + 全模态一键组装 + 严格零信息脱敏**的开盒即用版本；`jmc-manuscript-workflow` 保持与 `1.3` 一致。

### 核心更新（`edit-si-experimental-procedures`）

1. **双主题可切换 Word 模板**
   - **`jmc_en`（默认）**：保留 *Journal of Medicinal Chemistry* / ACS 英文 SI 排版（封面页 + 第 2 页原生 Word 自动目录 + Chemistry + NMR/HRMS/IR/UV/ECD + X-ray 单晶）。
   - **`thesis_zh`（新增）**：中文天然产物/有机化学学位论文附录模板（A4 非对称装订边距、奇偶页交替页眉、连续页码、`附录2` 独立 Word 分节页眉、居中 `图 S{n}.` 粗体编号与真上下标、每页 2 图连续排版）。

2. **全模态一键组装流水线（`scripts/auto_build_si.py` + `scripts/parse_cif.py` + `scripts/build_si_manifest.py`）**
   - 一条命令接管 **NMR（`.mnova` / Bruker）+ HRMS（PDF / 图片 / `.docx` 仪器报告）+ IR + UV/ECD + X-ray 单晶（`.cif` + 结构图）**。
   - **跨文件夹精确优先匹配**（`exact` > `substring` > `parent_folder`），歧义/多余文件不静默乱配；输出目录默认极致精简，仅保留 **目标 `.docx` + `NMR_extracted.txt`**（传入 `--debug-artifacts` 可保留全部审计与匹配报告）。
   - **HRMS 优化**：支持单会话 Word COM 批转 `.docx` 报告、按目标分子量自动选取局部放大单图、下方配可编辑 6 列 `af1` 表（自动校验极性/离子式/ppm），取消孤立单页，正常 2 图/页连续流动。
   - **单晶 `.cif` 解析**：纯 Python 自动解析并保留 `(esd)` 不确定度，多份同名/嵌套 CIF 自动按完整度择优；`thesis_zh` 输出 `图 S{n}.` 单晶图 + 22 行三线晶体学参数表（`表 S{n}.`），`jmc_en` 输出 `Experimental.` 与 `Crystal data` 段落。

3. **只读核磁导出稳定性与微量天然产物缩放（`scripts/mnova_export.qs` + `scripts/prepare_nmr_assets.py`）**
   - 新增串行文件锁、运行中 Mnova GUI 安全检测（绝不强杀界面）及源 `.mnova` 大小/`mtime_ns` 只读校验。
   - 默认 **`preserve_processed = true`**：不重选峰、不重积分、不重定标、不改动源数据；覆盖 **8 种常用氘代溶剂**；同时兼容双对象叠页与 `specCount > 1` 两种 `BB+DEPT` 叠图。
   - **统一 `¹H` ~70% 缩放**：取消 `fitToHighestCompound()` 分支，自动排除 `TMS`（≤ 0.20 ppm）、残余溶剂及常见水峰（`CDCl₃` 1.56、`DMSO` 3.33、`CD₃OD` 4.87 等），微量天然产物即使水峰/溶剂峰极高也不会压扁真实信号，且不裁切真实峰顶。

4. **富文本图题、缺失/冲突黄色高亮与模板彻底脱敏**
   - `build_si_from_manifest.py` 支持 `**粗体**`、`*斜体*`、`^{上标}`、`_{下标}` 与 `==黄色高亮==` 语法，自动分片中英字体并刷新原生 `SEQ FigureS` / `SEQ TableS` 域。
   - 仅对真正**缺失或冲突**的数据（如缺失晶体字段 `[待补充]`、缺失溶剂/频率/峰标/积分、HRMS 数值冲突）标黄高亮，常规基线/定标微小漂移不再标黄打扰。
   - 全面清除脚本、文档、示例与两个 `.docx` 模板内部的 XML 元数据（作者/修改人/WPS 指纹/缩略图），且每次导出 `.docx` 前自动抹除文档元数据。

---

## English

Version `2.0` upgrades **`edit-si-experimental-procedures`** into a dual-profile, multi-modality, privacy-sanitized, plug-and-play workflow while keeping `jmc-manuscript-workflow` unchanged from `1.3`.

### Highlights (`edit-si-experimental-procedures`)

1. **Dual Word templates**: `jmc_en` (default JMC/ACS English SI with Page 2 native TOC) and new `thesis_zh` (Chinese thesis appendix layout with A4 asymmetric margins, alternating odd/even headers, independent `Appendix 2` section header, continuous numbering, and centered `图 S{n}.` captions).
2. **One-command multi-modality pipeline (`scripts/auto_build_si.py`, `scripts/parse_cif.py`, `scripts/build_si_manifest.py`)**: Processes NMR (`.mnova`/Bruker), HRMS (PDF/image/`.docx`), IR, UV/ECD, and X-ray single-crystal data (`.cif` + structure images) with exact-first cross-folder matching, completeness-ranked CIF selection (including nested `olex2/temp`), single zoomed target-mass HRMS trace + editable 6-column table flowing cleanly 2-per-page, and pure-Python `.cif` parsing (preserving `(esd)` values) into `jmc_en` prose or `thesis_zh` three-line tables. Defaults to a clean **2-file output** (`.docx` + `NMR_extracted.txt`; pass `--debug-artifacts` for JSON/TSV/matching reports).
3. **Hardened read-only Mnova export & uniform ¹H scaling**: Adds mutex locking, running-GUI detection, source size/`mtime_ns` verification, 8 common deuterated solvents, dual-mode `BB+DEPT` handling, and **uniform ~70% ¹H scaling** (excluding TMS, residual solvent, and water peaks so trace compounds remain clear without clipping real peak tops).
4. **Rich-text captions, targeted yellow highlights & full metadata sanitization**: Parses `**bold**`, `*italic*`, `^{sup}`, `_{sub}`, and `==highlight==` with CJK/ASCII font splitting and `SEQ FigureS` / `SEQ TableS` fields. Yellow highlighting marks only genuinely missing or conflicting fields (e.g., `[待补充]`, missing solvent/frequency/peaks/integrals, HRMS discrepancies). Strips all personal/template XML metadata from both templates and every generated `.docx`.
