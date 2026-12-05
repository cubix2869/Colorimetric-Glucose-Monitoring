# Stage B: biofluid glucose → blood glucose (research only)

> **Research only.** Nothing in this document or in `ml/biofluid_models/` is a blood glucose
> measurement. It is not for diagnosis, insulin dosing or any treatment decision. Blood estimation is
> disabled in the ordinary scanning workflow; the API route `/api/research/biofluid` requires an
> explicit `research_acknowledged=true` flag and every response carries `clinical_use: false`.

## 1. Two stages, never merged

| Stage | Question | Status |
|---|---|---|
| A | What is the glucose concentration of the sample on the strip? | Implemented, calibrated for aqueous dextrose 62.5–3500 mg/dL (`gox-v1-*` models). |
| B | Given a biofluid concentration, what is the person's blood glucose? | Research engine and simulation only. No validated model exists, here or (as far as we found) in the open literature. |

## 2. Historical equations (kept exactly, labelled historical)

| Name | Equation | Origin |
|---|---|---|
| `tear_linear_2026` | BG ≈ 26.67 · TG + 43.33 (mg/dL) | Original report; fit to points read from the Chao et al. figure |
| `sweat_ratio_2026` | BG ≈ 56 · SG | Original report; ratio from lecture notes (not peer reviewed) |

They are available through `ml.biofluid_models.research.historical_estimate()` with
`historical: true` in the output. They are **not** used by the scanner.

## 3. What published data says

Values from `docs/research/literature.json`; only papers whose full text we read are used numerically.

- **Chao et al. 2022** (20 healthy adults, OGTT, lab assay). Group means: tear 1.3 → 3.0 → 1.6 mg/dL
  while blood went 93 → 123 → 80 mg/dL. The blood/tear ratio moved from **72 to 41 to 50** within a
  single 3-hour test. Spearman ρ ≈ 0.57. A fixed ratio or line cannot follow that.
- **Aihara et al. 2021** (20 men with type 2 diabetes + 10 without, HPLC, random-intercept model).
  In T2D: log10(TG) = −1.289 + 0.041 · PG (mmol/L), between-person intercept variance 0.065 (log10).
  No significant association in the non-diabetic men. Inverting this model and propagating only the
  between-person intercept spread (so the result is a *lower bound* on uncertainty) gives:

  | Tear glucose (mg/dL) | Population estimate | 95 % interval (lower bound on width) |
  |---|---|---|
  | 1.0 | 15 mg/dL | 0–234 mg/dL |
  | 1.3 | 65 mg/dL | 0–284 mg/dL |
  | 2.0 | 147 mg/dL | 0–366 mg/dL |
  | 3.0 | 224 mg/dL | 5–444 mg/dL |

  Below ≈ 0.93 mg/dL the inverted line gives negative blood glucose, so the engine returns no point
  estimate there (`in_model_support: false`). The tear unit (mmol/L) is inferred, not stated in the
  text we could access; see the note in `research.py`.
- **Kim et al. 2024, Nat Commun** (wireless electrochemical lens; animals and 10 + 10 humans). After
  aligning a 7–14 min lag, per-person correlation was high (r > 0.9), but the personalised models were
  fitted in-sample and no automated TG→BG algorithm or MARD was reported.
- **Nyein et al. 2019** (sweat, 48 people fasting). Sweat vs blood Pearson r = 0.30 overall, 0.42 in
  people with diabetes, not significant in healthy people.
- **Vaquer et al. 2021** (sweat, TMB colorimetric, 9 people). R² 0.80 vs blood only after correcting
  for sweat volume.
- **Verily / Alcon (2018, news source).** The smart-lens programme stopped, citing "insufficient
  consistency in our measurements of the correlation between tear glucose and blood glucose
  concentrations."

## 4. Strategy simulation (synthetic_simulation)

`simulate_cohort()` generates 40 synthetic people × 3 days, 5-min sampling, with a person-specific
blood/tear log-ratio (between-person SD 0.255 log10, within-person SD 0.08), a 7–15 min lag and 5 %
sensor CV. These parameters are assumptions chosen to be of the same order as the studies above;
they are not fitted to any raw dataset because none is openly available.

| Conversion strategy | Median MARD | 90th-percentile MARD |
|---|---|---|
| Population ratio | 40 % | 117 % |
| Historical tear equation | 28 % | 52 % |
| Individual 2-point calibration | 19 % | 44 % |
| Individual 2-point + lag model | 20 % | 45 % |

Reading: even with individual calibration, the simulated error is far above what home glucose meters
must meet (ISO 15197: 95 % within ±15 mg/dL or ±15 %). The ranking (individual > population) is
robust to the assumptions; the exact numbers are not.

**Which error source dominates?** `sensitivity_analysis()` switches error sources off one at a time
(median MARD, synthetic):

| Scenario | Population ratio | Historical eq. | Individual 2-pt | 2-pt + lag |
|---|---|---|---|---|
| Default assumptions | 40 % | 28 % | 19 % | 20 % |
| Half day-to-day ratio drift (SD 0.04) | 37 % | 30 % | 11 % | 10 % |
| No day-to-day ratio drift | 35 % | 30 % | 6.6 % | 3.6 % |
| No drift, no sensor noise | 35 % | 30 % | 2.8 % | 0.6 % |

Day-to-day drift of each person's tear/blood ratio (assumed SD 0.08 log10, about ±20 %) dominates
individually calibrated error; lag correction only pays off once that drift is small. Whether real
drift is that large is unknown, because no openly available raw data measures it. This makes
day-to-day ratio stability the single most important quantity for any future paired study to measure.

## 5. What would make Stage B scientifically testable

1. A paired dataset: simultaneous tear (or sweat) and reference blood glucose, ≥ 20 people, multiple
   glucose excursions, standardised collection, with ethics approval. None was found openly licensed
   (see `datasets.md`).
2. A biofluid sensor that actually reaches 0.01–0.5 mM (see `low_concentration_feasibility.md`).
3. Pre-registered analysis: per-person calibration, lag estimation on held-out days, Parkes/consensus
   error grid and MARD reported on data not used for fitting.
