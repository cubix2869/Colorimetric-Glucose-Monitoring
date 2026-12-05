"""Conditional (per-band) coverage of the conformal prediction intervals.

Marginal coverage can be 90 % while low concentrations are under-covered and high ones over-covered.
This repeats the registry's outer grouped validation and reports coverage and width per band.

    python -m ml.evaluation.conditional_coverage   # writes data/processed/conditional_coverage.json
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from joblib import Parallel, delayed

from ml.training.baseline import load_table
from ml.training.compare import grouped_folds
from ml.training.logmodel import LogModel
from ml.training.register import FEATURES, SEED, conformal_quantiles, interval, mondrian_quantiles

BANDS = [(0, 250), (250, 1000), (1000, 2000), (2000, np.inf)]
OUT = Path(__file__).resolve().parents[2] / "data" / "processed" / "conditional_coverage.json"


def _one(kind: str, X, y, groups, r: int, level: float, mondrian: bool):
    lo, hi = np.empty(len(y)), np.empty(len(y))
    for tr, te in grouped_folds(groups, 5, np.random.default_rng(SEED + 100 + r)):
        q, sc, mu = conformal_quantiles(kind, X[tr], y[tr], groups[tr], n_folds=5, seed=SEED + r, return_mu=True)
        m = LogModel(kind).fit(X[tr], y[tr])
        qq = (mondrian_quantiles(sc, mu, q), level) if mondrian else q[str(level)]
        _, lo[te], hi[te] = interval(m, X[te], qq)
    return lo, hi


def run(level: float = 0.9, repeats: int = 3) -> dict:
    df = load_table()
    X, y = df[FEATURES].to_numpy(), df.glucose_mgdl.to_numpy()
    out = {"level": level, "repeats": repeats, "scheme": "outer grouped-by-concentration 5-fold", "models": {}}
    for kind, mondrian in [(k, mo) for k in ("gp", "gp-trend", "extratrees", "rf-original") for mo in (False, True)]:
        res = Parallel(n_jobs=-1)(delayed(_one)(kind, X, y, y.copy(), r, level, mondrian) for r in range(repeats))
        bands = {}
        for a, b in BANDS:
            m = (y >= a) & (y < b)
            cov = [float(np.mean((lo[m] <= y[m]) & (y[m] <= hi[m]))) for lo, hi in res]
            wid = [float(np.median((hi[m] - lo[m]) / y[m]) * 100) for lo, hi in res]
            bands[f"{a}-{b if np.isfinite(b) else 'inf'}"] = {"n": int(m.sum()), "coverage": float(np.mean(cov)),
                                                              "median_relative_width_pct": float(np.mean(wid))}
        overall = float(np.mean([np.mean((lo <= y) & (y <= hi)) for lo, hi in res]))
        out["models"][f"{kind}{' (mondrian)' if mondrian else ''}"] = {"overall_coverage": overall, "bands": bands}
    return out


def main() -> None:
    res = run()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
