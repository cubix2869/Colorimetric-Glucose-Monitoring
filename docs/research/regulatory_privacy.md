# Regulatory and privacy notes

> This is orientation for a student research project, not legal or regulatory advice. **No compliance
> with any standard or regulation is claimed.** The software is a research prototype and not a
> medical device.

## 1. How the platform avoids being a medical device today

- It measures glucose in prepared test solutions on strips (Stage A). It does not measure, display or
  estimate a person's blood glucose in its normal workflow.
- Stage B (biofluid → blood) is reachable only from the Research Lab or a research API route that
  requires explicit acknowledgement; outputs carry `research_only: true, clinical_use: false`.
- There are no alerts, no diagnosis, no insulin or treatment advice, and the UI says so.
- Every prediction carries `is_blood_glucose: false`.

If the intended use ever changed to measuring glucose in people, the device would fall under medical
device regulation and everything below becomes mandatory work, not background reading.

## 2. Frameworks that would apply to a real glucose product

| Framework | What it covers | Relevance |
|---|---|---|
| Health Canada, Medical Devices Regulations (SOR/98-282) | Licensing of medical devices and IVDs in Canada, risk-based classes | A glucose self-test would need a device licence; classification must be confirmed against the IVD classification rules. |
| US FDA 21 CFR 862.1345 | "Glucose test system" classification regulation | The device type for glucose measurement systems in the US. |
| ISO 15197:2013 | Accuracy and performance of blood glucose self-test systems | Requires ≥ 95 % of results within ±15 mg/dL (below 100 mg/dL) or ±15 % (at or above 100 mg/dL) of reference, and ≥ 99 % in consensus error grid zones A+B. Our Stage A test-solution MARD (≈ 12 %) would not meet this even if it were measuring blood, which it is not. |
| ISO 14971 | Risk management for medical devices | The FMEA in `contact_lens_architecture.md` is a sketch of this process, not a conforming risk file. |
| IEC 62304 | Medical device software life cycle | Would require documented requirements, architecture, verification and maintenance processes. |
| ISO 13485 | Quality management system | Needed by a manufacturer; not applicable to this project. |
| Contact lens regulation | Contact lenses are themselves regulated devices | A sensing lens combines a lens and an IVD: novel, high-risk, needs biocompatibility (ISO 10993 series) and clinical evidence. |

## 3. Privacy and data handling

Glucose values and strip photos can reveal health information. The platform is built so that:

- **Local by default.** The web app keeps history in the browser (localStorage); the API stores history
  in a local SQLite file (`data/local/history.sqlite3`, gitignored). No third-party analytics, no cloud
  upload, no external services for experimental files.
- **Consent.** `/api/analyze` requires `consent=true`. Uploaded photos are processed in memory and
  never written to disk; saving a result stores only the numbers (colour, estimate, interval, quality
  flags), not the image.
- **Metadata stripped.** Uploaded images are decoded with EXIF orientation applied and then re-encoded
  without metadata (GPS, device serials).
- **Deletion.** Single-item and delete-all endpoints (delete-all requires `confirm=true`); the web app
  has matching controls plus CSV/JSON export so users can take their data with them.
- **No credentials in code.** Configuration comes from environment variables (`BST_DB_PATH`); `.env`
  files are gitignored.
- **Public repository hygiene.** Original research files, derived data and trained models are
  gitignored and regenerated locally.

Canadian context: personal health information is covered by federal (PIPEDA) and provincial laws
(e.g. Ontario's PHIPA for health information custodians). A future study collecting data from people
would need ethics board approval, informed consent and a data management plan.
