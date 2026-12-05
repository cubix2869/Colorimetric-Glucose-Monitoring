"""Reproduce the original Random Forest baseline from the local spreadsheet.

Original notebook (Glucose_Predictor_AI[FINAL].ipynb):
    X = df[['L*','a*','b*']]; y = df['glucose_mgdl']
    train_test_split(X, y, test_size=0.2, random_state=42)
    RandomForestRegressor(n_estimators=50, max_depth=5, random_state=41)
    -> printed  MSE 14419.42, R^2 0.985

The report also quotes an average R^2 of 0.948 over 100 random splits using
RandomForestRegressor(n_estimators=100, random_state=41) with unseeded
`random.randint` split seeds. We reproduce that protocol with a fixed list of
seeds so the number is repeatable.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split

REPO = Path(__file__).resolve().parents[2]
PROCESSED = REPO / "data" / "processed"

NOTEBOOK_MSE = 14419.42
NOTEBOOK_R2 = 0.985
REPORT_AVG_R2 = 0.948


def load_table(path: Path | None = None) -> pd.DataFrame:
    path = path or PROCESSED / "original_strips.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing; run `python -m ml.preprocessing.ingest_original` first")
    return pd.read_csv(path)


def reproduce_notebook(df: pd.DataFrame, lab_source: str = "stored") -> dict:
    """lab_source='stored' uses the spreadsheet's L*a*b* columns exactly like the notebook."""
    cols = ["L_stored", "a_stored", "b_stored"] if lab_source == "stored" else ["L", "a", "b"]
    X = df[cols].to_numpy()
    y = df["glucose_mgdl"].to_numpy()
    # The notebook read the sheet in its on-disk order; our CSV preserves that order.
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=42)
    rf = RandomForestRegressor(n_estimators=50, max_depth=5, random_state=41)
    rf.fit(X_tr, y_tr)
    pred = rf.predict(X_te)
    return {
        "lab_source": lab_source,
        "n_train": len(y_tr),
        "n_test": len(y_te),
        "mse": float(mean_squared_error(y_te, pred)),
        "rmse": float(np.sqrt(mean_squared_error(y_te, pred))),
        "mae": float(mean_absolute_error(y_te, pred)),
        "r2": float(r2_score(y_te, pred)),
        "feature_importances": dict(zip(["L*", "a*", "b*"], rf.feature_importances_.round(4).tolist(), strict=False)),
        "test_concentrations": sorted(y_te.tolist()),
    }


def reproduce_report_average(df: pd.DataFrame, n_iter: int = 100, seed: int = 2026) -> dict:
    X = df[["L_stored", "a_stored", "b_stored"]].to_numpy()
    y = df["glucose_mgdl"].to_numpy()
    rng = np.random.default_rng(seed)
    seeds = rng.integers(0, 1001, size=n_iter)
    r2s, maes = [], []
    for s in seeds:
        X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=int(s))
        rf = RandomForestRegressor(n_estimators=100, random_state=41).fit(X_tr, y_tr)
        p = rf.predict(X_te)
        r2s.append(r2_score(y_te, p))
        maes.append(mean_absolute_error(y_te, p))
    r2s = np.array(r2s)
    return {
        "protocol": "100 random 80/20 splits, RF(n_estimators=100, random_state=41)",
        "split_seed_generator": f"numpy default_rng({seed})",
        "r2_mean": float(r2s.mean()),
        "r2_std": float(r2s.std(ddof=1)),
        "r2_min": float(r2s.min()),
        "r2_max": float(r2s.max()),
        "mae_mean": float(np.mean(maes)),
    }


def main() -> dict:
    df = load_table()
    out = {
        "notebook_reported": {"mse": NOTEBOOK_MSE, "r2": NOTEBOOK_R2},
        "report_reported_avg_r2": REPORT_AVG_R2,
        "reproduced_notebook": reproduce_notebook(df, "stored"),
        "reproduced_notebook_recomputed_lab": reproduce_notebook(df, "recomputed"),
        "reproduced_report_average": reproduce_report_average(df),
    }
    PROCESSED.mkdir(parents=True, exist_ok=True)
    (PROCESSED / "baseline_reproduction.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({k: v for k, v in out.items()}, indent=2)[:3000])
    return out


if __name__ == "__main__":
    main()
