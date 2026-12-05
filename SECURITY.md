# Security notes

The API is meant to run on your own machine (`127.0.0.1`). It has no authentication, so do not
expose it to a network you do not control.

## Measures in place

- **Uploads:** consent required; size limit, format allow-list (JPEG, PNG, WebP, TIFF),
  defensive decoding (truncated/corrupt files rejected), EXIF orientation applied and all metadata
  dropped, ICC profiles converted to sRGB. Photos are processed in memory and never written to disk.
- **Model loading:** trained models are pickles. Only model ids listed in `models/registry.json` and
  matching `[a-z0-9][a-z0-9_-]{0,63}` are ever loaded, so a crafted `model_id` cannot point the loader
  at another file (path traversal). Covered by `tests/test_api.py`.
- **Input bounds:** colour inputs range-checked; history records limited (lab length 3, interval
  length 2, quality block ≤ 8 kB, short string fields); history list limit ≤ 5000; delete-all needs
  `confirm=true`; simulation size bounded; telemetry WebSocket rate-limited to ≤ 20 packets/s.
- **CORS:** only the local dev server origins by default (`BST_CORS_ORIGINS` to change).
- **Secrets:** none in code; `.env` files gitignored.
- **Web app:** no `innerHTML`/`eval`; data stays in the browser (localStorage); no third-party scripts,
  fonts or analytics.

## Reporting

Open a private security advisory on the GitHub repository.
