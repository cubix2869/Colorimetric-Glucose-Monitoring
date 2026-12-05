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

Goal: openly licensed raw data that could test or extend the models. Result: **one promising lead (different chemistry), nothing for the original strip type.**

| Need | Result |
|---|---|
| Raw photos or colour values of GOx dipsticks vs known glucose | None found with a licence permitting reuse. Smartphone colorimetry papers report summary metrics only. |
| Paired tear–blood glucose raw data | None found. Chao 2022, Aihara 2021 and Kim 2024 publish summary statistics or figures only. |
| Paired sweat–blood raw data | None found; Nyein 2019 data are in the article/supplement as figures and tables. |
| Zenodo records 3754651, 3966190 | Contain PDFs only, no data. |
| **Castelblanco et al. (Zenodo 10.5281/zenodo.18660325, CC BY 4.0)** | **Promising lead (found 2026-12-05).** Raw smartphone images and pixel colour distributions of a silk-ink paper patch for glucose 3.9–62.5 mg/dL, plus saliva/sweat pilot images. Different chemistry from the original strips, so it would be a new sensor profile. Zenodo is blocked from the build environment; download manually into `data/external/raw/castelblanco2026/` and ingest with the CLI below. |
| Pohanka & Zakova 2024; Flaucher et al. 2022 (urine dipsticks + phone) | Data only in the articles; no raw images. |
| GitHub `xcolman/glucose-sensing` | Unverified lead; repository could not be accessed from this environment. Check manually before relying on it. |

Apart from the Castelblanco lead (different chemistry, not yet inspected), this gap is the main limit on the project: every external comparison in the platform uses published
summary statistics, and the biofluid cohort is a simulation.

## Adding a dataset

Use the ingestion tool, which standardises columns, tags the data category, records provenance and
audits the data:

```bash
python -m ml.preprocessing.ingest_external my_strips.csv --name lot2-pixel7 \
    --category original_experimental --sensor-profile gox-dipstick-yellow-green-v1 \
    --unit mg/dL --source "Song 2027, second strip lot" --licence private --evaluate
```

- Input: one row per strip with a glucose column and one colour representation (`R,G,B`, `hex` or
  `L,a,b`); optional `sample_id`, `batch`, `device`. Include a `batch` column: without it grouped
  validation by batch is impossible (the main weakness of the 2026 data).
- Output (gitignored): `data/processed/datasets/<name>/strips.csv`, `provenance.json` (source, licence,
  URL, SHA-256 of the input), `audit.json` (rejected rows, duplicate colours, concentration coverage,
  blanks, hue-vs-concentration ordering, nearest-neighbour spacing) and, with `--evaluate`,
  `evaluation.json`: how the registered models for that sensor profile perform on the new data
  without refitting — the first real external validation.
- A different chemistry (e.g. TMB) must use its own sensor profile; models are never applied across
  profiles. Digitized values: record the figure and the estimated reading error in `--source`.
- Raw files go in `data/external/raw/<name>/` (gitignored) with a `SOURCE.md`.
