"""Systematic model comparison on the original strip dataset.

Evaluation schemes (all seeded):
  random_kfold      5-fold CV repeated 5x (comparable to the original random splits)
  grouped_conc      5-fold CV repeated 5x where all replicates of the same nominal
                    concentration stay in the same fold (stricter; prevents a strip
                    being "predicted" by its own replicate)
  extrap_high       train < 2000 mg/dL, test >= 2000 mg/dL (range hold-out)
  extrap_low        train >= 250 mg/dL, test < 250 mg/dL (range hold-out)
Tuned models use nested CV: an inner 3-fold grid search inside every outer fold.

Outputs data/processed/model_comparison.json and .csv plus figures in
reports/generated/.
"""
from __future__ import annotations

import json
import time
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import TransformedTargetRegressor
from sklearn.cross_decomposition import PLSRegression
from sklearn.ensemble import ExtraTreesRegressor, GradientBoostingRegressor, RandomForestRegressor
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import RBF, ConstantKernel, WhiteKernel
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.model_selection import GridSearchCV, KFold
from sklearn.neighbors import KNeighborsRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler
from sklearn.svm import SVR

from ml.calibration.models import FourPLInverse, IsotonicOnFeature
from ml.evaluation.metrics import regression_report
from ml.preprocessing.features import FEATURE_SETS, features_from_df
from ml.training.baseline import load_table

REPO = Path(__file__).resolve().parents[2]
PROCESSED = REPO / "data" / "processed"
FIG_DIR = REPO / "reports" / "generated"
SEED = 20261205
N_REPEATS = 5

warnings.filterwarnings("ignore")


def exp10(x):
    return np.power(10.0, x)


def log_target(est):
    return TransformedTargetRegressor(regressor=est, func=np.log10, inverse_func=exp10, check_inverse=False)


@dataclass
class Candidate:
    name: str
    feature_set: str
    make: Callable[[], object]
    target: str = "log"  # documented only; the factory applies the transform
    tuned: bool = False


def _maybe_boosters() -> list[Candidate]:
    out = []
    try:
        from xgboost import XGBRegressor

        out.append(
            Candidate(
                "XGBoost",
                "lab",
                lambda: log_target(
                    XGBRegressor(n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8,
                                 random_state=SEED, n_jobs=1, verbosity=0)
                ),
            )
        )
    except Exception:  # pragma: no cover
        pass
    try:
        from lightgbm import LGBMRegressor

        out.append(
            Candidate(
                "LightGBM",
                "lab",
                lambda: log_target(
                    LGBMRegressor(n_estimators=300, num_leaves=8, learning_rate=0.05, min_child_samples=5,
                                  random_state=SEED, n_jobs=1, verbose=-1)
                ),
            )
        )
    except Exception:  # pragma: no cover
        pass
    return out


def candidates() -> list[Candidate]:
    gp_kernel = ConstantKernel(1.0) * RBF(length_scale=np.ones(3)) + WhiteKernel(0.01)
    gp_kernel5 = ConstantKernel(1.0) * RBF(length_scale=np.ones(5)) + WhiteKernel(0.01)
    c = [
        Candidate("RF original (raw target)", "lab",
                  lambda: RandomForestRegressor(n_estimators=50, max_depth=5, random_state=41), target="raw"),
        Candidate("Linear (raw target)", "lab", lambda: make_pipeline(StandardScaler(), LinearRegression()), target="raw"),
        Candidate("Linear", "lab", lambda: log_target(make_pipeline(StandardScaler(), LinearRegression()))),
        Candidate("Polynomial deg2 + Ridge", "lab",
                  lambda: log_target(make_pipeline(StandardScaler(), PolynomialFeatures(2), Ridge(alpha=1.0)))),
        Candidate("Ridge (tuned)", "full",
                  lambda: log_target(GridSearchCV(make_pipeline(StandardScaler(), Ridge()),
                                                  {"ridge__alpha": [0.01, 0.1, 1, 10]}, cv=3)), tuned=True),
        Candidate("PLS (tuned)", "full",
                  lambda: log_target(GridSearchCV(make_pipeline(StandardScaler(), PLSRegression()),
                                                  {"plsregression__n_components": [1, 2, 3]}, cv=3)), tuned=True),
        Candidate("KNN (tuned)", "lab",
                  lambda: log_target(GridSearchCV(make_pipeline(StandardScaler(), KNeighborsRegressor()),
                                                  {"kneighborsregressor__n_neighbors": [3, 5, 8, 12],
                                                   "kneighborsregressor__weights": ["uniform", "distance"]}, cv=3)),
                  tuned=True),
        Candidate("RF original params", "lab",
                  lambda: log_target(RandomForestRegressor(n_estimators=50, max_depth=5, random_state=41))),
        Candidate("RF (tuned)", "lab",
                  lambda: log_target(GridSearchCV(RandomForestRegressor(n_estimators=100, random_state=SEED),
                                                  {"max_depth": [3, 5, None], "min_samples_leaf": [1, 3, 6]},
                                                  cv=3)), tuned=True),
        Candidate("Extra Trees (tuned)", "lab",
                  lambda: log_target(GridSearchCV(ExtraTreesRegressor(n_estimators=100, random_state=SEED),
                                                  {"max_depth": [3, 5, None], "min_samples_leaf": [1, 3, 6]},
                                                  cv=3)), tuned=True),
        Candidate("Gradient Boosting (tuned)", "lab",
                  lambda: log_target(GridSearchCV(GradientBoostingRegressor(random_state=SEED),
                                                  {"n_estimators": [150], "max_depth": [2, 3],
                                                   "learning_rate": [0.05, 0.1]}, cv=3)), tuned=True),
        Candidate("SVR RBF (tuned)", "lab",
                  lambda: log_target(GridSearchCV(make_pipeline(StandardScaler(), SVR()),
                                                  {"svr__C": [1, 10, 100], "svr__epsilon": [0.01, 0.05, 0.1],
                                                   "svr__gamma": ["scale", 0.1]}, cv=3)), tuned=True),
        Candidate("Gaussian Process", "lab",
                  lambda: log_target(make_pipeline(StandardScaler(),
                                                   GaussianProcessRegressor(gp_kernel, normalize_y=True,
                                                                            n_restarts_optimizer=2,
                                                                            random_state=SEED)))),
        Candidate("Gaussian Process (L,a,b,C,h)", "lab_lch",
                  lambda: log_target(make_pipeline(StandardScaler(),
                                                   GaussianProcessRegressor(gp_kernel5, normalize_y=True,
                                                                            n_restarts_optimizer=2,
                                                                            random_state=SEED)))),
        Candidate("4PL inverse on hue angle", "hue_only", lambda: FourPLInverse()),
        Candidate("Isotonic on hue angle", "hue_only", lambda: IsotonicOnFeature()),
    ]
    c += _maybe_boosters()
    return c


def grouped_folds(groups: np.ndarray, n_splits: int, rng: np.random.Generator):
    uniq = np.unique(groups)
    perm = rng.permutation(uniq)
    fold_of = {g: i % n_splits for i, g in enumerate(perm)}
    f = np.array([fold_of[g] for g in groups])
    for k in range(n_splits):
        yield np.where(f != k)[0], np.where(f == k)[0]


def oof_predictions(model_factory, X, y, scheme: str, repeat: int, groups=None) -> np.ndarray:
    pred = np.full(len(y), np.nan)
    if scheme == "random_kfold":
        splitter = KFold(5, shuffle=True, random_state=SEED + repeat).split(X)
    elif scheme == "grouped_conc":
        splitter = grouped_folds(groups, 5, np.random.default_rng(SEED + repeat))
    else:
        raise ValueError(scheme)
    for tr, te in splitter:
        m = model_factory()
        m.fit(X[tr], y[tr])
        pred[te] = np.ravel(m.predict(X[te]))
    return pred


def summarise(reports: list[dict]) -> dict:
    keys = ["r2", "mae", "rmse", "median_ae", "bias", "mard_pct", "within_15pct_pct"]
    out = {}
    for k in keys:
        v = np.array([r[k] for r in reports])
        out[k] = float(v.mean())
        out[k + "_sd"] = float(v.std(ddof=1)) if len(v) > 1 else 0.0
    bands = {}
    for b in reports[0]["bands"]:
        bands[b] = {
            "n": reports[0]["bands"][b]["n"],
            "mae": float(np.mean([r["bands"][b]["mae"] for r in reports])),
            "mard_pct": float(np.mean([r["bands"][b]["mard_pct"] for r in reports])),
        }
    out["bands"] = bands
    return out


def evaluate_candidate(cand: Candidate, feats: pd.DataFrame, y: np.ndarray, groups: np.ndarray,
                       n_repeats: int) -> tuple[str, dict, dict]:
    X = feats[FEATURE_SETS[cand.feature_set]].to_numpy()
    t0 = time.time()
    entry = {"feature_set": cand.feature_set, "features": FEATURE_SETS[cand.feature_set],
             "target": cand.target, "nested_cv": cand.tuned}
    oof = {}
    for scheme in ["random_kfold", "grouped_conc"]:
        reps = []
        for r in range(n_repeats):
            p = oof_predictions(cand.make, X, y, scheme, r, groups)
            reps.append(regression_report(y, p))
            if r == 0:
                oof[(cand.name, scheme)] = p
        entry[scheme] = summarise(reps)
    for scheme, train_mask in [("extrap_high", y < 2000), ("extrap_low", y >= 250)]:
        m = cand.make()
        m.fit(X[train_mask], y[train_mask])
        p = np.ravel(m.predict(X[~train_mask]))
        rep = regression_report(y[~train_mask], p)
        rep.pop("bands")
        entry[scheme] = rep
    entry["seconds"] = round(time.time() - t0, 1)
    return cand.name, entry, oof


def run(n_repeats: int = N_REPEATS, only: list[str] | None = None, n_jobs: int = -1) -> tuple[dict, dict, np.ndarray]:
    from joblib import Parallel, delayed

    df = load_table()
    feats = features_from_df(df)
    y = df.glucose_mgdl.to_numpy()
    groups = df.glucose_mgdl.to_numpy()
    cands = [c for c in candidates() if not only or c.name in only]
    # Expensive nested-CV candidates first so the pool stays busy.
    cands.sort(key=lambda c: not c.tuned)
    out = Parallel(n_jobs=n_jobs, verbose=0)(
        delayed(evaluate_candidate)(c, feats, y, groups, n_repeats) for c in cands
    )
    results, oof_store = {}, {}
    for name, entry, oof in out:
        results[name] = entry
        oof_store.update(oof)
        g = entry["grouped_conc"]
        print(f"{name:34s} grouped MAE {g['mae']:7.1f}  MARD {g['mard_pct']:5.1f}%  R2 {g['r2']:.3f}  "
              f"({entry['seconds']}s)", flush=True)
    return {"seed": SEED, "n_repeats": n_repeats, "n_samples": int(len(y)), "results": results}, oof_store, y


def make_figures(summary: dict, oof_store: dict, y: np.ndarray) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    FIG_DIR.mkdir(parents=True, exist_ok=True)
    res = summary["results"]
    names = sorted(res, key=lambda n: res[n]["grouped_conc"]["mard_pct"])
    fig, ax = plt.subplots(figsize=(8, 0.35 * len(names) + 1.5))
    ax.barh(names[::-1], [res[n]["grouped_conc"]["mard_pct"] for n in names[::-1]], color="#2f6f73")
    ax.set_xlabel("Mean absolute relative difference (%) — grouped 5-fold CV, 5 repeats")
    ax.set_title("Model comparison (original 132 strips)")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "model_comparison_mard.png", dpi=150)
    plt.close(fig)

    top = names[:3] + ["RF original (raw target)"]
    fig, axes = plt.subplots(1, len(top), figsize=(4.2 * len(top), 4), sharex=True, sharey=True)
    for ax, n in zip(axes, top):
        p = oof_store[(n, "grouped_conc")]
        ax.loglog(y, p, "o", ms=3.5, alpha=0.7, color="#1d3557")
        ax.plot([50, 4000], [50, 4000], "--", color="#999")
        ax.set_title(n, fontsize=9)
        ax.set_xlabel("Actual (mg/dL)")
    axes[0].set_ylabel("Predicted out-of-fold (mg/dL)")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "pred_vs_actual_top.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4))
    for n in top[:2] + ["RF original (raw target)"]:
        p = oof_store[(n, "grouped_conc")]
        ax.semilogx(y, 100 * (p - y) / y, "o", ms=3.5, alpha=0.6, label=n)
    ax.axhline(0, color="#999")
    ax.set_xlabel("Actual (mg/dL)")
    ax.set_ylabel("Relative error (%)")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "relative_residuals.png", dpi=150)
    plt.close(fig)


def main(n_repeats: int = N_REPEATS) -> dict:
    summary, oof, y = run(n_repeats)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    (PROCESSED / "model_comparison.json").write_text(json.dumps(summary, indent=2))
    rows = []
    for n, e in summary["results"].items():
        rows.append({
            "model": n, "features": e["feature_set"], "target": e["target"], "nested_cv": e["nested_cv"],
            **{f"random_{k}": e["random_kfold"][k] for k in ["r2", "mae", "rmse", "mard_pct"]},
            **{f"grouped_{k}": e["grouped_conc"][k] for k in ["r2", "mae", "rmse", "mard_pct", "within_15pct_pct"]},
            "extrap_high_mard": e["extrap_high"]["mard_pct"], "extrap_low_mard": e["extrap_low"]["mard_pct"],
        })
    pd.DataFrame(rows).sort_values("grouped_mard_pct").to_csv(PROCESSED / "model_comparison.csv", index=False)
    pd.DataFrame({"y": y, **{f"{k[0]}|{k[1]}": v for k, v in oof.items()}}).to_csv(
        PROCESSED / "oof_predictions.csv", index=False)
    make_figures(summary, oof, y)
    return summary


if __name__ == "__main__":
    main()
