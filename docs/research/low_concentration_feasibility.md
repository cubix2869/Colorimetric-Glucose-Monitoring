# Can this colorimetric method measure tear or sweat glucose?

Short answer: **not with the original strips.** The concentrations in tears and sweat are 30–150×
below the lowest strip in the dataset, and the dataset contains no blank or sub-62.5 mg/dL strips from
which a detection limit could be estimated. A different, more sensitive chemistry is required.

## 1. The concentration gap

| Fluid | Typical glucose | Source (verification level in `literature.json`) |
|---|---|---|
| Original strips, lowest calibrated | 62.5 mg/dL | original_experimental |
| Tears, healthy adults, fasting → 1.5 h after 75 g OGTT | 1.3 ± 0.3 → 3.0 ± 0.3 mg/dL | Chao et al. 2022 (read_full_text) |
| Tears, human, wireless lens study | ≈ 0.33–0.62 mM (6–11 mg/dL) | Kim et al. 2024, Nat Commun (read_full_text) |
| Sweat, fasting population study | ≈ 20–122 µM (0.36–2.2 mg/dL) | Nyein et al. 2019 (read_full_text) |
| Blood, normal fasting | ≈ 70–100 mg/dL | general clinical reference |

Tear values differ several-fold between studies because collection method (capillary vs Schirmer
strip, reflex tearing) changes the measured concentration. That variability is itself a measurement
problem the device has to solve.

## 2. What the original data says about the low end

Computed from the 19 strips ≤ 300 mg/dL (`original_experimental`):

- Colour slope near the bottom of the range: about −10 L\*, −10 a\*, −9 b\* units per decade of
  concentration, i.e. **≈ 3.6 ΔE00 per doubling** of concentration near 62.5 mg/dL.
- Replicate noise: strips at the same nominal concentration differ from their group mean by
  **median ΔE00 1.3, 90th percentile 4.3** (43 replicate strips).
- So near 62.5 mg/dL the method can just about tell a factor of ~2 in concentration apart. This
  matches the measured 0–250 mg/dL band error (MARD 15–21 %).
- There are only 2 strips below 100 mg/dL and **no blank (0 mg/dL) strips**. A limit of detection
  needs blank replicates (LOD ≈ mean_blank + 3·SD_blank, mapped through the calibration curve), so no
  LOD can be stated. Any claim of sensitivity below 62.5 mg/dL would be extrapolation, which the
  grouped validation shows fails badly (MARD > 50 % for most models when trained ≥ 250 mg/dL and
  tested below).

A published smartphone study of a commercial GOx/peroxidase urine dipstick (Pohanka & Zakova 2024,
`read_summary`) reports an R-channel detection limit of 0.11 mmol/L (≈ 2 mg/dL) by a signal-to-noise
rule. If similar sensitivity held for the original strips, they might read well below 62.5 mg/dL, though
still not reliably at 1–3 mg/dL. Only blank and low-standard measurements can settle this.

Conclusion: even with perfect colour calibration, the strips are designed for the urine/high range and
the dataset cannot support physiological tear or sweat concentrations.

## 2b. External check: a more sensitive chemistry (EXPERIMENTS E12)

The open Castelblanco et al. glucose patch data (CC BY 4.0, a different silk-ink chemistry) covers
0–62.5 mg/dL. Measured with this platform's CIELAB pipeline: ΔE00 from blank is already 18.7 at
3.9 mg/dL, every doubling adds 7–14 ΔE00 (about 2–4× the original strips' slope), and a held-out
level is recovered to about 2 mg/dL. Only 6 photos exist (one per level), so this is a feasibility
signal, not a validated detection limit. It still does not reach sweat (0.4–2.2 mg/dL) or fasting
tears (1–3 mg/dL) with any demonstrated reliability.

## 3. What would be needed

| Requirement | Why | Evidence that it is achievable |
|---|---|---|
| Chemistry with LOD ≤ 0.05 mM (0.9 mg/dL) | Cover the low end of sweat and tears | GOx/HRP + TMB colorimetric patch, LOD 0.01 mM, linear 0.01–0.15 mM (Vaquer 2021, sweat). Electrochemical lens sensor, LOD 0.02 mM (Kim 2024). Silk-ink paper patch quantified 3.9–62.5 mg/dL in sweat/saliva with an open CC BY image dataset (Castelblanco 2025 preprint). |
| Blank and low-level replicates (≥ 10 each) | Estimate LOD/LOQ properly | Standard analytical practice (e.g. CLSI EP17 approach) |
| Sample-volume or sweat-rate correction | Concentration depends on secretion rate | Vaquer 2021 needed volume correction to reach R² 0.80 vs blood |
| Matrix studies (proteins, salts, pH, lactate, ascorbate) | Tears and sweat are not water | Vaquer 2021 reports slope CV 4.2 % across pH 5–7 |
| Colour-calibrated imaging | Low-end signal (≈ 1–4 ΔE) is the same size as uncorrected lighting error (ΔE00 2–5, see lighting simulation) | Card + affine CCM reduces mean strip ΔE00 to 0.7–1.5 in simulation (`synthetic_simulation`) |

Note: TMB develops colourless → blue, a different colour path from the original yellow → green GOx
strips. Models trained on the original data **do not transfer**; the sensor profile
`tmb-sweat-patch-research` is registered with status `no_calibration_data` for this reason.

## 4. Recommended experiments (lowest cost first)

1. Re-run the original strips with blanks and 0, 10, 25, 50, 62.5 mg/dL standards (10 replicates each,
   new photos with the printed calibration card, raw image files kept). This gives a real LOD for the
   existing chemistry and confirms whether anything below 62.5 is visible.
2. Build a TMB/HRP paper assay; calibrate 0.005–0.5 mM in artificial sweat/tear buffer.
3. Only then consider biofluid samples, under appropriate ethics oversight. Do not place any reagent
   or experimental lens on the eye.
