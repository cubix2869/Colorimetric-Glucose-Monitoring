"""Portable (JSON) inference used by the hosted API must match the private joblib models."""
from pathlib import Path

import numpy as np
import pytest

from backend.inference import portable, predictor

pytestmark = pytest.mark.skipif(not portable.available(), reason="generated web data not present")
PROBES = np.array([[64.6, -7.7, 36.1], [57.0, -19.3, 27.9], [45.0, -10.0, 20.0], [70.0, -12.0, 38.0]])


def test_portable_predictions_and_domain():
    reg = portable.registry()
    for m in reg["models"]:
        card, pm = portable.load(m["model_id"])
        mu, sd = pm.predict_log(PROBES)
        assert mu.shape == (4,) and np.all(np.isfinite(mu))
    dom = portable.domain()
    assert dom.assess(PROBES[0])["status"] in ("in_domain", "sparse")
    assert dom.assess([50.0, 64.0, -24.0])["status"] == "out_of_domain"


@pytest.mark.skipif(not (predictor.MODELS / "registry.json").exists(), reason="private models not present")
def test_parity_with_joblib():
    for m in portable.registry()["models"]:
        _, pm = portable.load(m["model_id"])
        jm = predictor._load(m["model_id"], str(predictor.MODELS)).model
        mu_p, sd_p = pm.predict_log(PROBES)
        mu_j, sd_j = jm.predict_log(PROBES)
        assert np.allclose(mu_p, mu_j, atol=1e-6), m["model_id"]
        if sd_j is not None:
            assert np.allclose(sd_p, sd_j, atol=1e-6), m["model_id"]


def test_predict_from_lab_without_private_models(tmp_path: Path):
    r = predictor.predict_from_lab([64.6, -7.7, 36.1], models_dir=tmp_path)  # empty dir -> portable fallback
    assert r["is_blood_glucose"] is False and r["model_id"] == portable.registry()["default"]
