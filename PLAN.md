# Plan

Order of work for the 2.0 build. Status: ✓ done, ◐ partial, ○ not started.

1. ✓ Audit the original files; reproduce the notebook and report numbers.
2. ✓ Colour engine: conversions, CIEDE2000, correction methods with leave-one-out error.
3. ✓ Calibration card (ArUco + neutral and chromatic patches), SVG/PNG render.
4. ✓ Image pipeline: decode safely, detect card, rectify, flat-field, locate pad, quality gates.
5. ✓ Model comparison with grouped CV; registry with conformal intervals, domain checks, ONNX + JSON export.
6. ✓ Lighting simulation (physically based).
7. ✓ Low-concentration feasibility analysis.
8. ✓ Stage A / Stage B separation; biofluid research engine with historical equations kept.
9. ✓ FastAPI backend: predict, analyze (consent), history, units, research routes, telemetry WebSocket.
10. ✓ Web app (responsive, installable): scan, results, history, trends, devices, research lab, settings.
11. ✓ Telemetry simulator, device adapters, lens digital twin.
12. ✓ Research docs, literature database, regulatory/privacy notes.
13. ✓ Notes files, README, CI.
14. ◐ Mobile app: the responsive web app is installable (manifest, icon) and works offline after the
    first visit (service worker; `/api` never cached). A native Expo build is only needed for iOS NFC. Deferred.
15. ○ Real-photo validation set (needs new physical strips — a human task).

Decisions are logged with reasons in `RESEARCH_LOG.md`.
