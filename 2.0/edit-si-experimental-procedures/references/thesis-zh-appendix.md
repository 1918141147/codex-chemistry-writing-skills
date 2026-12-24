# Chinese Thesis Appendix Layout (`thesis_zh` Profile)

Standardize Chinese natural-product and organic-chemistry thesis appendix formatting (`thesis_zh`). Use this profile when assembling graduation thesis appendices while keeping the default `jmc_en` JMC Supporting Information layout completely unchanged.

## Page Setup & Running Headers

- **Paper**: A4 portrait (`21.00 × 29.70 cm`).
- **Margins**: Asymmetric binding margins — Left `2.50 cm`, Right `1.92 cm` (printable width `16.58 cm`), Top `2.54 cm`, Bottom `2.30 cm`; Header `1.35 cm`, Footer `1.50 cm`.
- **Alternating Odd/Even Headers** (`different_odd_and_even_pages_header_footer = true`):
  - **Even pages**: Appendix title (default `附录1 新化合物的重要谱图`), centered, `9 pt` 宋体, thin black bottom rule (`0.75 pt`).
  - **Odd pages**: Configurable thesis title (leave empty or customize via `odd_header` / `--odd-header`), centered, `9 pt` 宋体, thin black bottom rule (`0.75 pt`).
- **Footers**: Centered continuous Arabic page number (`PAGE` field, `10.5 pt` Times New Roman), with optional `start_page` in manifest (`pgNumType w:start`) to continue seamlessly from main thesis chapters.
- **Appendix Heading (Page 1)**: Centered `16 pt` 黑体 (`SimHei`), e.g. `附录1 新化合物的重要谱图`, with `outlineLvl = 0` so native Word TOC picks it up if embedded in a full thesis.

## Fixed Compound Rhythm (8 Figures / 4 Pages)

Group figures by final compound identifier. Each compound targets **4 pages, 2 figures per page** in this fixed sequence:

1. **Page 1**: `¹H-NMR` + `¹³C-NMR（BB+DEPT）` (falls back to standalone `¹³C-NMR` if no stacked BB+DEPT page exists)
2. **Page 2**: `HSQC` + `HMBC`
3. **Page 3**: `¹H-¹H COSY` + `NOESY` (or `ROESY` if supplied instead of `NOESY`)
4. **Page 4**: `IR` + `HR-ESI-MS` (or `HR-EI-MS`)
5. **Optional optical spectra**: `UV` / `ECD` paired 2 per page.
6. **Optional X-ray appendix** (`附录2 单晶X射线衍射数据`): crystal structure figure (`图 S{n}.`) + compact three-line crystallographic parameter table (`表 S{n}.`).

**Smart pagination guard**:
- Standard NMR figures auto-fit within `max_width_in = 6.20 in` (`15.75 cm`) and `max_height_in = 4.25 in` (`10.80 cm`); Page 1 of the appendix tightens `max_height_in` to `3.70 in` (`9.40 cm`) to accommodate the `16 pt` heading.
- IR spectra fit within `max_width_in = 6.30 in`, `max_height_in = 3.10 in`.
- Portrait / tall `HR-EI-MS` fragmentation table images (`height / width > 1.05`) automatically break to a **dedicated solo page** (`max_width_in = 6.10 in`, `max_height_in = 8.95 in`) instead of shrinking into illegibility or leaving awkward half-page collisions.
- Landscape `HR-ESI-MS` reports (`height / width ≤ 1.05`) pair with `IR` on Page 4, with optional editable 6-column `af1` report table (`m/z`, `Calc m/z`, `Diff (mDa)`, `Diff (ppm)`, `Ion Formula`, `Ion`).

## Caption Typography

Centered below each figure, single line, Chinese house style:

`图 S{n}. 新化合物{id}的{type}（{freq}, {solvent}）`

- `图` / `新化合物` / `的` / `谱（` / `）` / `谱图`: `12 pt` 宋体 (`SimSun`).
- `S{n}.` and compound ID **`{id}`**: **`12 pt` Times New Roman Bold**.
- Native Word field `SEQ FigureS \* ARABIC \* CHARFORMAT` drives the figure digit so `Ctrl+A` → `F9` refreshes numbering continuously.
- True Word superscripts/subscripts for `¹H`, `¹³C`, `¹H-¹H`, `CDCl₃`, `DMSO-d₆`, `CD₃OD`, `C₅D₅N`, etc.
- Parenthetical acquisition metadata pulled **strictly from NMR metadata** (never blindly copied from prose):
  - `¹H-NMR`, `¹H-¹H COSY`, `NOESY`, `ROESY`, `TOCSY`: single frequency, e.g. `（600 MHz, CDCl₃）`
  - `¹³C-NMR（BB+DEPT）`: dual frequency when BB and DEPT differ or both exist, e.g. `（125+150 MHz, CDCl₃）`
  - `HSQC`, `HMBC`: dual-axis frequency, e.g. `（600, 150 MHz, CDCl₃）`
  - `IR`, `HR-ESI-MS`, `HR-EI-MS`: no frequency/solvent parentheses.

## Preserve-Processed NMR Export & Standard Audit

Thesis `.mnova` files are normally already phased, calibrated, peak-picked, and integrated. Under the default **`preserve_processed = true`** rule:

- **Zero modification** of source `.mnova` files (verified via size/mtime before & after) and **zero calls** to `spec.process(...)`, peak re-picking, re-integration, or re-referencing.
- **Automated standard check** (`nmr_audit.json`) inspects and flags:
  - Residual solvent / TMS calibration offset (`¹H ±0.012 ppm` / TMS `±0.005 ppm`; `¹³C ±0.08 ppm` / TMS `±0.025 ppm`) across 8 common solvents (`CDCl₃`, `CD₃OD`, `DMSO-d₆`, `Acetone-d₆`, `CD₃CN`, `D₂O`, `C₆D₆`, `Pyridine-d₅`).
  - Saved 1D peaks, ¹H integrals & integral sum, ¹³C SNR & baseline drift (`> 0.40σ` warning), grey `Impurity`/`Artifact`/`CS_Ref` ticks.
  - Presence of `BB+DEPT` stacked pages (supports both **2-item pages** and single **`specCount > 1`** stacked objects!), duplicate pages, and 1D vs 2D frequency differences.
  - Optional HRMS polarity / ion formula / adduct / ppm consistency warnings.
- **In-memory publication-clean visual adjustments**:
  - Raw top-left titles hidden on 1D & 2D; 1D Y-axis ticks hidden (2D F1 vertical ppm axis retained).
  - Peak decimals standardized (`¹H = 2`, `¹³C = 1`); multiplet J-box clutter hidden via display flags without deleting multiplet data; grey non-compound ticks hidden visually (`--keep-impurities` to show).
  - Smart symmetric horizontal zoom (`1H`: `-0.3` to `max(8.5, ceil((max+0.7)*2)/2)+0.25`; `13C`: `-5` to `min(230, max(150, ceil((max+12)/10)*10))+5`; 2D F2/F1 synchronized to 1D ranges).
  - Vertical zoom prevents solvent peaks from squashing sample signals (`13C` non-solvent peak at `~68%` height; dilute `1H` compound signals at `~70%` height; stacked `BB+DEPT` keeps both traces legible and horizontally aligned).
  - Contour normalization for overly thick/crushed 2D contours (`lineWidth > 1.0 → 0.65`, `scaling < 1.15 → 1.38`).
  - Exported via vector PDF → PyMuPDF whitespace-trimmed PNG (`300 dpi` default for `thesis_zh`, `240 dpi` for `jmc_en`).
