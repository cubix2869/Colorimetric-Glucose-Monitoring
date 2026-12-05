"""Ingest a future strip-colour dataset (external, digitized or new original_experimental data).

Input: a CSV with one row per strip and a glucose column plus ONE colour representation:
  * R,G,B (8-bit sRGB), or
  * hex (#RRGGBB), or
  * L,a,b (CIELAB D65).
Optional columns: sample_id, batch, device, photo_id, notes.

Output (gitignored, data/processed/datasets/<name>/):
  strips.csv         standard columns, data_category on every row
  provenance.json    citation / licence / URL / SHA-256 of the input
  audit.json         validation findings
  evaluation.json    (optional, --evaluate) registered-model performance on this data,
                     only if --sensor-profile matches the model's profile

Never mixes chemistries: a different strip type needs its own --sensor-profile.

Example:
  python -m ml.preprocessing.ingest_external new_strips.csv --name lot2-pixel7 \
      --category original_experimental --sensor-profile gox-dipstick-yellow-green-v1 \
      --unit mg/dL --source "Song 2027, second lot" --licence "private" --evaluate
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ml.biofluid_models.units import to_mgdl
from vision.color_correction.colorspace import (
    ColourInputError,
    delta_e2000,
    hex_to_lab,
    lab_to_lch,
    parse_hex,
    rgb8_to_hex,
    rgb8_to_lab,
)

ROOT = Path(__file__).resolve().parents[2]
OUT_ROOT = ROOT / "data" / "processed" / "datasets"
CATEGORIES = ("original_experimental", "external", "digitized", "augmented", "synthetic_simulation")
GLUCOSE_COLS = ("glucose", "glucose_mgdl", "glucose_mmol", "concentration", "conc")


class IngestError(ValueError):
    pass


def _find(cols: list[str], *names: str) -> str | None:
    low = {c.lower().strip(): c for c in cols}
    for n in names:
        if n in low:
            return low[n]
    return None


def standardise(df: pd.DataFrame, *, unit: str, category: str, sensor_profile: str,
                device: str | None = None) -> tuple[pd.DataFrame, list[dict]]:
    if category not in CATEGORIES:
        raise IngestError(f"category must be one of {CATEGORIES}")
    findings: list[dict] = []
    cols = list(df.columns)
    gcol = _find(cols, *GLUCOSE_COLS)
    if gcol is None:
        raise IngestError(f"no glucose column (expected one of {GLUCOSE_COLS})")
    g = pd.to_numeric(df[gcol], errors="coerce")
    bad_g = g.isna() | (g < 0)
    rgb_cols = [_find(cols, c) for c in ("r", "g", "b")]
    hex_col = _find(cols, "hex", "colour", "color")
    L_col = _find(cols, "l", "l*")
    a_col = _find(cols, "a", "a*")
    b_col = _find(cols, "b_star", "b*") if all(rgb_cols) else _find(cols, "b_star", "b*", "b")

    rows, rejected = [], []
    for i, rec in df.iterrows():
        if bad_g.iloc[i]:
            rejected.append({"row": int(i), "reason": "missing or negative glucose"})
            continue
        try:
            if all(rgb_cols):
                rgb = np.array([float(rec[c]) for c in rgb_cols])
                if np.any(~np.isfinite(rgb)) or np.any(rgb < 0) or np.any(rgb > 255):
                    raise ColourInputError("RGB outside 0..255")
                lab = rgb8_to_lab(rgb)
                hexv = rgb8_to_hex(rgb)
                source = "rgb"
            elif hex_col is not None:
                hexv = str(rec[hex_col]).strip()
                rgb = np.array(parse_hex(hexv), float)
                lab = hex_to_lab(hexv)
                source = "hex"
            elif L_col and a_col and b_col:
                lab = np.array([float(rec[L_col]), float(rec[a_col]), float(rec[b_col])])
                if not (0 <= lab[0] <= 100 and np.all(np.abs(lab[1:]) <= 128)):
                    raise ColourInputError("L*a*b* outside range")
                rgb, hexv, source = np.array([np.nan] * 3), None, "lab"
            else:
                raise IngestError("no colour columns (need R,G,B or hex or L,a,b)")
        except (ColourInputError, ValueError, TypeError) as e:
            if isinstance(e, IngestError):
                raise
            rejected.append({"row": int(i), "reason": f"bad colour: {e}"})
            continue
        lch = lab_to_lch(np.asarray(lab, float))
        rows.append({
            "sample_id": str(rec.get("sample_id", f"row{i}")),
            "glucose_mgdl": to_mgdl(float(g.iloc[i]), unit),
            "R": rgb[0], "G": rgb[1], "B": rgb[2], "hex": hexv,
            "L": float(lab[0]), "a": float(lab[1]), "b": float(lab[2]),
            "chroma": float(lch[1]), "hue_deg": float(lch[2]),
            "colour_source": source,
            "batch": rec.get("batch") if "batch" in df.columns else None,
            "device": rec.get("device", device) if "device" in df.columns else device,
            "data_category": category,
            "sensor_profile": sensor_profile,
        })
    if rejected:
        findings.append({"code": "rows_rejected", "severity": "warning", "n": len(rejected), "rows": rejected[:50]})
    out = pd.DataFrame(rows)
    if out.empty:
        raise IngestError("no valid rows")
    # Audit
    lab_arr = out[["L", "a", "b"]].to_numpy()
    dups = out.duplicated(["L", "a", "b"], keep=False)
    if dups.any():
        findings.append({"code": "identical_colours", "severity": "warning", "n": int(dups.sum()),
                         "message": "Identical colour values in several rows (copy/paste?)"})
    if "batch" not in df.columns:
        findings.append({"code": "no_batch_column", "severity": "warning",
                         "message": "No batch column: batch-held-out validation will not be possible"})
    conc = out["glucose_mgdl"]
    findings.append({"code": "summary", "severity": "info", "n": len(out),
                     "glucose_range_mgdl": [float(conc.min()), float(conc.max())],
                     "n_distinct_concentrations": int(conc.nunique()),
                     "n_below_62_5": int((conc < 62.5).sum()), "n_blank": int((conc == 0).sum())})
    # Monotonicity sanity check: hue should move one way with log concentration for a single chemistry.
    pos = conc > 0
    if pos.sum() >= 5:
        rho = pd.Series(np.log10(conc[pos])).corr(out.loc[pos, "hue_deg"], method="spearman")
        findings.append({"code": "hue_vs_log_conc_spearman", "severity": "info", "value": float(rho)})
        if abs(rho) < 0.5:
            findings.append({"code": "weak_colour_response", "severity": "warning",
                             "message": f"Hue is only weakly ordered with concentration (Spearman {rho:.2f}); "
                                        "check chemistry, lighting and labels"})
    if len(lab_arr) > 1:
        nn = [float(np.min(delta_e2000(np.delete(lab_arr, i, 0), lab_arr[i]))) for i in range(min(len(lab_arr), 500))]
        findings.append({"code": "nearest_neighbour_dE00", "severity": "info", "median": float(np.median(nn))})
    return out, findings


def evaluate(df: pd.DataFrame, sensor_profile: str, models_dir: Path | None = None) -> dict:
    """Score every registered model with a matching sensor profile on this dataset (no refitting)."""
    from backend.inference import predictor
    from ml.evaluation.metrics import regression_report

    kw = {"models_dir": models_dir} if models_dir else {}
    reg = predictor.registry(**kw)
    out = {}
    for m in reg["models"]:
        if m["sensor_profile"] != sensor_profile:
            continue
        preds = [predictor.predict_from_lab(r, m["model_id"], **kw) for r in df[["L", "a", "b"]].to_numpy()]
        est = np.array([p.get("estimate_mgdl") if p.get("estimate_mgdl") is not None else np.nan for p in preds])
        status = pd.Series([p["status"] for p in preds]).value_counts().to_dict()
        ok = np.isfinite(est) & (df["glucose_mgdl"].to_numpy() > 0)
        y = df["glucose_mgdl"].to_numpy()
        cover = [p["interval_mgdl"][0] <= t <= p["interval_mgdl"][1]
                 for p, t in zip(preds, y, strict=True) if p.get("estimate_mgdl") is not None]
        out[m["model_id"]] = {
            "n": int(len(df)), "n_quantified": int(ok.sum()), "status_counts": status,
            "metrics_on_quantified": regression_report(y[ok], est[ok]) if ok.sum() >= 3 else None,
            "interval_coverage_90": float(np.mean(cover)) if cover else None,
        }
    if not out:
        return {"note": f"No registered model for sensor profile '{sensor_profile}'; nothing evaluated."}
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--name", required=True, help="dataset name (folder under data/processed/datasets)")
    ap.add_argument("--category", required=True, choices=CATEGORIES)
    ap.add_argument("--sensor-profile", required=True)
    ap.add_argument("--unit", default="mg/dL", choices=["mg/dL", "mmol/L", "umol/L"])
    ap.add_argument("--device", default=None)
    ap.add_argument("--source", required=True, help="citation or description of where the data came from")
    ap.add_argument("--licence", required=True)
    ap.add_argument("--url", default=None)
    ap.add_argument("--evaluate", action="store_true")
    ap.add_argument("--out-root", type=Path, default=OUT_ROOT)
    a = ap.parse_args(argv)
    if not a.name.replace("-", "").replace("_", "").isalnum():
        raise SystemExit("--name may contain only letters, digits, '-' and '_'")
    raw = a.csv.read_bytes()
    df = pd.read_csv(a.csv)
    out, findings = standardise(df, unit=a.unit, category=a.category, sensor_profile=a.sensor_profile,
                                device=a.device)
    d = a.out_root / a.name
    d.mkdir(parents=True, exist_ok=True)
    out.to_csv(d / "strips.csv", index=False)
    (d / "provenance.json").write_text(json.dumps({
        "name": a.name, "data_category": a.category, "sensor_profile": a.sensor_profile, "source": a.source,
        "licence": a.licence, "url": a.url, "input_file": a.csv.name, "input_sha256": hashlib.sha256(raw).hexdigest(),
        "unit_in": a.unit, "n_rows_in": int(len(df)), "n_rows_out": int(len(out)),
    }, indent=2))
    (d / "audit.json").write_text(json.dumps(findings, indent=2, default=str))
    if a.evaluate:
        (d / "evaluation.json").write_text(json.dumps(evaluate(out, a.sensor_profile), indent=2, default=str))
    print(f"Wrote {len(out)} rows to {d}")


if __name__ == "__main__":
    main()
