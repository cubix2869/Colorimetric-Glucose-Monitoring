# Bugs and open issues

## Open

| ID | Area | Issue | Notes |
|---|---|---|---|
| B1 | biofluid sim | Lag-aware 2-point calibration does not beat plain 2-point (20 % vs 19 % median MARD). | Unclear whether the lag estimator or the simulated calibration timing is the cause. Investigate before drawing any conclusion. |
| B2 | web | three.js chunk (OrbitControls + three) is ~570 kB minified. | Lazy-loaded only on Devices and CIELAB 3D; acceptable for now. Could tree-shake further. |
| B3 | scanner | All imaging validation is synthetic; real phone photos untested. | Needs a small real photo set with the printed card. |
| B4 | card | Card patch reference values are design sRGB values, not measured. | Printed cards must be measured or replaced by a certified chart for absolute colour. |
| B5 | web | Calibration card download links to `/api/card.svg`, which needs the local API running. | Could also be generated client-side. |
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
