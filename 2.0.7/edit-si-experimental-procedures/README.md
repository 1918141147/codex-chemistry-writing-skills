# Edit SI Experimental Procedures (v2.0.7)

中英双语说明 | Dual-Profile Chemistry SI & Thesis Appendix Skill

## Overview / 简介

A portable, self-contained, zero-modification Agent Skill that converts processed analytical data folders and synthesis notes into publication-ready Word documents (`.docx`) using two switchable templates:

1. **`thesis_zh` — 中文天然产物/有机化学学位论文附录版式**
   - A4 竖版，非对称装订边距（左 `2.50 cm`、右 `1.92 cm`，版心 `16.58 cm`；上 `2.54 cm`、下 `2.30 cm`）；
   - 奇偶页交替页眉（`9 pt` 宋体居中 + 细底线，支持自定义文字）与居中 `10.5 pt` Times New Roman 连续页码（支持起始页码衔接正文）；
   - 每化合物固定 **4 页 / 8 图** 节奏，每页 2 图稳落不溢出：`¹H-NMR` + `¹³C-NMR（BB+DEPT）` → `HSQC` + `HMBC` → `¹H-¹H COSY` + `NOESY` → `IR` + `HR-ESI-MS / HR-EI-MS`；
   - 竖版长表型 `HR-EI-MS`（`h/w > 1.05`）自动独占一页避免压扁；支持可选 `UV` / `ECD` 谱图（2 图/页）及单晶 X 射线衍射附录（`图 S{n}.` 单晶结构图 + `表 S{n}.` 三线晶体学参数表）；
   - 中文居中图题 `图 S{n}. 新化合物{编号}的...`，`S{n}.` 与化合物编号自动加粗、核素与溶剂真上下标、`SEQ FigureS` / `SEQ TableS` 原生自动编号，频率严格读取核磁元数据（如 `125+150 MHz`、`600, 150 MHz`）。

2. **`jmc_en` — *Journal of Medicinal Chemistry* (JMC) / ACS 英文 Supporting Information 版式**
   - A4 竖版（`L/R = 3.175 cm`），封面页 + 第 2 页原生 Word 自动目录（`TOC \o "1-3" \h \z \u`）+ Chemistry（实验步骤与表征）+ NMR/HRMS/IR/UV/ECD 谱图（`¹H → ¹³C → HSQC → COSY → HMBC → NOESY → HRMS → IR/UV/ECD`）+ X-ray Crystallographic Data（`Experimental.` + `Crystal data for` 段落）；
   - 左对齐 `Figure S{n}.` 自动编号图题、6 列可编辑 HRMS 报告表（斜体 *m/z*、化学式下标与电荷上标）、居中 `S1, S2...` 页脚。

## Supported Input Modalities / 支持输入的数据类型

- **NMR（已处理好的 `.mnova` 文件优先，或 Bruker 原始目录兜底体检）**：
  - 严格**只读保护**（绝不修改源 `.mnova`，运行前后校验文件大小与修改时间）；
  - 默认 **`preserve_processed = true`**：不重选峰、不重积分、不重定标、不重做基线/相位；仅按实验室规范输出体检报告（`nmr_audit.json`：8 种常见氘代溶剂残余峰/TMS 定标偏移、¹H 峰与积分完整性、¹³C SNR 与基线漂移、重复页及 1D/2D 频率差告警）；
  - 仅在内存中完成出版级显示调整：隐藏 1D/2D 左上角原始标题、隐藏 1D Y 轴（2D 保留 F1 ppm 轴）、¹H 两位 / ¹³C 一位小数、隐藏多重峰框而不删数据、隐藏灰标杂质峰（可选保留）、兼容双对象叠页与 `specCount > 1` 的 `BB+DEPT` 叠图、规范化过粗 2D 等高线、2D 坐标范围与 1D 同步、¹³C 非溶剂峰拉至 `~68%` 高度（稀 ¹H 拉至 `~70%`），导出 `300 dpi`（`thesis_zh`）/ `240 dpi`（`jmc_en`）去白边 PNG 与 `NMR_extracted.txt`。
- **HRMS**：支持 PDF、图片及 Word（`.docx`）仪器报告（自动识别 `HR-ESI-MS` / `HR-EI-MS`；对含文本层的 Agilent Q-TOF PDF 或 `.docx` 报告自动提取 6 列可编辑表格，并校验极性/离子式/ppm 一致性；Word 报告自动单次批转并裁去重复原表）。
- **IR**：支持 PDF / PNG / JPG / BMP / TIF。
- **UV / ECD**：支持 PDF / PNG / JPG / BMP / TIF（自动区分 `UV` 与 `ECD`）。
- **X-ray 单晶**：支持 `.cif`（纯 Python 自动解析全部常规晶体学与精修字段，保留 `(esd)` 不确定度；存在多份同名/嵌套 CIF 时自动按字段完整度择优）+ 单晶结构图（`.png`/`.jpg`/`.bmp`/`.tif`）。
- **HPLC 纯度报告 & 实验步骤文字**：按 `references/jmc-si-word.md` 与 `references/jmc-characterization.md` 规范处理。

## Installation / 安装（开盒即用，零基础友好）

### Windows 一键全自动安装（推荐，免手动复制粘贴）
解压（右键压缩包 → **全部解压**）后，直接双击本文件夹根目录的 **`一键安装环境.bat`**：
- 纯英文极简启动器调用 `install_windows.ps1`（UTF-8 带 BOM，彻底规避 Windows 批处理中文/括号解析闪退）；
- **第一步先安装 Skill**：自动识别并装入本机已有的 AI 工具目录（`Codex` / `Claude Code` / `Antigravity` / `Cursor` / `DSH Next`，未识别到则安装到 `~/.agents/skills/`），即使后续网络异常 Skill 也已就位；
- **第二步自动检测 Python 3.9+**（含 `py -3`、`python` 及常见未加 `PATH` 的 Anaconda/Miniconda/Python 安装目录，自动跳过 Microsoft Store 占位快捷方式）；
- **第三步免重启自动装 Python**：若未检测到 Python，自动从 `npmmirror` 国内镜像（失败时回退 `python.org` 官方源 / `winget`）静默安装 Python `3.12.10` 并立即刷新当前窗口 `PATH`，**一次双击跑完，无需关窗口重开**；
- **第四步自动安装依赖并体检**：依次尝试清华 / 阿里云 / PyPI 官方源安装 `python-docx`、`numpy`、`Pillow`、`PyMuPDF`，完成 4 包加载自检与 **MestReNova** 自动检测；重启 AI 软件即可直接开用！

### 手动安装（macOS / Linux / 高级用户）
1. 安装 Python 3.9+（Windows 官网 `https://www.python.org/downloads/windows/` 安装时务必勾选 `Add python.exe to PATH`；macOS 可用 `brew install python`）。
2. 安装依赖包（核磁 `.mnova` 导出需本机已安装 MestReNova 14+，无 Mnova 时自动切换 Bruker 只读体检）：
   ```bash
   python -m pip install -r scripts/requirements.txt
   # 若国内下载较慢可加清华镜像：
   python -m pip install -r scripts/requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
   ```
3. 将整个 `edit-si-experimental-procedures/` 文件夹复制到任意支持 `SKILL.md` 的 Agent 技能目录中即可直接使用（无账号、无 API Key、无硬编码路径）。

## Usage Examples / 使用示例

安装完成后，可直接用自然语言对 Agent 说：
- > “`<路径A>` 下是已处理好的化合物核磁，`<路径B>` 是高分辨原始 PDF，`<路径C>` 是红外，`<路径D>` 是 ECD，`<路径E>` 是单晶数据，请帮我按**毕业论文格式**整理输出 Word。”
- > “把这几个文件夹里的核磁、HRMS、IR 和单晶 CIF 整理成 **JMC SI** 格式，并保留一份 `NMR_extracted.txt`。”

也可以直接用单条命令执行（任何终端/脚本均可复现）：

```bash
# 中文毕业论文附录（按需传入已有的目录参数）
python scripts/auto_build_si.py \
  --nmr-dir "<nmr_folder>" \
  --hrms-dir "<hrms_folder>" \
  --ir-dir "<ir_folder>" \
  --ecd-dir "<ecd_folder>" \
  --xray-dir "<xray_folder>" \
  --profile thesis_zh \
  --odd-header "<学位论文页眉>" \
  --even-header "附录1 新化合物的重要谱图" \
  --start-page 1 \
  --output "<output_dir>/附录1_新化合物谱图_v1.docx" \
  --update-toc

# JMC / ACS 英文 SI
python scripts/auto_build_si.py \
  --nmr-dir "<nmr_folder>" \
  --hrms-dir "<hrms_folder>" \
  --ir-dir "<ir_folder>" \
  --ecd-dir "<ecd_folder>" \
  --xray-dir "<xray_folder>" \
  --profile jmc_en \
  --title "<Manuscript Title>" \
  --authors "<Author Names>" \
  --affiliation "<Institution>" \
  --output "<output_dir>/SI_v1.docx" \
  --update-toc
```

## What's New in v2.0.7 / 更新说明

- **修复 Windows 一键安装脚本闪退与未装 Python 问题**：改用纯英文 `.bat` 启动器 + `install_windows.ps1`（UTF-8 BOM），修复原 `.bat` 中 `"通用 Agent (.agents)"` 括号引发的 `exit 255` 崩溃；改为“先装 Skill、后装环境”，新增 `.dsh`（DSH Next）与未加 `PATH` 的 Anaconda/Miniconda 自动识别；支持 `npmmirror` 国内镜像静默安装 Python `3.12.10` 并同窗口自动续跑依赖安装（清华 / 阿里云 / 官方源）。
- **新增 `--auto-multiplets {off,auto,force}`（¹H 多重峰自动分析）**：针对未做或仅部分做多重峰分析的 `.mnova` 谱图，按积分区间自动归并保守白名单峰型（`s` / `br s` / `d` / `dd` / `t` / `q`，其余归为 `m`），并保留已手动标注的多重峰（默认模式保持原处理不变）。

## Outputs / 输出清单

默认仅保留 **2 个干净文件**：
- 目标 `.docx`（自动清除模板文档元数据，支持 Windows Word COM 自动刷新图号/表号/目录页码；未装 Word 时可在打开后按 `Ctrl+A` → `F9` 刷新；缺失或冲突数据以黄色高亮标注，常规基线/定标微小漂移不标注）；
- `NMR_extracted.txt`（¹H 2 位 / ¹³C 1 位小数提取记录）。

如需排查详情，可额外传入 `--debug-artifacts` 输出 `nmr_audit.json`、`inventory.tsv`、`matching_report.md` 和 `si_manifest.json`。
