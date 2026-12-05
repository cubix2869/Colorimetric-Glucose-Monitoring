# Audit of the original 2026 methodology

Scope: `Color Data [FINAL].xlsx`, `Glucose_Predictor_AI[FINAL].ipynb` and `Formal Report.docx`
(Hasan & Song, March 2026). The originals are kept locally in `data/original/` (gitignored; SHA-256
hashes in `data/original/README.md`). Every finding below is reproducible with
`make data` (writes `data/processed/audit_original.json`) and `make train`.

Data category of everything in this document: **original_experimental** unless stated.

## 1. What the experiment actually did

- 132 rows, one per photographed GOx dipstick in aqueous dextrose, 62.5–3500 mg/dL.
- For each strip the authors averaged the pad RGB, stored it as text (`"R, G, B"`), as HEX, and as
  CIELAB (L\*, a\*, b\*).
- A random forest (`n_estimators=50, max_depth=5, random_state=41`) was trained on L\*a\*b\* with an
  80/20 split (`train_test_split(..., random_state=42)`).

## 2. Reproduction

| Quantity | Original claim | Reproduced | Note |
|---|---|---|---|
| Test MSE (notebook) | 14419.42 | 14419.42 | exact |
| Test R² (notebook) | 0.985 | 0.9854 | exact |
| Train / test size | 106 / 26 (report) | 105 / 27 | sklearn rounds test size up |
| Average R² (report) | 0.948 | 0.942 ± 0.023 over 100 random splits | protocol not fully specified in the report; close |

Reproduction code: `ml/training/baseline.py`. Using L\*a\*b\* recomputed from RGB instead of the
stored values gives R² 0.9855 (no material difference).

## 3. Findings

| # | Severity | Finding | Consequence |
|---|---|---|---|
| A1 | warning | Embedded spreadsheet images are flat single-colour swatches (pixel std = 0), generated from the averaged RGB. They are **not** photos. | No raw images exist to re-measure, re-segment or re-calibrate. All colour work is limited to the stored average RGB. |
| A2 | warning | Row 60 (875 mg/dL) displays the same swatch file as row 57 (833.33 mg/dL). | Copy/paste error in the workbook; numeric values for row 60 are used, the swatch is ignored. |
| A3 | warning | Row 77 stores b\* = 22.999 = −a\*; recomputed b\* = 21.957 (ΔE00 0.54). | Likely transcription error; models use recomputed L\*a\*b\* from RGB as a cross-check. |
| A4 | info | Stray formula `=H3` in cell R3C9. | Harmless; flagged. |
| A5 | warning | L\*a\*b\* was computed with plain sRGB→XYZ (D65) via `colorspacious`, not with a camera-specific matrix. | The report's claim of camera-calibrated colour is not supported; values are display-referred sRGB. |
| A6 | warning | 19 concentrations are repeated across 43 rows; rows are sorted by concentration with no strip id, batch, stock solution or timestamp. | A random split puts replicates of the same concentration on both sides, inflating R². Batch-level validation is impossible. |
| A7 | warning | Only 2 strips are below 100 mg/dL; none below 62.5 mg/dL. | Nothing can be said about tear (≈1–3 mg/dL) or sweat (≈0.4–2 mg/dL) glucose from this data. |
| A8 | report | "Lightness difference is constant regardless of lighting" | Not supported: the physically based simulation (`ml/calibration/simulate_lighting.py`) shows uncorrected strip colour shifting by ΔE00 2–5 across common illuminants. |
| A9 | report | Seed description: the report names 41 as the split seed. | The notebook uses 42 for the split and 41 for the forest. |
| A10 | report | Sweat-to-blood ratio attributed to a non-peer-reviewed source. | Kept only as a labelled historical equation (`BG ≈ 56·SG`). |
| A11 | report | Tear equation `BG ≈ 26.67·TG + 43.33` | Kept as a labelled historical equation. Published data (Aihara 2021, Chao 2022) show between-person variation too large for a single equation; see `biofluid_research.md`. |

## 4. Honest performance

Random-split R² answers "how well does the model interpolate between replicates it has nearly seen?".
The honest question is "how well does it predict a concentration it has never seen?". Grouped-by-
concentration cross-validation (`ml/training/compare.py`) holds out whole concentrations:

- Original RF settings, grouped CV: R² 0.944, MAE 151 mg/dL, **MARD 12.2 %**.
- Best model (tuned Extra Trees, log target): MARD 11.2 %. All reasonable non-linear models land
  between 11 % and 13 %, which says the remaining error is mostly measurement noise in the strips and
  photos, not model choice.
- Low-concentration band (0–250 mg/dL) is the worst: MARD ≈ 15–21 % depending on model.
- Extrapolation fails: training ≥ 250 mg/dL and testing below gives MARD > 50 % for most models.

## 5. What was kept, what was changed

Kept: the strip chemistry, the CIELAB representation, the RF baseline (registered as
`gox-v1-rf-original` for comparison), and the historical equations (labelled historical).

Changed: validation protocol (grouped CV), log-concentration target, calibrated uncertainty
(conformal intervals), applicability-domain checks, colour correction with a reference card, and a hard
separation between solution concentration (Stage A) and any blood estimate (Stage B, research only).
