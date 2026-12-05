# Smart contact lens: conceptual architecture

> **Conceptual engineering study.** No lens has been built or tested. The 3D digital twin in the web app
> (Devices → digital twin) is a visualisation, and all telemetry in the app is simulated
> (`synthetic_simulation`). **Do not place any experimental lens, reagent or electronics on an eye.**
> Any on-eye work requires a qualified lab, biocompatibility testing and ethics/regulatory approval.

## 1. Why the original colour method does not move onto a lens

- Tear glucose is ≈ 1–11 mg/dL (study-dependent), far below the original strips' 62.5 mg/dL floor.
- A colour change on the eye would need an external camera reading a tiny, curved, wet, moving
  target through the tear film, under uncontrolled light; the scanner's quality gates (glare,
  uniformity, card calibration) cannot be met there.
- Published glucose-sensing lenses use **electrochemical** GOx sensors with wireless readout
  (Kim et al. 2024 Nat Commun, read; Park et al. 2018 Sci Adv, cited, not yet read in full).

So the lens track in this project is electrochemical by design; the colorimetric track remains a
strip/patch instrument.

## 2. Block diagram (concept)

```
 tear film ──► GOx electrode (working / counter / reference, outside optical zone)
                  │  nA-scale current
                  ▼
             potentiostat + ADC (low-power ASIC)
                  │
             temperature sensor ─► compensation
                  │
             NFC front end (ISO 15693 / 14443) ◄── harvested RF power from reader
                  │  packets (schema bst-telemetry-1.0)
                  ▼
   reader: smart-glasses frame coil or handheld phone (NFC) ──► app (DeviceAdapter)
```

Software side, already implemented: `backend/telemetry/simulator.py` and
`apps/web/src/engine/devices.ts` define the packet schema (sequence number, timestamp, raw current,
temperature, battery/field strength, checksum) and validate checksum, duplicates and gaps. A real
reader would be one more `DeviceAdapter` implementation.

## 3. Power and link options

| Option | Power on lens | Range | Practical notes |
|---|---|---|---|
| Passive NFC (13.56 MHz), phone reader | Harvested only while the reader is close | A few cm | No battery on eye. Readings only when the user holds the phone near the eye. Web NFC exists only on Android Chrome; iOS needs a native Core NFC app. |
| NFC with a smart-glasses frame coil | Harvested continuously while glasses are worn | ~1–2 cm (frame to cornea) | Enables near-continuous sampling. Coil alignment, eyelid motion and coupling variation are the main risks. |
| BLE with on-lens battery | Requires a thin-film battery or supercapacitor | Metres | Battery safety, size, heat and recharge on the eye are unresolved; not recommended for this project. |

Power numbers are deliberately not stated here: they depend on coil geometry, coupling and ASIC
design, and we have not verified published values. The simulator's power and field-strength fields
are placeholders and are labelled as such.

**Recommendation for any future prototype:** passive NFC with a glasses-frame reader, bench-tested on
an artificial eye model with artificial tear solution. Never on a person.

## 4. Failure modes and effects (preliminary FMEA)

Severity (S), occurrence (O), detectability (D) scored 1–5 as rough engineering judgement, not data.

| Failure mode | Effect | S | O | D | Mitigation |
|---|---|---|---|---|---|
| Reflex tearing dilutes sample | Falsely low tear glucose | 3 | 4 | 3 | Discard readings for ~10 min after insertion/irritation (Kim 2024 reported ~5 min disturbance and 10-min stabilisation); flag rapid changes |
| Enzyme degradation / biofouling | Drift, low readings | 4 | 4 | 3 | Lot calibration, drift detection against reference, wear-time limit |
| Temperature variation | Sensitivity change | 3 | 3 | 2 | On-lens temperature compensation |
| Coupling loss (blink, misalignment) | Gaps, stale data | 2 | 5 | 1 | Gap detection in packet validator; "stale telemetry" state in UI |
| Packet corruption | Wrong value | 4 | 2 | 1 | Checksum + schema validation, reject on failure |
| Tear–blood lag (≈ 7–14 min in animals) | Late readings during rapid change | 4 | 5 | 3 | Display as tear glucose with lag notice; never as blood glucose |
| Between-person tear/blood ratio variation | Wrong blood estimate | 5 | 5 | 4 | Stage B stays research only; no blood display |
| Corneal irritation, hypoxia, infection | Eye injury | 5 | ? | ? | Out of scope: requires professional biocompatibility programme |

## 5. Roadmap (research, non-clinical)

1. Bench electrochemistry: GOx electrode in artificial tear buffer, 0.01–1 mM, temperature sweep.
2. NFC link test with a flat coil and glasses-frame coil geometry on a phantom.
3. Hydrogel encapsulation on a model eye; drift over hours.
4. Only with an institutional partner and approvals: anything beyond bench testing.

## 6. Digital twin

`apps/web/src/ui/LensTwin.tsx` renders a conceptual lens: hydrogel body, optical zone kept clear,
ring antenna near the rim, sensor electrodes and ASIC in the periphery, with exploded view, component
isolation and a glow driven by simulated signal. It follows the general layout of published soft
smart lenses; dimensions are illustrative.
