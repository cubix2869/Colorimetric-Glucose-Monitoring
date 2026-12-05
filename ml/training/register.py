"""Train, validate and register deployable models for the original GOx strip profile.

Registered models (sensor profile gox-dipstick-yellow-green-v1):
  gox-v1-gp           Gaussian process on (L*, a*, b*), log10 target. Primary model:
                      smooth, small, carries its own predictive variance and is
                      exactly portable to the browser.
  gox-v1-extratrees   Extra Trees (tuned on grouped CV), log10 target.
  gox-v1-rf-original  The original notebook model (raw target), kept as a baseline.

Uncertainty: cross-conformal prediction intervals in log10 space. Scores are
computed out-of-fold (grouped by nominal concentration) and, for the GP,
normalised by the GP's predictive standard deviation. Empirical coverage is
checked with an outer grouped cross-validation (the conformal quantile is
re-estimated inside every outer training fold), so the reported coverage is
honest for this dataset. It is NOT a guarantee for other cameras, lighting,
strip lots or sample matrices (exchangeability does not hold there).
"""
from __future__ import annotations

import hashlib
import json
import pickle
import time
from pathlib import Path

import joblib
import numpy as np

from backend.inference.domain import DomainModel
from ml.evaluation.metrics import interval_report, regression_report
from ml.preprocessing.features import FEATURE_VERSION
from ml.training.baseline import load_table
from ml.training.compare import grouped_folds
from ml.training.logmodel import LogModel

REPO = Path(__file__).resolve().parents[2]
MODELS = REPO / "models"
SEED = 20261205
LEVELS = (0.8, 0.9, 0.95)
DEFAULT_MODEL = "gox-v1-gp-trend"  # see EXPERIMENTS E11
SENSOR_PROFILE = "gox-dipstick-yellow-green-v1"
FEATURES = ["L", "a", "b"]


def _scores(model: LogModel, X, y) -> np.ndarray:
    mu, sd = model.predict_log(X)
    r = np.abs(np.log10(y) - mu)
    return r / sd if sd is not None else r


# Mondrian (binned) conformal: bins on the PREDICTED concentration, so the bin is known at
# prediction time. Coverage then holds within each bin, not only on average.
MONDRIAN_EDGES_MGDL = (250.0, 1000.0)
MONDRIAN_MIN_SCORES = 10


def _q(scores: np.ndarray, lvl: float) -> float:
    n = len(scores)
    k = min(n, int(np.ceil((n + 1) * lvl)))
    return float(np.sort(scores)[k - 1])


def conformal_quantiles(kind: str, X, y, groups, n_folds=10, seed=SEED, return_mu=False):
    scores, mu_oof = np.empty(len(y)), np.empty(len(y))
    for tr, te in grouped_folds(groups, n_folds, np.random.default_rng(seed)):
        m = LogModel(kind).fit(X[tr], y[tr])
        scores[te] = _scores(m, X[te], y[te])
        mu_oof[te] = m.predict_log(X[te])[0]
    q = {str(lvl): _q(scores, lvl) for lvl in LEVELS}
    if return_mu:
        return q, scores, mu_oof
    return q, scores


def mondrian_quantiles(scores: np.ndarray, mu_log10: np.ndarray, global_q: dict) -> dict:
    """Per-bin quantiles; a bin with too few calibration scores falls back to the global quantile."""
    b = np.digitize(10 ** mu_log10, MONDRIAN_EDGES_MGDL)
    out = {"edges_mgdl": list(MONDRIAN_EDGES_MGDL), "n_per_bin": [int((b == i).sum()) for i in range(3)], "q": {}}
    for lvl in LEVELS:
        out["q"][str(lvl)] = [
            max(_q(scores[b == i], lvl), 0.0) if (b == i).sum() >= MONDRIAN_MIN_SCORES else global_q[str(lvl)]
            for i in range(3)
        ]
    return out


def interval(model: LogModel, X, q):
    """q: a float (global quantile) or (mondrian_dict, level) for binned quantiles."""
    mu, sd = model.predict_log(X)
    if isinstance(q, tuple):
        mq, lvl = q
        qv = np.asarray(mq["q"][str(lvl)])[np.digitize(10 ** mu, mq["edges_mgdl"])]
    else:
        qv = q
    half = qv * sd if sd is not None else qv
    return 10 ** mu, 10 ** (mu - half), 10 ** (mu + half)


BAND_EDGES = [(0.0, 250.0), (250.0, 1000.0), (1000.0, 2000.0), (2000.0, np.inf)]


def _band_name(a: float, b: float) -> str:
    return f"{a:g}-{b:g}" if np.isfinite(b) else f"{a:g}-inf"


def outer_validation(kind: str, X, y, groups, repeats: int = 3) -> dict:
    """Outer grouped 5-fold CV: point metrics + interval coverage with inner-estimated quantiles."""
    reports, cover = [], {str(lv): [] for lv in LEVELS}
    widths = {str(lv): [] for lv in LEVELS}
    band_cover = {str(lv): {_band_name(a, b): [] for a, b in BAND_EDGES} for lv in LEVELS}
    for r in range(repeats):
        pred = np.empty(len(y))
        lo = {str(lv): np.empty(len(y)) for lv in LEVELS}
        hi = {str(lv): np.empty(len(y)) for lv in LEVELS}
        for tr, te in grouped_folds(groups, 5, np.random.default_rng(SEED + 100 + r)):
            q, _ = conformal_quantiles(kind, X[tr], y[tr], groups[tr], n_folds=5, seed=SEED + r)
            m = LogModel(kind).fit(X[tr], y[tr])
            for lv in LEVELS:
                p, l, h = interval(m, X[te], q[str(lv)])
                pred[te], lo[str(lv)][te], hi[str(lv)][te] = p, l, h
        reports.append(regression_report(y, pred))
        for lv in LEVELS:
            for a, b in BAND_EDGES:
                m = (y >= a) & (y < b)
                band_cover[str(lv)][_band_name(a, b)].append(
                    float(np.mean((lo[str(lv)][m] <= y[m]) & (y[m] <= hi[str(lv)][m]))))
            ir = interval_report(y, lo[str(lv)], hi[str(lv)], lv)
            cover[str(lv)].append(ir["empirical_coverage"])
            widths[str(lv)].append(ir["median_relative_width_pct"])
    keys = ["r2", "mae", "rmse", "median_ae", "bias", "mard_pct", "within_15pct_pct"]
    return {
        "scheme": f"grouped-by-concentration 5-fold x {repeats}",
        **{k: float(np.mean([rp[k] for rp in reports])) for k in keys},
        "bands": {b: {kk: float(np.mean([rp["bands"][b][kk] for rp in reports])) for kk in ("mae", "mard_pct")}
                  for b in reports[0]["bands"]},
        "interval_coverage": {lv: float(np.mean(v)) for lv, v in cover.items()},
        # Conditional coverage per true-concentration band (marginal coverage can hide gaps).
        "interval_coverage_by_band": {lv: {bn: float(np.mean(v)) for bn, v in d.items()} for lv, d in band_cover.items()},
        "interval_median_relative_width_pct": {lv: float(np.mean(v)) for lv, v in widths.items()},
    }


def range_holdout(kind: str, X, y) -> dict:
    """Extrapolation check: train on part of the range, test beyond it (MARD %)."""
    out = {}
    for name, train in (("train_lt_2000_test_ge_2000", y < 2000), ("train_ge_250_test_lt_250", y >= 250)):
        m = LogModel(kind).fit(X[train], y[train])
        p = 10 ** m.predict_log(X[~train])[0]
        out[name] = float(np.mean(np.abs(p - y[~train]) / y[~train]) * 100)
    return out


def export_portable(model: LogModel) -> dict:
    """JSON export consumed by the TypeScript engine (apps/web/src/engine/model.ts)."""
    if model.kind in ("gp", "gp-trend"):
        est = model.est
        k = est.kernel_
        const = float(k.k1.k1.constant_value)
        ls = np.atleast_1d(k.k1.k2.length_scale).astype(float)
        return {
            "type": "gp-rbf",
            "scaler_mean": model.scaler.mean_.tolist(),
            "scaler_scale": model.scaler.scale_.tolist(),
            "X_train": est.X_train_.tolist(),
            "alpha": est.alpha_.ravel().tolist(),
            "L": est.L_.tolist(),
            "constant": const,
            "length_scale": ls.tolist(),
            "white_noise": float(k.k2.noise_level),
            "y_mean": float(np.ravel(est._y_train_mean)[0]),
            "y_std": float(np.ravel(est._y_train_std)[0]),
            "target": "log10_mgdl",
            # Linear trend in standardised-feature space (gp-trend only): mu = trend(x) + GP(x).
            "trend": ({"coef": model.trend.coef_.tolist(), "intercept": float(model.trend.intercept_)}
                      if model.kind == "gp-trend" else None),
        }
    trees = []
    for t in model.est.estimators_:
        tr = t.tree_
        trees.append({
            "left": tr.children_left.tolist(), "right": tr.children_right.tolist(),
            "feature": tr.feature.tolist(), "threshold": np.round(tr.threshold, 8).tolist(),
            "value": np.round(tr.value.ravel(), 8).tolist(),
        })
    return {"type": "forest", "target": "log10_mgdl" if model.kind == "extratrees" else "mgdl", "trees": trees}


def try_onnx(model: LogModel, path: Path) -> dict:
    if model.kind in ("gp", "gp-trend"):
        return {"onnx": None, "reason": "GP exported as portable JSON (exact); ONNX not needed"}
    try:
        import onnxruntime as ort
        from skl2onnx import to_onnx

        X0 = np.zeros((1, 3), np.float32)
        onx = to_onnx(model.est, X0, target_opset=17)
        path.write_bytes(onx.SerializeToString())
        sess = ort.InferenceSession(str(path))
        return {"onnx": path.name, "bytes": path.stat().st_size, "session_inputs": [i.name for i in sess.get_inputs()]}
    except Exception as e:  # pragma: no cover - optional dependency
        return {"onnx": None, "reason": f"{type(e).__name__}: {e}"}


def main() -> dict:
    df = load_table()
    X = df[FEATURES].to_numpy()
    y = df.glucose_mgdl.to_numpy()
    groups = y.copy()
    data_hash = hashlib.sha256(df[["glucose_mgdl", "R", "G", "B"]].to_csv(index=False).encode()).hexdigest()
    domain = DomainModel.fit(X)
    registry = []
    for kind, mid, desc in [
        ("gp", "gox-v1-gp", "Gaussian process (RBF-ARD + white noise) on L*a*b*, log10 target"),
        ("gp-trend", "gox-v1-gp-trend", "Linear trend in log10 concentration + Gaussian process on the residuals, on L*a*b*"),
        ("extratrees", "gox-v1-extratrees", "Extra Trees (300 trees, min_samples_leaf=3) on L*a*b*, log10 target"),
        ("rf-original", "gox-v1-rf-original", "Original notebook RandomForest(50, depth 5, rs 41), raw target"),
    ]:
        t0 = time.time()
        q, scores = conformal_quantiles(kind, X, y, groups)
        val = outer_validation(kind, X, y, groups)
        val["range_holdout_mard_pct"] = range_holdout(kind, X, y)
        model = LogModel(kind).fit(X, y)
        out = MODELS / mid
        out.mkdir(parents=True, exist_ok=True)
        joblib.dump(model, out / "model.joblib")
        portable = export_portable(model)
        (out / "portable.json").write_text(json.dumps(portable))
        onnx_info = try_onnx(model, out / "model.onnx")
        # latency
        Xs = X[:1]
        t1 = time.perf_counter()
        for _ in range(50):
            model.predict_log(Xs)
        latency_ms = (time.perf_counter() - t1) / 50 * 1000
        card = {
            "model_id": mid,
            "version": "1.0.0",
            "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "description": desc,
            "sensor_profile": SENSOR_PROFILE,
            "kind": kind,
            "features": FEATURES,
            "feature_version": FEATURE_VERSION,
            "preprocessing": "Median pad colour -> 8-bit sRGB -> CIELAB (D65, 2 deg). Inputs must be "
                             "colour-corrected to the reference conditions of the original rig.",
            "target": "glucose mg/dL in aqueous dextrose solution (sample concentration, NOT blood glucose)",
            "training_data": {"source": "original_experimental (Hasan & Song 2026)", "n": len(y),
                              "sha256_of_rgb_and_conc": data_hash},
            "validated_range_mgdl": [float(y.min()), float(y.max())],
            "conformal_quantiles": q,
            "conformal_score": "|log10 y - mu| / sigma" if kind != "rf-original" else "|log10 y - log10 mu|",
            "validation": val,
            "domain": domain.to_dict(),
            "export": {"joblib_bytes": (out / "model.joblib").stat().st_size,
                       "portable_json_bytes": (out / "portable.json").stat().st_size, **onnx_info},
            "inference_latency_ms_python": round(latency_ms, 3),
            "limitations": [
                "Trained on one strip brand/lot, one camera, one fixed lighting rig.",
                "No preparation-batch information: replicate structure could not be fully controlled.",
                "Not validated below 62.5 mg/dL: physiological tear/sweat glucose is out of range.",
                "Aqueous dextrose only; no biofluid matrix effects.",
            ],
            "train_seconds": round(time.time() - t0, 1),
        }
        (out / "card.json").write_text(json.dumps(card, indent=2))
        registry.append({k: card[k] for k in ("model_id", "version", "sensor_profile", "description")} |
                        {"mard_pct": val["mard_pct"], "mae": val["mae"], "coverage_90": val["interval_coverage"]["0.9"]})
        print(f"{mid:22s} MARD {val['mard_pct']:.1f}%  MAE {val['mae']:.0f}  cov90 "
              f"{val['interval_coverage']['0.9']:.2f}  width90 {val['interval_median_relative_width_pct']['0.9']:.0f}%"
              f"  ({card['train_seconds']}s)", flush=True)
    (MODELS / "registry.json").write_text(json.dumps({"default": DEFAULT_MODEL, "models": registry}, indent=2))
    (MODELS / "domain_train_lab.json").write_text(json.dumps({"lab": X.tolist(), "conc": y.tolist()}))
    with open(MODELS / "domain.pkl", "wb") as f:
        pickle.dump(domain, f)
    return {"models": registry}


if __name__ == "__main__":
    main()
