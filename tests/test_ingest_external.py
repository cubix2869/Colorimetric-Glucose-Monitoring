"""Ingestion of future datasets (uses small synthetic CSVs; no research data)."""
import json

import numpy as np
import pandas as pd
import pytest

from ml.preprocessing.ingest_external import IngestError, main, standardise

PROFILE = "gox-dipstick-yellow-green-v1"


def _rgb_df(n=12, seed=0):
    rng = np.random.default_rng(seed)
    conc = np.geomspace(60, 3000, n)
    t = (np.log10(conc) - np.log10(60)) / (np.log10(3000) - np.log10(60))
    rgb = np.round(np.outer(1 - t, [200, 185, 90]) + np.outer(t, [70, 125, 90]) + rng.normal(0, 1, (n, 3)))
    return pd.DataFrame({"sample_id": [f"s{i}" for i in range(n)], "glucose_mgdl": conc,
                         "R": rgb[:, 0], "G": rgb[:, 1], "B": rgb[:, 2], "batch": [i % 3 for i in range(n)]})


def test_rgb_ingest_standard_columns_and_category():
    out, findings = standardise(_rgb_df(), unit="mg/dL", category="external", sensor_profile=PROFILE)
    assert {"glucose_mgdl", "L", "a", "b", "hue_deg", "data_category", "sensor_profile"} <= set(out.columns)
    assert (out["data_category"] == "external").all()
    codes = {f["code"] for f in findings}
    assert "summary" in codes and "no_batch_column" not in codes
    rho = next(f for f in findings if f["code"] == "hue_vs_log_conc_spearman")["value"]
    assert abs(rho) > 0.9


def test_hex_and_mmol_and_bad_rows():
    df = pd.DataFrame({"glucose": [5.0, 10.0, -1, 20.0], "hex": ["#c8b95a", "#8a9a5a", "#000000", "nothex"]})
    out, findings = standardise(df, unit="mmol/L", category="digitized", sensor_profile=PROFILE)
    assert len(out) == 2
    assert out["glucose_mgdl"].iloc[0] == pytest.approx(5.0 * 18.0156)
    rej = next(f for f in findings if f["code"] == "rows_rejected")
    assert rej["n"] == 2


def test_lab_columns_and_range_check():
    df = pd.DataFrame({"conc": [100, 200], "L": [60, 140], "a": [-10, -12], "b": [30, 28]})
    out, _ = standardise(df, unit="mg/dL", category="external", sensor_profile=PROFILE)
    assert len(out) == 1 and out["colour_source"].iloc[0] == "lab"


def test_missing_columns_and_category_rejected():
    with pytest.raises(IngestError):
        standardise(pd.DataFrame({"x": [1]}), unit="mg/dL", category="external", sensor_profile=PROFILE)
    with pytest.raises(IngestError):
        standardise(_rgb_df(), unit="mg/dL", category="made_up", sensor_profile=PROFILE)


def test_weak_response_flagged():
    df = _rgb_df()
    df["glucose_mgdl"] = df["glucose_mgdl"].sample(frac=1, random_state=3).to_numpy()  # scrambled labels
    _, findings = standardise(df, unit="mg/dL", category="external", sensor_profile=PROFILE)
    assert any(f["code"] == "weak_colour_response" for f in findings)


def test_cli_writes_outputs(tmp_path):
    src = tmp_path / "in.csv"
    _rgb_df().to_csv(src, index=False)
    main([str(src), "--name", "unit-test", "--category", "external", "--sensor-profile", PROFILE,
          "--source", "synthetic test", "--licence", "CC0", "--out-root", str(tmp_path / "out")])
    d = tmp_path / "out" / "unit-test"
    prov = json.loads((d / "provenance.json").read_text())
    assert prov["n_rows_out"] == 12 and len(prov["input_sha256"]) == 64
    assert (d / "strips.csv").exists() and (d / "audit.json").exists()
    with pytest.raises(SystemExit):
        main([str(src), "--name", "../escape", "--category", "external", "--sensor-profile", PROFILE,
              "--source", "x", "--licence", "x", "--out-root", str(tmp_path / "out")])


def test_evaluate_with_registered_models():
    from pathlib import Path

    from ml.preprocessing.ingest_external import evaluate

    if not (Path(__file__).resolve().parents[1] / "models" / "registry.json").exists():
        pytest.skip("models not trained")
    out, _ = standardise(_rgb_df(20), unit="mg/dL", category="synthetic_simulation", sensor_profile=PROFILE)
    res = evaluate(out, PROFILE)
    assert "gox-v1-gp" in res and res["gox-v1-gp"]["n"] == 20
    assert "note" in evaluate(out, "tmb-sweat-patch-research")
