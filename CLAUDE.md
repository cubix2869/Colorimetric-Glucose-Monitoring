# Notes for AI assistants working in this repo

- The repository is **public**. Never commit `data/original/*`, `data/processed/*`, `models/*`,
  `data/external/raw/`, user data or secrets. `apps/web/public/generated/` IS committed (owner's choice,
  2026-12-05, for the Vercel site): rerun `python -m scripts.build_web_data` and commit it after retraining. Check `git diff --cached --name-only` before committing.
- Work on `feature/blood-sweat-tears-v2` (or a new feature branch). The owner allowed fast-forward pushes
  to `main` (2026-12-05); never force-push `main`.
- Commit as the owner: `cubix <64325425+cubix2869@users.noreply.github.com>` (author and committer).
  Do not add AI co-author or session trailers to commits.
- Never fabricate data or citations. Literature entries need a verification level; only read sources feed numbers.
- Keep the data categories (`original_experimental`, `external`, `digitized`, `augmented`,
  `synthetic_simulation`) on every record and in the UI.
- Stage A (test-solution concentration) and Stage B (biofluid → blood, research only) stay separate.
  No diagnosis, alerts, insulin or treatment guidance. Every prediction keeps `is_blood_glucose: false`.
- Do not write instructions to put lenses, reagents or electronics on an eye.

Commands: `make train`, `make test`, `make api`, `make web`, `make web-test`. Tests needing the
original files skip automatically when they are absent. Playwright uses `/opt/pw-browsers/chromium`
locally (override with `PW_CHROMIUM`).
