# Changelog

## 2.0.0-alpha.1 (2026-12-05), branch `feature/blood-sweat-tears-v2`

### Added
- Original data ingestion and audit; exact reproduction of the notebook baseline.
- Colour engine (sRGB / Display P3 / XYZ / CIELAB / LCh, Bradford, CIEDE2000) and seven colour-correction methods.
- Printable ArUco calibration card; image pipeline with card detection, rectification, flat-field, pad
  segmentation and quality gates; synthetic scene renderer for tests.
- 18-model comparison with grouped CV and range hold-outs; model registry with conformal intervals,
  applicability domain, ONNX and portable JSON export.
- Physically based lighting simulation.
- Biofluid research engine (historical equations, published-model inversion, cohort simulation).
- FastAPI backend with consent-gated analysis, local history, unit conversion, research routes, telemetry WebSocket.
- React web app: scan, results, history, trends, devices (simulated telemetry, lens digital twin), research lab, settings.
- Research documentation, literature database, regulatory/privacy notes, CI.

- Dataset ingestion CLI (`ml.preprocessing.ingest_external`) with provenance, audit and cross-dataset evaluation.
- Scanner robustness benchmark (`make bench`) and occlusion/blur/glare hardening.
- Biofluid error-source sensitivity analysis.
- Static calibration card download in the web app.

- Offline support for the installed web app (service worker), app icon.
- Per-band interval coverage on model cards with warnings; data tables behind charts; next-experiment protocol.

### Fixed
- See `BUGS.md` → "Fixed during the build".
