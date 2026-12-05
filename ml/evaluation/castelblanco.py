"""External low-concentration check on the Castelblanco et al. glucose patch data (category: external).

Source: Castelblanco A, Ruggeri E, Matzeu G, et al., Zenodo 10.5281/zenodo.18660325 (CC BY 4.0).
Files used: sensor_characterization_raw_data.zip (md5 52f0e976bd8fdc75debcac54ffaeffcf) and
AI_model_prediction_results_dataframes.zip (md5 8e13cebd80a15cd7e983d6d423bffac8), downloaded by hand
and unpacked into data/external/raw/castelblanco2026/ (gitignored; never committed).

The glucose reference has 6 concentrations (0, 0.0391 ... 0.625 mg/mL = 0-62.5 mg/dL), one photo each,
and 3 glucose pads per photo, so 18 pads. The pickle holds the segmented pad pixels (3 x N uint8 RGB).
It is loaded with a restricted unpickler that only allows numpy array reconstruction.

What this answers (see EXPERIMENTS.md E12):
  1. Does a different chemistry change colour measurably in the 0-62.5 mg/dL range the original
     strips never covered? (ΔE2000 from blank per level, monotonicity, a rough LOD)
  2. How well can a colour-only calibration recover concentration when a whole level is held out
     (leave-one-concentration-out, LOCO)?
  3. What happens if our registered GOx model is applied to this chemistry? (negative control:
     it must refuse, otherwise the domain check is broken)
  4. What did the authors' own models report, and on what kind of split?

    python -m ml.evaluation.castelblanco    # writes data/processed/datasets/castelblanco2026-glucose/
"""
from __future__ import annotations

import io
import json
import pickle
import re
from pathlib import Path

import numpy as np
import pandas as pd

from vision.color_correction.colorspace import delta_e2000, lab_to_lch, rgb8_to_lab, srgb_decode, srgb_encode

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "external" / "raw" / "castelblanco2026"
OUT = ROOT / "data" / "processed" / "datasets" / "castelblanco2026-glucose"
CITATION = ("Castelblanco A, Ruggeri E, Matzeu G, et al. Zenodo 10.5281/zenodo.18660325 (CC BY 4.0), "
            "glucose reference images and pixel distributions")
_ALLOWED = {
    ("numpy.core.multiarray", "_reconstruct"), ("numpy._core.multiarray", "_reconstruct"),
    ("numpy", "ndarray"), ("numpy", "dtype"),
    ("numpy.core.multiarray", "scalar"), ("numpy._core.multiarray", "scalar"),
}


class _NumpyOnly(pickle.Unpickler):
    def find_class(self, module: str, name: str):
        if (module, name) in _ALLOWED:
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f"blocked global {module}.{name}")


def safe_load_pickle(path: Path):
    """Load a pickle that may only contain dicts, lists and numpy arrays."""
    return _NumpyOnly(io.BytesIO(Path(path).read_bytes())).load()


def conc_from_name(name: str) -> float:
    """'04_glucose_0_15625.jpg' -> 15.625 mg/dL (file names give mg/mL)."""
    m = re.match(r"\d+_glucose_(.+)\.\w+$", name)
    if not m:
        raise ValueError(f"unexpected file name {name!r}")
    mg_ml = float(m.group(1).replace("_", ".", 1)) if m.group(1) != "0" else 0.0
    return round(mg_ml * 100, 4)


WHITE_TARGET = np.array([243.0, 243.0, 245.0])  # typical unclipped white-dot value in this set


def white_reference(image_path: Path) -> dict:
    """Median colour of the printed white dots on the patch (the patch carries its own references).

    Finds the dark patch disc, then bright, low-saturation blobs inside it. Returns the white RGB and
    whether it is clipped (any channel ≥ 254), in which case no gain can be recovered from it."""
    from PIL import Image
    from scipy import ndimage as ndi

    a = np.asarray(Image.open(image_path).convert("RGB")).astype(float)
    lum, sat = a.mean(2), a.max(2) - a.min(2)
    dark = (lum < 110) & (sat < 40)
    lab, n = ndi.label(dark)
    if n == 0:
        return {"found": False}
    disc = lab == (int(np.argmax(ndi.sum(dark, lab, range(1, n + 1)))) + 1)
    disc = ndi.binary_erosion(ndi.binary_fill_holes(disc), iterations=15)
    white = disc & (lum > lum[disc].mean() + 60) & (sat < 35)
    wl, wn = ndi.label(white)
    if wn == 0:
        return {"found": False}
    sizes = ndi.sum(white, wl, range(1, wn + 1))
    keep = np.isin(wl, np.where(sizes > 200)[0] + 1)
    if not keep.any():
        return {"found": False}
    w = np.median(a[keep], axis=0)
    return {"found": True, "rgb": w.tolist(), "n_dots": int((sizes > 200).sum()),
            "clipped": bool(np.any(w >= 254))}


def white_balance(rgb8: np.ndarray, white: np.ndarray) -> np.ndarray:
    """Von Kries gain in linear sRGB mapping the photo's white dots onto WHITE_TARGET."""
    gain = srgb_decode(WHITE_TARGET / 255) / np.maximum(srgb_decode(np.asarray(white) / 255), 1e-6)
    return np.clip(srgb_encode(srgb_decode(rgb8 / 255) * gain), 0, 1) * 255


def _image_file(img_dir: Path | None, pickle_name: str) -> Path | None:
    """Pickle keys are renumbered (05/06) relative to the image files (07/08): match on concentration."""
    if img_dir is None or not img_dir.exists():
        return None
    c = conc_from_name(pickle_name)
    hits = [f for f in img_dir.iterdir() if f.is_file() and _safe_conc(f.name) == c]
    return hits[0] if len(hits) == 1 else None


def _safe_conc(name: str) -> float | None:
    try:
        return conc_from_name(name)
    except ValueError:
        return None


def pad_table(pixels: dict, img_dir: Path | None = None) -> pd.DataFrame:
    rows = []
    for img, pads in pixels.items():
        c = conc_from_name(img)
        f = _image_file(img_dir, img)
        wref = white_reference(f) if f is not None else {"found": False}
        usable = wref.get("found") and not wref.get("clipped")
        for pad, arr in pads.items():
            rgb = np.asarray(arr, float).T  # N x 3
            wb_lab = (np.median(rgb8_to_lab(white_balance(rgb, np.array(wref["rgb"]))), axis=0)
                      if usable else np.full(3, np.nan))
            lab_px = rgb8_to_lab(rgb)
            lab = np.median(lab_px, axis=0)
            spread = float(np.median(delta_e2000(lab_px, lab)))  # median pixel ΔE from pad median
            rows.append(dict(image=img, pad=pad, glucose_mgdl=c, n_px=len(rgb),
                             R=float(np.median(rgb[:, 0])), G=float(np.median(rgb[:, 1])),
                             B=float(np.median(rgb[:, 2])), L=lab[0], a=lab[1], b=lab[2],
                             C=float(lab_to_lch(lab)[1]), h=float(lab_to_lch(lab)[2]),
                             pixel_spread_de=spread, data_category="external",
                             white_found=bool(wref.get("found")), white_clipped=bool(wref.get("clipped")),
                             white_L=float(rgb8_to_lab(np.array(wref["rgb"]))[0]) if wref.get("found") else np.nan,
                             L_wb=wb_lab[0], a_wb=wb_lab[1], b_wb=wb_lab[2],
                             sensor_profile="silk-ink-glucose-patch-castelblanco"))
    df = pd.DataFrame(rows).sort_values(["glucose_mgdl", "pad"]).reset_index(drop=True)
    blank = df.loc[df.glucose_mgdl == 0, ["L", "a", "b"]].mean().to_numpy()
    df["de_blank"] = delta_e2000(df[["L", "a", "b"]].to_numpy(), blank)
    blank_wb = df.loc[df.glucose_mgdl == 0, ["L_wb", "a_wb", "b_wb"]].mean().to_numpy()
    df["de_blank_wb"] = (delta_e2000(df[["L_wb", "a_wb", "b_wb"]].to_numpy(), blank_wb)
                         if np.all(np.isfinite(blank_wb)) else np.nan)
    return df


def _spearman(x, y) -> float:
    return float(pd.Series(x).rank().corr(pd.Series(y).rank()))


def _fit_curve(c: np.ndarray, f: np.ndarray):
    """feature = α + β·log10(c + 1): monotone, defined at c = 0, invertible."""
    X = np.c_[np.ones_like(c), np.log10(c + 1)]
    coef, *_ = np.linalg.lstsq(X, f, rcond=None)
    return coef


def _invert(coef, f: np.ndarray) -> np.ndarray:
    if abs(coef[1]) < 1e-9:
        return np.full_like(f, np.nan)
    return np.clip(10 ** ((f - coef[0]) / coef[1]) - 1, 0, None)


def loco(df: pd.DataFrame, feature: str) -> pd.DataFrame:
    """Leave one concentration level out; level-mean prediction from the held-out pads."""
    out = []
    df = df[np.isfinite(df[feature])]
    levels = sorted(df.glucose_mgdl.unique())
    for lv in levels:
        tr, te = df[df.glucose_mgdl != lv], df[df.glucose_mgdl == lv]
        coef = _fit_curve(tr.glucose_mgdl.to_numpy(), tr[feature].to_numpy())
        pred = np.minimum(_invert(coef, te[feature].to_numpy()), 10 * levels[-1])  # cap runaway inversions
        out.append(dict(feature=feature, glucose_mgdl=lv, extrapolation=lv in (levels[0], levels[-1]),
                        pred_mean=float(np.mean(pred)), abs_err=float(abs(np.mean(pred) - lv)),
                        pad_abs_err=float(np.mean(np.abs(pred - lv)))))
    return pd.DataFrame(out)


def lod_estimate(df: pd.DataFrame, feature: str, low_max: float = 16.0) -> dict:
    """IUPAC-style LOD = 3.3·σ_blank / slope, slope from a straight line on levels ≤ low_max mg/dL.
    σ_blank is the SD of 3 pads in ONE photo, so this is a rough, optimistic figure."""
    low = df[df.glucose_mgdl <= low_max]
    slope = float(np.polyfit(low.glucose_mgdl, low[feature], 1)[0])
    sd_blank = float(df.loc[df.glucose_mgdl == 0, feature].std(ddof=1))
    return dict(feature=feature, slope_per_mgdl=slope, sd_blank=sd_blank,
                lod_mgdl=float(3.3 * sd_blank / abs(slope)) if slope else None, n_blank_pads=3)


def zero_shot(df: pd.DataFrame, models_dir: Path | None = None) -> dict:
    """Negative control: our GOx dipstick model applied to a different chemistry."""
    try:
        from backend.inference.predictor import MODELS, predict_from_lab
    except Exception as e:  # pragma: no cover
        return {"available": False, "reason": str(e)}
    md = models_dir or MODELS
    if not (Path(md) / "registry.json").exists():
        return {"available": False, "reason": "no registered models (run make train)"}
    statuses, ests = [], []
    for lab in df[["L", "a", "b"]].to_numpy():
        r = predict_from_lab(lab, models_dir=md, calibrated=False)
        statuses.append(r["status"])
        ests.append(r.get("estimate_mgdl"))
    counts = pd.Series(statuses).value_counts().to_dict()
    return {"available": True, "n": len(statuses), "status_counts": counts,
            "estimates_mgdl": ests, "refused_all": all(s != "ok" for s in statuses)}


def authors_results(raw: Path = RAW) -> list[dict]:
    """Recompute MAE from the authors' published prediction tables (targets × 100 = mg/dL)."""
    res = []
    for f in sorted((raw / "AI_model_reg_results").glob("*/*glucose*.csv")):
        d = pd.read_csv(f)
        pcol = [c for c in d.columns if c.startswith("pred_array")][0]
        t, p = d.target_array_real.to_numpy() * 100, d[pcol].to_numpy() * 100
        err = np.abs(p - t)
        per = pd.DataFrame({"t": np.round(t, 1), "e": err}).groupby("t").e.mean().round(2)
        res.append(dict(run=f.parent.name, n=len(d), mae_mgdl=round(float(err.mean()), 2),
                        rmse_mgdl=round(float(np.sqrt((err**2).mean())), 2),
                        mae_by_level={str(k): float(v) for k, v in per.items()}))
    return res


def run(raw: Path = RAW, out: Path = OUT, models_dir: Path | None = None) -> dict:
    pkl = next((raw / "sensor_characterization" / "2024_glucose_ref").glob("*.pkl"), None)
    if pkl is None:
        raise FileNotFoundError(f"glucose pixel pickle not found under {raw}; see docs/research/datasets.md")
    df = pad_table(safe_load_pickle(pkl), pkl.parent / "images")
    levels = df.groupby("glucose_mgdl").agg(
        R=("R", "mean"), G=("G", "mean"), B=("B", "mean"),
        L=("L", "mean"), a=("a", "mean"), b=("b", "mean"), de_blank=("de_blank", "mean"),
        de_blank_sd=("de_blank", "std"), pixel_spread_de=("pixel_spread_de", "mean")).reset_index()
    step = [None] + [float(delta_e2000(levels.loc[i - 1, ["L", "a", "b"]].to_numpy(float),
                                        levels.loc[i, ["L", "a", "b"]].to_numpy(float)))
                     for i in range(1, len(levels))]
    levels["de_step_from_previous"] = step
    levels[["R", "G", "B"]] = levels[["R", "G", "B"]].round()
    feats = ["de_blank", "a", "L", "b", "G"]
    wb_feats = ["de_blank_wb", "a_wb", "L_wb"] if df.L_wb.notna().any() else []
    lo = pd.concat([loco(df, f) for f in feats + wb_feats])
    summary = {
        "source": CITATION, "data_category": "external",
        "sensor_profile": "silk-ink-glucose-patch-castelblanco",
        "note": "Uncalibrated smartphone photos (no colour card); one photo per level, so photo-to-photo "
                "lighting is confounded with concentration.",
        "n_pads": int(len(df)), "levels_mgdl": sorted(df.glucose_mgdl.unique().tolist()),
        "levels": json.loads(levels.round(3).to_json(orient="records")),
        "spearman": {f: round(_spearman(df.glucose_mgdl, df[f]), 3) for f in feats + wb_feats},
        "white_reference": {str(r.glucose_mgdl): {"L": None if np.isnan(r.white_L) else round(r.white_L, 1),
                                                  "clipped": bool(r.white_clipped)}
                            for r in df.drop_duplicates("glucose_mgdl").itertuples()},
        "loco": {f: {"mae_interior_mgdl": round(float(g[~g.extrapolation].abs_err.mean()), 2),
                     "mae_all_mgdl": round(float(g.abs_err.mean()), 2),
                     "by_level": json.loads(g.round(2).to_json(orient="records"))}
                 for f, g in lo.groupby("feature")},
        "lod": [lod_estimate(df, f) for f in ("de_blank", "a", "G")],
        "zero_shot_gox_model": zero_shot(df, models_dir),
        "authors_results": authors_results(raw) if (raw / "AI_model_reg_results").exists() else [],
    }
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "pads.csv", index=False)
    (out / "summary.json").write_text(json.dumps(summary, indent=1, default=float))
    return summary


if __name__ == "__main__":
    s = run()
    print(json.dumps({k: s[k] for k in ("spearman", "lod", "zero_shot_gox_model")}, indent=1, default=float))
    for f, v in s["loco"].items():
        print(f, v["mae_interior_mgdl"], v["mae_all_mgdl"])
    for lv in s["levels"]:
        print(lv)
    for r in s["authors_results"]:
        print(r["run"], r["mae_mgdl"])
