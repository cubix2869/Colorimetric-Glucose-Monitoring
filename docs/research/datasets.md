# Datasets

## Data categories

Every record in the platform carries one of five `data_category` values. They are never pooled
silently: training uses `original_experimental` only unless a model card says otherwise.

| Category | Meaning | Where |
|---|---|---|
| `original_experimental` | Measurements from the 2026 experiment (Hasan & Song) | `data/original/` (gitignored), `data/processed/` (gitignored) |
| `external` | Raw data from another group, used under its licence | `data/external/` (none yet) |
| `digitized` | Values read off published figures | `data/digitized/` (none yet) |
| `augmented` | Real data transformed (e.g. lighting re-rendering of real colours) | none yet |
| `synthetic_simulation` | Fully simulated (lighting simulation, telemetry, biofluid cohort, test images) | `data/synthetic/`, generated at runtime |

## Original dataset

132 GOx strip measurements, 62.5–3500 mg/dL, aqueous dextrose; average RGB, HEX and CIELAB per strip.
No raw photos (the workbook images are flat swatches), no batch or timestamp information. Audit:
`docs/research/original_methodology_audit.md`. Kept out of the public repository; hashes in
`data/original/README.md`.

## External data search (2026-12-05)

Goal: openly licensed raw data that could test or extend the models. Result: **nothing usable found.**

| Need | Result |
|---|---|
| Raw photos or colour values of GOx dipsticks vs known glucose | None found with a licence permitting reuse. Smartphone colorimetry papers report summary metrics only. |
| Paired tear–blood glucose raw data | None found. Chao 2022, Aihara 2021 and Kim 2024 publish summary statistics or figures only. |
| Paired sweat–blood raw data | None found; Nyein 2019 data are in the article/supplement as figures and tables. |
| Zenodo records 3754651, 3966190 | Contain PDFs only, no data. |
| GitHub `xcolman/glucose-sensing` | Unverified lead; repository could not be accessed from this environment. Check manually before relying on it. |

This gap is the main limit on the project: every external comparison in the platform uses published
summary statistics, and the biofluid cohort is a simulation.

## Adding a dataset

1. Put raw files in `data/external/raw/<name>/` (gitignored) with a `SOURCE.md`: citation, URL, licence,
   date retrieved, SHA-256.
2. Write a loader that outputs the standard columns (`sample_id, glucose_mgdl, R, G, B, L, a, b,
   data_category, sensor_profile, device`), and never mixes sensor chemistries in one profile.
3. Add an audit section and tests (`tests/`), then register a new sensor profile or model version;
   never overwrite an existing model card.
4. Digitized values: record the figure, the tool used and the estimated reading error.
