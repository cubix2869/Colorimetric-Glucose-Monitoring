import numpy as np
import pytest
from conftest import needs_original

pytestmark = needs_original


@pytest.fixture(scope="module", autouse=True)
def models_trained():
    from pathlib import Path
    if not (Path(__file__).resolve().parents[1] / "models" / "registry.json").exists():
        pytest.skip("run `make train` first")


def test_in_domain_prediction_has_interval():
    from backend.inference.predictor import predict_from_lab
    r = predict_from_lab([57.29, -19.99, 28.82])
    assert r["status"] == "quantified"
    lo, hi = r["interval_mgdl"]
    assert lo < r["estimate_mgdl"] < hi
    assert r["is_blood_glucose"] is False


def test_out_of_domain_rejected():
    from backend.inference.predictor import predict_from_lab
    r = predict_from_lab([70, 40, 20])  # red: not a strip colour
    assert r["status"] == "not_quantifiable" and r["estimate_mgdl"] is None


def test_uncalibrated_flagged():
    from backend.inference.predictor import predict_from_lab
    r = predict_from_lab([57.29, -19.99, 28.82], calibrated=False)
    assert r["status"] == "quantified_uncalibrated" and r["warnings"]


def test_invalid_lab_rejected():
    from backend.inference.predictor import predict_from_lab
    with pytest.raises(ValueError):
        predict_from_lab([150, 0, 0])
    with pytest.raises(ValueError):
        predict_from_lab([np.nan, 0, 0])


def test_unsupported_level():
    from backend.inference.predictor import predict_from_lab
    with pytest.raises(ValueError):
        predict_from_lab([57.29, -19.99, 28.82], level=0.5)


def test_model_reproducible():
    from ml.training.baseline import load_table
    from ml.training.logmodel import LogModel
    df = load_table()
    X, y = df[["L", "a", "b"]].to_numpy(), df.glucose_mgdl.to_numpy()
    a = LogModel("extratrees").fit(X, y).predict_log(X[:5])[0]
    b = LogModel("extratrees").fit(X, y).predict_log(X[:5])[0]
    assert np.allclose(a, b)


def test_registered_coverage_reasonable():
    import json
    from pathlib import Path
    card = json.loads((Path(__file__).resolve().parents[1] / "models/gox-v1-gp/card.json").read_text())
    cov = card["validation"]["interval_coverage"]["0.9"]
    assert 0.8 <= cov <= 0.98


def test_conditional_coverage_warning_logic():
    from backend.inference.predictor import conditional_coverage_warning

    card = {"validation": {"interval_coverage_by_band": {"0.9": {"0-250": 0.75, "250-1000": 0.91, "2000-inf": 0.97}}}}
    assert "0-250" in conditional_coverage_warning(card, 100.0, 0.9)
    assert conditional_coverage_warning(card, 500.0, 0.9) is None
    assert conditional_coverage_warning(card, 3000.0, 0.9) is None
    assert conditional_coverage_warning({"validation": {}}, 100.0, 0.9) is None
