# Bugs and open issues

## Open

| ID | Area | Issue | Notes |
|---|---|---|---|
| B2 | web | three.js chunk (OrbitControls + three) is ~570 kB minified. | Lazy-loaded only on Devices and CIELAB 3D; acceptable for now. Could tree-shake further. |
| B3 | scanner | All imaging validation is synthetic; real phone photos untested. | Needs a small real photo set with the printed card. |
| B4 | card | Card patch reference values are design sRGB values unless a measured profile is loaded. | Tooling now exists (`python -m vision.detection.card_profile`, `BST_CARD_PROFILE`); still needs an actual instrument measurement of a printed card. |
| B6 | data | Row 77 b\* and row 60 swatch errors in the original workbook. | Handled (recomputed LAB / swatch ignored); cannot be fixed at the source. |
| B7 | literature | Park 2018 Sci Adv and two smartphone reviews could not be fetched (DOI errors). | Marked `cited_unreviewed`; no numbers taken from them. |
| B8 | datasets | `xcolman/glucose-sensing` lead not accessible from the build environment. | Check manually. |

## Fixed during the build

| Issue | Fix |
|---|---|
| LAB test tolerance too tight vs colorspacious 4-decimal matrix | Tolerance 0.01 with ΔE check |
| ArUco detection found only 2 markers (patches overlapping markers) | Card layout changed (x0 = 15 mm, patch 8.5 mm, gap 1.5 mm) |
| Model pickles referenced `__main__.LogModel` | Moved to `ml/training/logmodel.py`, retrained |
| Glare check fired on blank paper when the strip was missing | Checks raw rectified window for ≥ 254 in all channels |
| Aihara inverse gave negative blood values below ≈ 0.93 mg/dL tear glucose | No point estimate outside model support; test added |
| Mobile home screen hid the "not a medical device" notice (it lived in the desktop rail) | Notice added to the Home page; e2e test checks it on mobile |
| Segmented controls overflowed on narrow screens | Allow wrapping |
| Lag-aware calibration looked useless in the biofluid simulation (B1) | Not a bug: ablation shows simulated day-to-day ratio drift swamps the lag error; lag correction cuts MARD 6.6 → 3.6 % without drift. Sensitivity table added (docs, web, test) |
| Scanner failure modes found by the robustness benchmark (occluded corner, cast-dependent paper check, resolution-dependent blur gate, partial glare) | See EXPERIMENTS E9 |
| `model_id` reached the model loader unchecked (path traversal to a pickle) | Registry allow-list + id pattern; 404 for unknown ids; tests |
| Unbounded history `quality` payload; no telemetry rate floor | Size limits; ≥ 50 ms between packets |
| Text contrast below WCAG AA (muted text, amber/teal tags), tabs with invalid `aria-pressed`, scrollable tables not keyboard-focusable | Palette darkened/lightened per theme, ARIA fixed, `tabIndex=0`; axe-core e2e checks in light and dark themes |
| Telemetry: device restart (sequence reset) was rejected as a flood of duplicates; seen-set grew without bound; a pending WebSocket retry reconnected after the user pressed Disconnect | Restart detection, bounded windows, cancellable retry timer; Python + TS tests |
| Devices screen kept a two-column layout on phones (controls squeezed into a narrow column) | Responsive grid class; sensor tags no longer wrap on Home |
| Card download needed the local API | Static `apps/web/public/bst-calibration-card.svg`, kept in sync by a test |
