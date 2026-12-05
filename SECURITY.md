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
  fonts (IBM Plex is self-hosted) or analytics. On Vercel (`apps/web/vercel.json`) it is served with a
  strict Content-Security-Policy (scripts from self only; network only to self, the Render API and
  localhost), `frame-ancestors 'none'`, HSTS, COOP, nosniff and a Permissions-Policy allowing only the
  camera. A user-entered research-server address is ignored unless it is https or localhost, and photos
  are only sent after the consent box is ticked.
- **Hosted API (Render, `BST_PUBLIC_MODE=1`):** loads JSON model exports only (no pickles); no server-side
  history; no `/docs` or OpenAPI schema; requests over 16 MB rejected before multipart parsing;
  10 photo analyses and 120 colour predictions per client per minute (HTTP 429 beyond); image analysis
  runs off the event loop; WebSockets capped at 3 per client, 50 in total and 30 minutes each; security
  headers (nosniff, `frame-ancestors 'none'`, `no-store` on analysis responses); CORS limited to the
  configured Vercel origin with only `Content-Type` allowed. Dependencies checked with `npm audit` and
  `pip-audit` (no known vulnerabilities, 2026-12-05).

## Reporting

Open a private security advisory on the GitHub repository.
