# Version 2.0.7 Release Notes / 2.0.7 版本更新说明

[中文](#中文) · [English](#english)

## 中文

`2.0.7` 是针对 **`edit-si-experimental-procedures`** 的稳定性修复与功能增强版，重点修复 Windows 一键安装脚本闪退与无法自动安装 Python 的 Bug，并新增未分析/部分分析 `.mnova` 谱图的 `¹H` 多重峰自动归并功能；`jmc-manuscript-workflow` 保持与 `2.0` 一致。

### 修复的 Bug

1. **修复 Windows 一键安装脚本崩溃导致 Skill 零复制问题（`一键安装环境.bat`）**
   - 原 `.bat` 在未检测到 Codex / Claude Code / Antigravity / Cursor 时，兜底分支传入带英文括号的标签 `"通用 Agent (.agents)"`，在 `:CopySkill` 的 `if (...)` 块中触发批处理提前闭合括号崩溃（`已在目标目录运行: was unexpected at this time.`，退出码 `255`），导致 0 个文件被复制。
   - 改为**纯英文极简 `.bat` 启动器（11 行 ASCII，CRLF）+ `install_windows.ps1`（UTF-8 带 BOM，CRLF）**，彻底规避 Windows `cmd.exe` 的中文编码、括号与 `!` 延迟变量解析问题，并新增未解压直接双击时的保护提示。
2. **修复未装 Python 或 `winget` 失败时既不装 Python 也不装 Skill 的问题**
   - **调整为“先装 Skill，再装环境”**：即使后续离线或环境安装失败，Skill 文件也已完整安装到位。
   - 原脚本只依赖 `winget`，且安装成功即 `exit /b 0` 要求关窗口重开；新版扩展检测未加 `PATH` 的 Anaconda / Miniconda / 常见 Python 目录，缺 Python 时按 **`npmmirror` 国内镜像 → `python.org` 官方源 → `winget`** 静默安装 Python `3.12.10`（校验文件大小 `>15 MB` 且为有效 PE 可执行文件），安装后自动刷新当前会话 `PATH` 并立即继续装依赖，**一次双击跑完**。
   - 新增 **`.dsh`（DSH Next）** 目录自动识别，保留 Codex / Claude Code / Antigravity / Cursor 与兜底 `~/.agents/skills/`。
3. **修复 pip 自升级 SSL 超时阻塞依赖安装问题**
   - 跳过易卡 SSL EOF 的 pip 自升级步骤，按**清华 → 阿里云 → PyPI 官方源**顺序（`--timeout 30 --retries 2`）安装 `python-docx` / `numpy` / `Pillow` / `PyMuPDF`，并通过环境变量安全传参执行 `MestReNova` 路径自检（兼容含中文、空格、括号、`!` 的路径）。

### 新增功能

- **新增 `--auto-multiplets {off,auto,force}`（¹H 多重峰自动分析）**：针对未做或仅部分做了多重峰分析的 `.mnova` 谱图（`scripts/mnova_export.qs`、`scripts/prepare_nmr_assets.py`、`scripts/auto_build_si.py`），按积分区间自动归并保守白名单峰型（`s` / `br s` / `d` / `dd` / `t` / `q`，其余统一归为 `m`），并保留已手动标注的多重峰。

---

## English

Version `2.0.7` is a bug-fix and enhancement release for **`edit-si-experimental-procedures`**, resolving Windows one-click installer crashes and Python installation failures while adding optional ¹H automatic multiplet analysis for unpicked or partially picked `.mnova` files. `jmc-manuscript-workflow` remains unchanged from `2.0`.

### Bug Fixes

1. **Fixed Windows `.bat` installer crash leaving zero skill files copied**
   - Previously, the fallback label `"通用 Agent (.agents)"` contained literal parentheses expanded inside an `if (...)` block in `:CopySkill`, crashing `cmd.exe` with exit code `255` (`was unexpected at this time.`) when no Codex/Claude/Antigravity/Cursor directory was detected.
   - Replaced with a minimal **pure-ASCII `.bat` launcher** calling **`install_windows.ps1` (UTF-8 with BOM, CRLF)**, eliminating `cmd.exe` encoding, parenthesis, and delayed-expansion (`!`) bugs, and adding an extraction guard when run directly inside a zip preview window.
2. **Fixed installer aborting before copying the skill when Python/`winget` fails**
   - Reordered to **install the Skill first**, before checking or installing Python/dependencies, so network issues never prevent skill installation.
   - Added detection for common non-`PATH` Python / Anaconda / Miniconda paths, multi-source silent Python `3.12.10` setup (`npmmirror` → `python.org` → `winget`) with size (`>15 MB`) and PE (`MZ`) header validation, same-session `PATH` refresh (no close-and-relaunch required), and `.dsh` (DSH Next) directory detection.
3. **Hardened pip install and `MestReNova` path detection**
   - Removed the unnecessary pip self-upgrade step that could stall on SSL errors, added fast multi-mirror fallback (Tsinghua → Aliyun → PyPI with `--timeout 30 --retries 2`), and passed the script path via environment variable to avoid quoting failures on paths containing spaces, CJK characters, parentheses, or `!`.

### New Feature

- **Added `--auto-multiplets {off,auto,force}`**: Automatically groups ¹H peaks by integral ranges into a conservative multiplet whitelist (`s`, `br s`, `d`, `dd`, `t`, `q`; all others → `m`) for unpicked or partially picked `.mnova` spectra while preserving manually curated multiplets (`scripts/mnova_export.qs`, `scripts/prepare_nmr_assets.py`, `scripts/auto_build_si.py`).
