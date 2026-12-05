# Experiments

Each entry: question, setup, result, decision. Seeds are fixed; rerun with `make train`.

## E1. Reproduce the original baseline (2026-12-05)
- Setup: notebook code path, stored L\*a\*b\*, split seed 42, RF seed 41.
- Result: R² 0.9854, MSE 14419.42, 105/27 split. Report-average protocol: 0.942 ± 0.023 (report 0.948).
- Decision: baseline confirmed; kept as `gox-v1-rf-original`.

## E2. Random vs grouped validation
- Question: does random splitting inflate accuracy, given 19 repeated concentrations?
- Result: for most models, random K-fold and grouped CV are close (e.g. original RF MARD 12.3 % vs
  12.2 %), but the notebook's single random split (R² 0.985) is far above the grouped-CV R² (0.944).
  The single-split number was optimistic mostly because of which strips landed in the test set.
- Decision: grouped CV is the reported metric; single-split R² is never quoted as accuracy.

## E3. Model comparison (18 candidates)
- Setup: `ml/training/compare.py`; feature sets lab / lab_lch / chromaticity / full / hue_only; raw
  vs log target; nested grid search where tuned; 5 repeats.
- Result (grouped MARD): Extra Trees 11.2 %, GBR 11.5 %, GP 11.7 %, RF tuned 11.8 %, RF original 12.2 %,
  XGBoost 12.8 %, KNN 13.5 %, LightGBM 13.7 %, isotonic on hue 13.9 %, 4PL on hue 14.3 %, linear on raw
  target 73 %.
- Decision: model choice matters little among non-linear models; the data is the bottleneck. Log
  target is essential. Hue alone carries most of the signal (4PL/isotonic within 2–3 points).

## E4. Extrapolation
- Train < 2000 → test ≥ 2000: GP 20 %, trees ≈ 30 %. Train ≥ 250 → test < 250: GP 57 %, trees ≈ 125 %,
  linear on log target 21 %.
- Decision: never extrapolate; enforce range and domain refusals. Simple monotone models extrapolate
  better at the low end, worth revisiting when low-concentration data exists.

## E5. Conformal intervals
- Result: 90 % coverage 0.90 (GP), 0.91 (ET, RF) on outer folds; GP median interval width ≈ 53 % of
  the estimate.
- Decision: ship 80/90/95 % levels, default 90 %.

## E6. Lighting simulation (synthetic_simulation)
- Setup: ColorChecker spectra + Nikon 5100 sensitivities + 6 illuminants; strip colours spectrally
  upsampled (Mallett & Yuksel 2019, check ΔE00 0.09); 5 noise draws.
- Result: mean strip ΔE00 uncorrected 2.1–4.9, white balance 0.8–2.6, affine CCM 0.70–1.51.
- Decision: affine 3×4 CCM is the default correction; polynomial methods overfit with 12 patches.

## E7. Synthetic scanner tests
- Card calibration recovers pad colour to ΔE00 < 0.6 under colour casts; flat-field correction reduces
  shading error from 1.52 to 0.57.

## E8. Biofluid conversion strategies (synthetic_simulation)
- Median MARD: population ratio 40 %, historical tear equation 28 %, individual 2-point 19 %, 2-point +
  lag 20 %. See `docs/research/biofluid_research.md`.
- Decision: Stage B stays research-only.

## E9. Scanner robustness benchmark (synthetic_simulation)
- Setup: `python -m vision.benchmark.scanner` (or `make bench`); 200 randomised rendered scenes
  (colour cast, exposure 0.55–1.25, rotation incl. upside-down, tilt, card 40–80 % of frame width,
  blur, noise, shading, JPEG 60–95) plus 10 each of blurred, glare, no-strip and very dark scenes.
  Random yellow→green pad colours, not taken from the original data.
- First run exposed four failure modes: (1) a finger over a card corner corrupted the flat-field
  and clipped the white patch; (2) colour casts made blank paper look "non-neutral" and triggered
  false `card_obscured`; (3) the Laplacian blur gate rejected small cards with harmless 0.2 mm blur;
  (4) glare washing out most of the pad left a coloured sliver that was measured (1 of 10 glare
  scenes accepted).
- Fixes: robust flat-field (flatness + chromaticity consensus + iterative plane refit); covered and
  outlier patch exclusion (flatness test, then one leave-one-out outlier refit); physical blur gate
  from the 10–90 % width of the ArUco marker edges in mm; glare check on the target square when the
  detected pad is small; `too_far` warning below 6 px/mm.
- Result after fixes: 100 % of good scenes accepted and calibrated; pad ΔE00 median 0.37, p90 0.73,
  max 1.31; 100 % refusal of blurred, glare, no-strip and dark scenes.
- Caveat: rendered scenes, not photos. Real phone processing (tone curves, local contrast,
  denoising) is not modelled.

## E10. Do the 90 % intervals hold in every concentration band?
- Setup: `python -m ml.evaluation.conditional_coverage`; outer grouped 5-fold × 3, coverage per
  true-concentration band; also tried Mondrian (binned-by-prediction) conformal.
- Result (90 % level): GP 0.75 / 0.91 / 0.88 / 0.97 for 0–250 / 250–1000 / 1000–2000 / ≥ 2000 mg/dL;
  Extra Trees 0.88 / 0.95 / 0.90 / 0.90; RF-original 0.90 / 0.93 / 0.84 / 0.93. Marginal coverage is
  0.90–0.91 for all three. The GP's σ is nearly constant in log space, so its intervals do not widen
  where it is least accurate.
- Mondrian conformal did not fix the GP's low band (still 0.75, intervals 55 → 87 % wide) and made
  Extra Trees' low-band intervals ≈ 200 % wide. The low band holds only 16 strips and its lowest
  concentrations must be extrapolated in grouped CV, so no calibration method can be checked
  reliably there.
- Decision: keep global conformal and the GP default (0.75 vs 0.88 on 16 strips is a two-strip
  difference); store per-band coverage on every model card; predictions in a band with coverage
  more than 5 points below nominal carry a warning (Python and browser). The real fix is more
  low-concentration strips (`docs/research/next_experiment_protocol.md`).

## E11. Linear trend + GP residuals (`gp-trend`) — new default
- Motivation (from E4, before testing): the plain GP reverts to the mean far from data, so it
  extrapolates badly at the low end, while a linear model on log concentration extrapolated best there.
  Hypothesis: a linear trend in log10 concentration with a GP on the residuals keeps the GP's local
  accuracy and the trend's graceful extrapolation.
- Result (outer grouped CV × 3, same protocol as the registered models):

  | Model | MARD | 0–250 MARD | 90 % coverage (0–250 / 250–1000 / 1000–2000 / ≥ 2000) | Extrapolate low / high |
  |---|---|---|---|---|
  | GP | 12.7 % | 20.9 % | 0.75 / 0.91 / 0.88 / 0.97 | 57 % / 20 % |
  | **GP + trend** | **11.7 %** | **13.4 %** | **0.94 / 0.91 / 0.95 / 0.94** | **22 % / 16 %** |
  | Extra Trees | 12.9 % | 19.7 % | 0.88 / 0.95 / 0.90 / 0.90 | 144 % / 37 % |
  | RF original | 12.4 % | 17.6 % | 0.90 / 0.93 / 0.84 / 0.93 | 129 % / 29 % |

  Median 90 % interval width unchanged (52 % vs 53 %); overall coverage 0.93 (slightly conservative).
- Decision: `gox-v1-gp-trend` becomes the default model (registry, sensor profile, web app). The plain
  GP stays registered for comparison.
- Caveat: this model was chosen after looking at the same cross-validation results, so its numbers
  carry some selection optimism. The improvement at the low end and in extrapolation is large and
  follows from a hypothesis stated in advance, but it should be confirmed on new strips
  (`docs/research/next_experiment_protocol.md`).

## E12. External low-concentration data: Castelblanco et al. glucose patch (category `external`)
- Data: Zenodo 10.5281/zenodo.18660325 (CC BY 4.0), downloaded by hand by Andrew on 2026-12-05;
  MD5 of both zips matches the Zenodo listing. Glucose reference set: 6 levels (0, 3.9, 7.8, 15.6,
  31.3, 62.5 mg/dL), **one smartphone photo per level, 3 glucose pads per photo (18 pads)**, a
  different chemistry (silk-ink paper patch, pale yellow → red) from the original GOx dipsticks.
  Raw files stay in `data/external/raw/castelblanco2026/` (gitignored). The pixel pickle is read with
  a numpy-only restricted unpickler. Run: `make external`.
- Questions fixed before looking at results: (1) is there a measurable colour change below 62.5 mg/dL,
  (2) how well does a colour-only curve recover a held-out level (leave-one-concentration-out, curve
  `feature = α + β·log10(c + 1)`), (3) does our GOx model refuse this chemistry, (4) does white
  balancing on the patch's printed white dots help.
- Results:

  | | Value |
  |---|---|
  | ΔE00 from blank at 3.9 / 7.8 / 15.6 / 31.3 / 62.5 mg/dL | 18.7 / 32.2 / 42.9 / 50.1 / 58.1 |
  | ΔE00 per doubling (3.9 → 62.5 mg/dL) | 7–14, vs ≈ 3.6 for the original strips near 62.5 mg/dL |
  | Within-pad pixel spread (median ΔE00 from pad median) | 2.5–3.9 |
  | Spearman with concentration: ΔE-from-blank / a\* / L\* / G | 0.99 / 0.98 / −0.96 / −0.99 |
  | LOCO error, interior levels (3.9–31.3 mg/dL): ΔE-from-blank / L\* / G | 2.3 / 2.2 / 1.5 mg/dL MAE |
  | Rough LOD (3.3·SD of 3 blank pads / low-range slope), ΔE-from-blank | ≈ 0.3 mg/dL (optimistic, see caveats) |
  | Our `gox-v1-gp-trend` model on these colours (negative control) | 18 / 18 refused as out of domain |
  | Authors' own models, recomputed from their published predictions | baseline 5.0, U-Net+MLP 1.9 / 2.0 / 2.2 mg/dL MAE (0 / 10 / 20 % noise) |

- White balancing on the printed white dots made LOCO **worse** (ΔE-from-blank 2.3 → 3.3 mg/dL) and the
  62.5 mg/dL photo's white dots are clipped at 255, so that level cannot be balanced at all. The
  uncorrected values are reported as the main result; balancing stays in the code as a diagnostic.
- Interpretation: a sensitive chemistry gives large, monotonic colour changes across exactly the
  tear/sweat-adjacent range where the original strips have no data, and simple CIELAB features
  recover held-out levels to about 2 mg/dL. This supports the conclusion in
  `docs/research/low_concentration_feasibility.md` that the limit is the chemistry, not the colour
  pipeline.
- Caveats: one photo per level, so lighting and concentration are confounded and the blank SD is
  within-photo only (the LOD is a lower bound, not a detection limit). The authors' test rows appear
  to be crops of the same 6 photos used in training, which would make their MAE optimistic too. No
  model was trained on or applied across this chemistry beyond the refusal check. A real profile for
  it needs replicate photos per level under varied lighting.
