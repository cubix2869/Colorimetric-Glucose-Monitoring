import pytest

from ml.biofluid_models import research
from ml.biofluid_models.units import convert, to_mgdl


def test_unit_conversions():
    assert convert(5.5, "mmol/L", "mg/dL") == pytest.approx(99.09, abs=0.01)
    assert convert(100, "mg/dL", "mmol/L") == pytest.approx(5.5508, abs=1e-3)
    assert convert(100, "umol/L", "mg/dL") == pytest.approx(1.80156, abs=1e-5)
    assert convert(convert(123.4, "mg/dL", "umol/L"), "umol/L", "mg/dL") == pytest.approx(123.4)
    with pytest.raises(ValueError):
        to_mgdl(1, "g/L")


def test_historical_equations_preserved():
    assert research.historical_estimate(1.0, "tear")["estimate_mgdl"] == pytest.approx(70.0)
    assert research.historical_estimate(2.0, "sweat")["estimate_mgdl"] == pytest.approx(112.0)
    assert research.historical_estimate(1.0, "tear")["research_only"] is True


def test_population_interval_is_wide():
    r = research.aihara_population_estimate(1.8)  # ~0.1 mmol/L tear glucose
    lo, hi = r["interval_mgdl"]
    assert hi - lo > 150  # between-person variance alone makes this useless clinically
    assert lo >= 0


def test_ratio_not_constant_in_chao():
    ratios = [r["blood_over_tear"] for r in research.chao_ratio_table()]
    assert max(ratios) / min(ratios) > 1.5


def test_simulation_individual_calibration_beats_population():
    out = research.compare_conversion_strategies(research.CohortParams(n_people=12, days=2, seed=3))
    m = out["mard_pct_median"]
    assert m["individual_2pt"] < m["population_ratio"]
    assert out["data_category"] == "synthetic_simulation"


def test_aihara_no_estimate_outside_model_support():
    # Below ~0.93 mg/dL tear glucose the inverted published line would give a negative blood value.
    r = research.aihara_population_estimate(0.5)
    assert r["estimate_mgdl"] is None and r["in_model_support"] is False
    assert r["interval_mgdl"][0] >= 0
    ok = research.aihara_population_estimate(1.3)
    assert ok["in_model_support"] and ok["estimate_mgdl"] > 0


def test_lag_correction_helps_once_ratio_drift_is_removed():
    from ml.biofluid_models.research import CohortParams, compare_conversion_strategies

    m = compare_conversion_strategies(CohortParams(log_ratio_sd_within=0.0, n_people=12))["mard_pct_median"]
    assert m["individual_2pt_lag"] < m["individual_2pt"]
    assert m["individual_2pt"] < m["population_ratio"]
