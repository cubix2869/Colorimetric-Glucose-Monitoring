"""Export data and models for the web app into apps/web/public/generated/ (gitignored).

Includes: original strip table (data category tagged), registered model cards and
portable exports, model comparison, baseline reproduction, lighting simulation,
biofluid research summaries, and parity fixtures (Python predictions on random
colours) that the TypeScript engine is tested against.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np

from ml.biofluid_models import research
from ml.training.baseline import load_table

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "apps" / "web" / "public" / "generated"
MODELS = REPO / "models"
PROCESSED = REPO / "data" / "processed"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    df = load_table()
    rows = [
        {"id": r.sample_id, "row": int(r.sheet_row), "conc": float(r.glucose_mgdl), "rgb": [int(r.R), int(r.G), int(r.B)],
         "hex": r.hex_stored, "lab": [round(r.L, 4), round(r.a, 4), round(r.b, 4)],
         "labStored": [round(r.L_stored, 4), round(r.a_stored, 4), round(r.b_stored, 4)],
         "chroma": round(r.chroma, 3), "hue": round(r.hue_deg, 3), "category": r.data_category,
         "device": r.device, "matrix": r.matrix}
        for r in df.itertuples()
    ]
    (OUT / "dataset_original.json").write_text(json.dumps({
        "data_category": "original_experimental",
        "provenance": "Hasan & Song (2026), 132 GOx strips, Canon EOS fixed rig, local spreadsheet",
        "rows": rows}))
    reg = json.loads((MODELS / "registry.json").read_text())
    (OUT / "registry.json").write_text(json.dumps(reg))
    import joblib

    rng = np.random.default_rng(0)
    lab = df[["L", "a", "b"]].to_numpy()
    probes = np.vstack([lab[rng.choice(len(lab), 20)] + rng.normal(0, 1.5, (20, 3)), lab[:5]])
    parity = {"probes": probes.round(5).tolist(), "models": {}}
    for m in reg["models"]:
        mid = m["model_id"]
        d = OUT / "models" / mid
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy(MODELS / mid / "card.json", d / "card.json")
        shutil.copy(MODELS / mid / "portable.json", d / "portable.json")
        model = joblib.load(MODELS / mid / "model.joblib")
        mu, sd = model.predict_log(probes)
        parity["models"][mid] = {"mu": mu.tolist(), "sd": None if sd is None else sd.tolist()}
    (OUT / "parity.json").write_text(json.dumps(parity))
    for name in ("model_comparison.json", "baseline_reproduction.json", "audit_original.json"):
        if (PROCESSED / name).exists():
            shutil.copy(PROCESSED / name, OUT / name)
    ext = PROCESSED / "datasets" / "castelblanco2026-glucose" / "summary.json"
    if ext.exists():  # external CC BY data, derived summary only (still gitignored with generated/)
        shutil.copy(ext, OUT / "external_castelblanco.json")
    sim = REPO / "data" / "synthetic" / "lighting_simulation.json"
    if sim.exists():
        shutil.copy(sim, OUT / "lighting_simulation.json")
    oof = PROCESSED / "oof_predictions.csv"
    if oof.exists():
        import pandas as pd

        o = pd.read_csv(oof)
        keep = [c for c in o.columns if c.endswith("|grouped_conc")]
        (OUT / "oof_predictions.json").write_text(json.dumps(
            {"y": o["y"].tolist(), "models": {c.split("|")[0]: o[c].round(2).tolist() for c in keep}}))
    bio = {
        "historical": {k: {kk: vv for kk, vv in v.items() if kk != "f"} for k, v in research.HISTORICAL.items()},
        "published": research.PUBLISHED,
        "chao_ratios": research.chao_ratio_table(),
        "aihara_curve": [
            {"tear_mgdl": t, **{k: v for k, v in research.aihara_population_estimate(t).items()
                                if k in ("estimate_mgdl", "interval_mgdl")}}
            for t in np.round(np.linspace(1.0, 12, 40), 3).tolist()
        ],
        "strategy_simulation": research.compare_conversion_strategies(),
        "sensitivity": research.sensitivity_analysis(),
        "flags": research.RESEARCH_FLAG,
    }
    (OUT / "biofluid.json").write_text(json.dumps(bio))
    shutil.copy(REPO / "docs" / "research" / "literature.json", OUT / "literature.json")
    print(f"Wrote web data to {OUT}")


if __name__ == "__main__":
    main()
