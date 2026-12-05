# Protocol: next strip experiment (real-photo validation and detection limit)

Purpose: answer the three questions the 2026 data cannot:
1. How accurate is the scanner on **real photos** with the calibration card?
2. What is the strips' **limit of detection** (blanks and low standards)?
3. How much do **batch, phone and lighting** matter (grouped validation)?

Bench work with aqueous glucose (dextrose) solutions and test strips only. No human samples. Usual lab
safety (gloves, eye protection, clean-up) applies.

## Materials

- One lot of the original GOx dipstick type (record brand, lot number, expiry). If possible, a second
  lot for a lot-to-lot check.
- Dextrose (anhydrous or monohydrate; record which), distilled water, a balance (±1 mg or better),
  volumetric flasks or calibrated pipettes.
- Printed calibration card (`apps/web/public/bst-calibration-card.svg`, print at 100 % on matte paper,
  do not laminate). If available, also photograph a ColorChecker once per session.
- Two phones if possible. Disable beauty/AI filters; use the default camera app or the web app.
- A timer.

## Solutions

Prepare a stock (e.g. 3500 mg/dL = 35.0 g/L) and dilute serially. Record the actual mass and volume.
Prepare each standard **twice, on different days** (two preparation batches).

| Level (mg/dL) | 0 (blank) | 5 | 10 | 25 | 50 | 62.5 | 125 | 250 | 500 | 1000 | 2000 | 3500 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|

## Photographing

For each standard and batch: 5 strips. For each strip:
1. Dip for 1–2 s, drain the edge on a tissue the same way each time, start the timer.
2. Place the strip in the card window with the pad inside the teal square.
3. Photograph at **3:00 ± 0:20** (the profile's reaction window), card filling ≥ 40 % of the frame,
   no shadows across the card, no direct glare.
4. Take one photo under each lighting condition: window daylight, warm indoor bulb, cool LED/office.
5. Keep the original image files (do not crop, do not send through messaging apps that recompress).

Name files `<batch>_<level>_<strip>_<phone>_<light>.jpg`, e.g. `B1_0125_s3_pixel7_led.jpg`.

## Recording

Fill one CSV row per photo (this matches the ingestion tool):

```csv
sample_id,glucose_mgdl,batch,device,light,photo_file,strip_lot,minutes_after_dip,notes
B1_0125_s3_pixel7_led,125,B1,pixel7,led,B1_0125_s3_pixel7_led.jpg,LOT123,3.0,
```

Colour columns (`R,G,B` or `L,a,b`) are filled by running each photo through the scanner
(`POST /api/analyze` or the web app's photo upload), which also records the quality flags.

## Analysis plan (fixed before collecting data)

- **LOD:** mean and SD of the blank pad colour (ΔE00 from the blank mean); LOD is the concentration
  whose expected colour is 3 SD from the blank, read from a calibration curve fitted to 0–125 mg/dL.
  LOQ at 10 SD.
- **Real-photo accuracy:** run `python -m ml.preprocessing.ingest_external ... --evaluate` with the
  current models, no refitting. Report MARD, MAE, interval coverage and refusal rate by lighting and
  phone.
- **Grouped validation:** retrain with folds grouped by preparation batch, and separately by phone,
  to estimate how well the method transfers.
- Report every photo, including refused ones, with its refusal reason.

## Data handling

Photos and the CSV are research data: keep them in `data/original/` or `data/external/raw/`
(gitignored), not in the public repository.
