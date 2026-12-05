# Blood, Sweat & Tears 2.0

A research project -- *"Blood, Sweat & Tears: Non-Invasive
Biofluid Glucose Monitoring Using CIELAB Colorimetric Analysis"* .

> **Research prototype. Not a medical device.** It measures glucose in prepared test solutions on
> glucose oxidase (GOx) strips. It does not measure blood, tear or sweat glucose, and it gives no
> diagnosis or treatment guidance.

## What it does

- **Colour engine**: sRGB / Display P3 → CIELAB, CIEDE2000, and seven colour-correction methods fitted
  to a printable ArUco calibration card.
- **Scanner**: finds the card and strip in a photo or live camera frame, corrects lighting, checks
  blur, glare, exposure, uniformity and reaction timing, and refuses bad images with a reason.
- **Models**: 18 models compared with grouped cross-validation; four registered models with
  conformal prediction intervals, applicability-domain refusal, ONNX and portable JSON export, and
  in-browser inference.
- **Research Lab** (web): baseline reproduction, data audit, model comparison, 3D CIELAB view, dataset
  explorer, colour lab, lighting simulation, biofluid research engine, literature database.
- **Wearables (simulated)**: smart-lens telemetry simulator, device adapters and a 3D lens digital
  twin. No hardware exists.

Key results: the original model reproduces exactly (R² 0.985 on its split), but on concentrations it
has never seen the honest error is **MARD ≈ 12 %** (≈ 13 % below 250 mg/dL with the default model). Tear and sweat glucose
are 30–150× below the strips' lowest level, so the original chemistry cannot measure them. See
`docs/research/`.

## Quick start

Requires Python ≥ 3.11 and Node ≥ 20.

```bash
make setup                    # Python + web dependencies
# Put the original files in data/original/ (they are not in this public repo):
#   "Color Data [FINAL].xlsx", "Glucose_Predictor_AI[FINAL].ipynb", "Formal Report.docx"
make train                    # audit, reproduce, compare, register models, export web data (~ minutes)
make test                     # Python tests
make api                      # FastAPI on http://127.0.0.1:8000  (docs at /docs)
make web                      # web app on http://127.0.0.1:5173
```

Without the original files, the tests that need them skip, and the web app runs but shows that
research data is missing.

## Repository layout

| Path | Contents |
|---|---|
| `vision/` | colour science, calibration card, image pipeline, synthetic scene renderer |
| `ml/` | ingestion and audit, features, training, comparison, registry, lighting simulation, biofluid research engine |
| `backend/` | FastAPI app, inference, sensor profiles, applicability domain, telemetry simulator, SQLite history |
| `apps/web/` | React + Vite web app (mobile responsive, installable) |
| `docs/research/` | audit, feasibility, biofluid, contact lens, regulatory/privacy, datasets, literature |
| `tests/` | pytest suite |

Project notes: `PLAN.md`, `ROADMAP.md`, `PROGRESS.md`, `EXPERIMENTS.md`, `BUGS.md`,
`RESEARCH_LOG.md`, `MODEL_CARD.md`, `VALIDATION.md`, `CHANGELOG.md`.

## Data policy

This repository is public. The original research files, processed tables, trained model binaries and
any user data are gitignored and regenerated locally. The web app's data in `apps/web/public/generated/`
(the 132 strip colours, portable model exports and research summaries) is committed so the hosted
site works; the owner chose to publish it on 2026-12-05. Each
record carries a data category: `original_experimental`, `external`, `digitized`, `augmented` or
`synthetic_simulation`.

## Licence

MIT (code). The original research data is not included and is not covered by this licence.

## Hosting on Vercel

The web app is a static site. In Vercel: **Add New → Project → Import** `cubix2869/Colorimetric-Glucose-Monitoring`,
set **Root Directory** to `apps/web`, and deploy (settings come from `apps/web/vercel.json`). The hosted
site analyses photos on the device by default.

## Hosting the Python API on Render

`render.yaml` and `Dockerfile` deploy the research API from the committed portable model exports
(no private files). In Render: **New → Blueprint →** this repo, set `BST_CORS_ORIGINS` to the Vercel
URL, and deploy. Then in Vercel add the environment variable `VITE_API_BASE` = the Render URL and
redeploy. The public API runs with `BST_PUBLIC_MODE=1`: server-side history is disabled (history stays
in the browser), and photos are only sent after the user ticks the consent box in Settings. The
free plan sleeps when idle, so the first request after a pause takes up to a minute.

