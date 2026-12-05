# Research log

Decisions made during the overnight build of 2026-12-05, with reasons.

- **Push code only.** The repository is public. Andrew chose to push code and docs only; the original
  files, processed data, trained models and generated web data are gitignored.
- **Branch.** All work on `feature/blood-sweat-tears-v2`; `main` untouched; no force-push.
- **Grouped CV as the headline metric.** 19 concentrations are repeated; holding out whole
  concentrations is the only available proxy for "new sample". Batch information was lost.
- **Log10 target.** Concentration spans 56×; errors scale with concentration. Raw-target linear
  regression had 73 % MARD vs 14 % on log target.
- **GP as default model.** Within noise of the best model, but extrapolates most gracefully and gives
  per-sample σ for adaptive intervals.
- **Recomputed LAB as cross-check, stored LAB for reproduction.** Differences are < 0.05 ΔE00 except
  row 77.
- **Affine CCM as default correction.** Best across six simulated illuminants; polynomial methods
  overfit with 12 patches.
- **Web app instead of Expo.** One responsive, installable app runs on desktop and phones with camera
  access, is testable with Playwright here, and keeps inference on-device. Native is deferred.
- **No numbers from unread sources.** Literature entries carry a verification level; only
  `read_full_text` entries feed numbers into code or docs.
- **Aihara tear unit inferred as mmol/L.** Stated as an inference in code and docs.
- **Biofluid cohort parameters are assumptions.** No raw paired data exists openly; the simulation is
  labelled `synthetic_simulation` everywhere it appears.
- **Blood estimation never in the scanner.** Only in the Research Lab (acknowledgement required) and a
  research API route (flag required).
- **No Claude attribution in commits** (Andrew's instruction).
