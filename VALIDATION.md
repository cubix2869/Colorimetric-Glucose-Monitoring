# Validation

What has been validated, how, and what has not. Numbers are from `make train` with seed 20261205
on the original 132-strip dataset unless stated.

## Stage A: test-solution concentration from strip colour

| Check | Method | Result |
|---|---|---|
| Baseline reproduction | Notebook split and RF settings | R² 0.9854, MSE 14419.42 (exact match) |
| Generalisation to unseen concentrations | Grouped-by-concentration 5-fold CV × 5 repeats, 18 candidate models | MARD 11.2–15.8 % for sensible models; original RF 12.2 % |
| Registered models | Outer grouped 5-fold × 3 | GP + trend (default) 11.7 %, GP 12.7 %, Extra Trees 12.9 %, RF-original 12.4 % MARD |
| Interval calibration | Cross-conformal (10 grouped folds), checked on outer folds | 90 % intervals cover 90–91 % |
| Conditional coverage | Per-band coverage of 90 % intervals, outer grouped CV | Default (GP + trend) 0.91–0.95 in every band; the plain GP under-covers below 250 mg/dL (0.75) and is flagged in predictions |
| Low range | Band metrics 0–250 mg/dL | MARD 13.4 % (default), 18–21 % other models; weakest region |
| Extrapolation | Train ≥ 250, test < 250 and train < 2000, test ≥ 2000 | Default 22 % / 16 % MARD; tree models 129–144 % on the low side. Range and applicability-domain refusal still enforced. |
| JS / Python parity | Same probes through both implementations | Agreement to 1e-6 in log10 space (`model.test.ts`) |

## Colour pipeline

| Check | Method | Result |
|---|---|---|
| CIEDE2000 implementation | Sharma 2005 test pairs (Python and TS) | Pass |
| sRGB/P3/LAB conversions | Round-trip and colorspacious cross-check | Pass (ΔE < 0.01) |
| Correction methods vs lighting | Physically based simulation (6 illuminants, Nikon 5100 sensitivities) | Affine CCM best: mean strip ΔE00 0.7–1.5 vs 2.1–4.9 uncorrected (`synthetic_simulation`) |
| Card detection and calibration | Synthetic rendered scenes with casts, tilt, blur, noise, shading, JPEG | Pad recovered to ΔE00 < 0.6 under colour casts; flat-field reduces shading error 1.52 → 0.57 |
| Randomised robustness benchmark | 200 rendered scenes + 40 deliberately bad scenes (`vision/benchmark/scanner.py`) | 100 % of good scenes accepted, pad ΔE00 median 0.37 / max 1.31; all bad scenes refused (`synthetic_simulation`) |
| Occlusion and damage | Finger over a corner, half-covered patch, wrong-colour sticker on a patch | Calibrated from remaining patches, pad ΔE00 < 1; flagged `card_partial` / `patch_obscured` / `patch_outlier` |
| Quality gates | Synthetic failure cases (blur, glare, missing strip, under/over-exposure, unrelated object, reaction window, corrupt/truncated/GIF files) | Each produces its reason code (`tests/test_vision.py`) |

## Not validated (and why)

- **Real photos.** No raw photos exist from the original experiment; all imaging tests are synthetic.
  First real-world validation step: photograph new strips with the printed card (see
  `docs/research/low_concentration_feasibility.md` §4).
- **Other strip brands, lots, phones.** One lot, one camera in the data. Models refuse colours outside
  their domain but cannot detect a different lot with similar colours.
- **Limit of detection.** No blank strips; LOD cannot be estimated.
- **Biofluids and blood.** No biofluid or blood measurements exist; Stage B is research simulation.
- **Hardware.** No lens or patch hardware exists; all telemetry is simulated.

## Running the checks

```bash
make test        # pytest (tests needing the original files skip if absent)
make web-test    # vitest unit + parity tests, then Playwright e2e (desktop + mobile)
```
