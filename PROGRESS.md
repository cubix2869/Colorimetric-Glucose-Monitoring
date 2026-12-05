# Progress and morning handover (2026-12-05)

**Open questions for Andrew:** none blocking. Three things are worth checking:
1. I built a responsive, installable web app instead of a native Expo app (reasons in
   `RESEARCH_LOG.md`). Say if you want a native build.
2. Everything is on `main` of `cubix2869/Colorimetric-Glucose-Monitoring` (fast-forward, no force-push).
3. The Castelblanco data is analysed (E12). To go further it needs replicate photos per level under
   varied lighting; see `docs/research/next_experiment_protocol.md`.

## Bug sweep (2026-12-05 evening)

A scripted browser walk of every screen (desktop and phone), a probe of every API endpoint with bad
inputs, and a grid of extreme colours through all four models. 9 bugs fixed, listed under "Fixed" in
`BUGS.md`. The worst: damaged saved data crashed the whole app, and a label mistake meant tapping
"Text size" switched large text off. No model or data changes; accuracy numbers are unchanged.

## Sixth round (2026-12-05 afternoon)

- **Repository moved** to `cubix2869/Colorimetric-Glucose-Monitoring` (public). All commits are authored
  and committed by `cubix2869`; `main` and `feature/blood-sweat-tears-v2` point at the same history.
- **External low-concentration data (E12).** Andrew downloaded the Castelblanco et al. glucose patch
  data (CC BY 4.0). With the platform's CIELAB pipeline: ΔE00 18.7 from blank at 3.9 mg/dL, 7–14 ΔE00 per
  doubling (2–4× the original strips), held-out levels recovered to ≈ 2 mg/dL, and the GOx model refuses
  all 18 pads. Only 6 photos (one per level), so this is a feasibility signal, not a detection limit.
  New "External data" tab in the Research Lab; `make external` reruns it (raw data stays gitignored).

## Finished

- **Reproduction and audit.** The notebook result reproduces exactly (R² 0.9854, MSE 14419.42). Found
  copy errors in the workbook (row 60 swatch, row 77 b\*), confirmed the images are flat swatches rather
  than photos, and found that LAB came from plain sRGB, not a camera matrix.
  → `docs/research/original_methodology_audit.md`
- **Honest accuracy.** Tested on concentrations the model never saw, error is MARD ≈ 12 % (≈ 13 %
  below 250 mg/dL with the default gp-trend model; the old GP had ≈ 21 %). 18 models land within 11–16 %, so the data limits accuracy, not the model.
  → `EXPERIMENTS.md`, `MODEL_CARD.md`
- **Colour engine, calibration card and scanner.** These include quality gates and refusal reasons,
  validated on synthetic scenes.
- **Model registry.** Three models, each with 80/90/95 % intervals (coverage checked at 0.90–0.91),
  out-of-domain refusal, ONNX export and in-browser inference that matches Python.
- **Feasibility.** Tear and sweat glucose are 30–150× below the strips' range, and the data has no
  blanks. The original strips cannot measure biofluids.
  → `docs/research/low_concentration_feasibility.md`
- **Biofluid research engine (Stage B, research only).** Includes the historical equations, the
  published models and a cohort simulation. → `docs/research/biofluid_research.md`
- **FastAPI backend.** Consent-gated photo analysis, local history, research routes and a telemetry
  WebSocket.
- **Web app.** Scan, results, history, trends, devices with a simulated lens and 3D digital twin,
  Research Lab (8 tabs) and settings. Works on desktop and mobile.
- **Docs.** Contact-lens concept and FMEA, regulatory and privacy notes, dataset search, literature
  database (15 entries with verification levels).
- **CI.** Ruff, pytest, tsc, vitest, build and Playwright.

## Added in the second half of the night

- **Scanner robustness benchmark** (`make bench`): 200 random synthetic scenes found 4 failure modes,
  all now fixed:
  - a finger over a corner corrupted the lighting correction;
  - a colour-cast false alarm;
  - a blur check that depended on image resolution (it now measures blur in mm);
  - partial glare going undetected.

  Now 100% of good scenes are accepted, with pad ΔE00 median 0.37 and max 1.31, and 100% of bad
  scenes are refused.
- **Covered or damaged card patches** are detected and excluded, so calibration uses the rest.
- **Biofluid lag question answered:** day-to-day drift in each person's tear/blood ratio dominates
  the error. Lag correction cuts error from 6.6% to 3.6% only when that drift is removed. This
  makes ratio stability the key quantity for any future study.
- **Dataset ingestion CLI** (`python -m ml.preprocessing.ingest_external`): records provenance,
  audits the data, and scores the existing models on new data without refitting.
- **Security fix:** a crafted model id could reach the pickle loader. Ids are now allow-listed.
  Payload limits were also added. See `SECURITY.md`.
- **Accessibility:** WCAG AA contrast and ARIA fixes; automated axe checks pass in light and dark
  themes.
- **Literature:** 3 more entries (18 total), including a published phone-dipstick detection limit
  of ≈ 2 mg/dL that makes the blank-strip experiment more worthwhile.

## Third round

- **Interval check by concentration band:** the default model's 90 % intervals held for only 75 % of
  strips below 250 mg/dL (16 strips) and 97 % above 2000. Model cards now store per-band coverage,
  and predictions in an under-covered band show a warning (server and browser). A binned conformal
  method was tried and did not help. More low-concentration strips are the fix. (EXPERIMENTS E10)
- **Next-experiment protocol:** `docs/research/next_experiment_protocol.md` covers solutions, blanks,
  photo procedure, a CSV template and an analysis plan fixed in advance.
- **Telemetry robustness:**
  - A device restart (sequence counter reset) is no longer rejected as thousands of duplicates.
  - Memory is bounded.
  - A pending reconnect no longer fires after you press Disconnect.
- **Every chart has a "Data table" toggle** for screen readers and number-checking.
- **The mobile Devices screen** no longer squeezes its controls into a narrow column.
- **Measured card profiles:** `python -m vision.detection.card_profile readings.csv --card-id …` turns
  instrument L\*a\*b\* readings of your printed card into a profile. Set `BST_CARD_PROFILE` to use it
  and the "card unmeasured" warning goes away.
- **Scan fallback:** if calibrated analysis is unavailable (API not running), a camera capture can be
  analysed on the device in one tap, clearly marked uncalibrated. The full upload → result flow is
  now covered by end-to-end tests with synthetic photos.
- **Offline:** add the web app to a phone's home screen and it keeps working without a connection
  after the first visit. Research data is cached; photos and history never go through the cache.

## Fifth round: a better default model

A linear trend in log concentration plus a Gaussian process on the residuals (`gox-v1-gp-trend`)
beats the previous default everywhere that matters (EXPERIMENTS E11):
- MARD 11.7 % (was 12.7 %).
- Below 250 mg/dL: 13.4 % (was 20.9 %).
- Extrapolating to concentrations below the training range: 22 % (was 57 %).
- 90 % intervals now hold in every band (0.91–0.95; the old model had 0.75 at the low end).

It is the new default in the registry, the API and the web app. It was chosen on the same validation
data, so confirm it on the next batch of strips.

## Test status (all green)

- pytest: 123 passed with the original files present (a clean checkout skips the data-dependent ones).
- vitest: 16 passed (some skip without generated data).
- Playwright: 41 passed (desktop and mobile, including 24 axe accessibility checks).
- ruff: clean.

## Broken / not done

See `BUGS.md`. The main gaps:
- All scanner validation is synthetic, because no real photos exist.
- The printed card's colours are unmeasured.
- No external raw dataset could be found.

## Where to start

1. `make setup`, copy the three original files into `data/original/`, then `make train && make api` and
   `make web`. Open http://127.0.0.1:5173 → Research Lab.
2. Read `docs/research/original_methodology_audit.md` and `low_concentration_feasibility.md`.
3. Next real experiment: photograph new strips with the printed card, including blanks and low
   standards (`ROADMAP.md`).
