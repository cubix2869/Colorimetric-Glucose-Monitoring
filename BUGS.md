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
| B9 | scanner | If the timer is running, a photo chosen from the gallery is judged by the timer, not by when it was taken. | Read the photo's EXIF time, or ask. Low impact: the timer is optional. |
| B10 | hosting | The live Vercel and Render sites could not be tested from the build environment (both hosts are blocked). | Open both after each deploy; `/api/health` should answer. |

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
| Damaged saved data (`history` not a list, `settings` not an object) crashed every page with "t.slice is not a function" | Saved data is checked on load; bad records are dropped and bad settings fall back to defaults; vitest + e2e |
| A full or blocked browser storage (private browsing) threw when saving a result | Save reports failure and the result screen says so in plain words |
| Settings: each button group sat inside a `<label>`, so the first button was announced as "Text size"/"Glucose unit"/"Colours", and tapping the heading pressed "Normal" or "mg/dL" | Plain heading + `aria-labelledby`; e2e test |
| Pure white (`#FFFFFF`) was refused as "outside the CIELAB range" (L\* = 100.0000004 from rounding) | Small tolerance, then clamp; the caller's array is copied, not changed |
| API returned 500 for a 1×1 image, an empty or out-of-bounds `roi`, and `value=1e400` in unit conversion | Every scanner rejection becomes a "rejected" result; images under 200 px stop early; finite checks on `roi`, `reaction_seconds` and unit values; tests in `tests/test_edge_inputs.py` |
| Scanner messages used jargon ("Rejected: photo taken at 1 s; the validated reaction window…", "start the API with `make api`") | Plain words: "It is too early. Wait about 2:50 more…", "The research server could not read the colour card right now…", a separate "too many photos" message for rate limits |
| A server prediction without a domain block (model unavailable) would throw inside the scan screen | Checked before use; older saved results with missing fields still open |
