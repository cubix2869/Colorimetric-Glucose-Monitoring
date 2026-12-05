"""Regression metrics for analytical calibration models.

R^2 alone is misleading for a 62.5-3500 mg/dL range: it is dominated by the
high-concentration samples. We therefore always report absolute and relative
errors, bias and concentration-band breakdowns.

The "within +/-15% (or 15 mg/dL)" figures borrow the *shape* of the ISO 15197:2013
blood-glucose-meter accuracy criterion purely as a familiar yardstick. These are
aqueous-solution strip measurements, not blood glucose, and no ISO compliance is
implied.
"""
from __future__ import annotations

import numpy as np

BANDS = [(0, 250), (250, 1000), (1000, 2000), (2000, np.inf)]


def regression_report(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    y_true = np.asarray(y_true, float)
    y_pred = np.asarray(y_pred, float)
    err = y_pred - y_true
    ae = np.abs(err)
    ss_res = float(np.sum(err**2))
    ss_tot = float(np.sum((y_true - y_true.mean()) ** 2))
    rel = ae / y_true
    # ISO-15197-shaped yardstick: within 15 mg/dL below 100 mg/dL, else within 15 %.
    within15 = np.where(y_true < 100, ae <= 15, rel <= 0.15)
    out = {
        "n": int(len(y_true)),
        "r2": 1 - ss_res / ss_tot if ss_tot > 0 else float("nan"),
        "mae": float(ae.mean()),
        "rmse": float(np.sqrt(np.mean(err**2))),
        "mse": float(np.mean(err**2)),
        "median_ae": float(np.median(ae)),
        "bias": float(err.mean()),
        "mard_pct": float(100 * rel.mean()),
        "median_ard_pct": float(100 * np.median(rel)),
        "within_15pct_pct": float(100 * within15.mean()),
        "within_20pct_pct": float(100 * (rel <= 0.20).mean()),
        "bands": {},
    }
    for lo, hi in BANDS:
        m = (y_true >= lo) & (y_true < hi)
        if m.sum() == 0:
            continue
        key = f"{int(lo)}-{'inf' if np.isinf(hi) else int(hi)}"
        out["bands"][key] = {
            "n": int(m.sum()),
            "mae": float(ae[m].mean()),
            "mard_pct": float(100 * rel[m].mean()),
            "bias": float(err[m].mean()),
        }
    return out


def interval_report(y_true: np.ndarray, lo: np.ndarray, hi: np.ndarray, nominal: float) -> dict:
    y_true = np.asarray(y_true, float)
    covered = (y_true >= lo) & (y_true <= hi)
    width = hi - lo
    return {
        "nominal_coverage": nominal,
        "empirical_coverage": float(covered.mean()),
        "mean_width": float(width.mean()),
        "median_relative_width_pct": float(100 * np.median(width / y_true)),
    }
