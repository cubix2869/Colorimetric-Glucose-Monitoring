"""Stage B research engine: biofluid glucose -> experimental blood-glucose estimate.

RESEARCH USE ONLY. Nothing here is a clinical conversion. These functions are
exposed only through explicitly research-flagged API routes and the research
dashboard, and every output carries `research_only: True`.

Contents
  * HISTORICAL baselines from the original report (preserved verbatim).
  * PUBLISHED observations (summary statistics transcribed from papers; no
    raw participant data were available - see docs/research/datasets.md).
  * Population model derived from Aihara et al. (2021) random-intercept
    regression, with the between-person variance it reports propagated
    into a prediction interval.
  * A generative simulator of paired tear/blood glucose with
    inter-individual variation and physiological lag, used to compare
    population conversion vs individual calibration vs lag-aware filtering.
    Its outputs are SYNTHETIC.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ml.biofluid_models.units import MGDL_PER_MMOL

RESEARCH_FLAG = {"research_only": True, "clinical_use": False,
                 "notice": "Experimental research estimate. Not for diagnosis or treatment decisions."}

# ---------------------------------------------------------------------------
# Historical baselines (original report, Hasan & Song 2026). mg/dL in, mg/dL out.
# ---------------------------------------------------------------------------
HISTORICAL = {
    "tear_linear_2026": {
        "equation": "BG = 26.67 * TG + 43.33",
        "fluid": "tear",
        "source": "Original report (fit to Chao et al. figure data)",
        "f": lambda tg: 26.67 * tg + 43.33,
    },
    "sweat_ratio_2026": {
        "equation": "BG = 56 * SG",
        "fluid": "sweat",
        "source": "Original report (ratio from Durbin 2021 lecture notes; not peer reviewed)",
        "f": lambda sg: 56.0 * sg,
    },
}

# ---------------------------------------------------------------------------
# Published observations (summary statistics). Values transcribed from the
# papers' text; see docs/research/literature.json for full citations.
# ---------------------------------------------------------------------------
PUBLISHED = {
    "chao2022_ogtt": {
        "citation": "Chao C, Lema C, Redfern R, Richdale K. Clin Exp Optom 2023;106(7):752-758. "
                    "doi:10.1080/08164622.2022.2111204",
        "design": "20 healthy adults, OGTT; tear and capillary blood at 0, 1.5, 3 h",
        "unit": "mg/dL",
        "timepoints_h": [0.0, 1.5, 3.0],
        "tear_mean": [1.3, 3.0, 1.6],
        "tear_se": [0.3, 0.3, 0.29],
        "blood_mean": [93.3, 122.7, 80.4],
        "blood_se": [3.0, 3.0, 3.1],
        "spearman_rho": 0.57,
        "note": "Abstract reports rho=0.57, results section 0.58 (internal inconsistency in the paper).",
    },
    "aihara2021_random_intercept": {
        "citation": "Aihara M et al. J Diabetes Investig 2021;12(2):266-276. doi:10.1111/jdi.13344",
        "design": "10 non-diabetic + 20 T2D men, 304 occult-blood-negative tear samples, HPLC",
        "model": "log10(TG) = -1.289 + 0.041 * PG_mmol (T2D, unadjusted random-intercept model)",
        "intercept": -1.289,
        "slope_per_mmol": 0.041,
        "slope_ci95": [0.023, 0.059],
        "random_intercept_variance_log10": 0.065,
        "tear_unit_assumed": "mmol/L",
        "note": "Tear glucose units are not stated in the text we could access; mmol/L is inferred from "
                "the raw-scale model (TG = 0.096 + 0.012*PG gives ~0.18 at PG 7 mmol/L, consistent with "
                "literature tear values of ~0.1-0.6 mmol/L). No significant association in non-diabetic men.",
    },
    "kim2024_smart_lens": {
        "citation": "In-depth correlation analysis between tear glucose and blood glucose using a wireless "
                    "smart contact lens. Nat Commun 2024;15. doi:10.1038/s41467-024-47123-9",
        "design": "rabbits (4+4), beagles (4+4), humans 10 healthy + 10 diabetic (pilot)",
        "human_tear_mmol": [0.33, 0.62],
        "lag_min_animals": [7, 14],
        "per_person_r": ">0.9 with personalised lag and per-person regression (fitted in-sample)",
    },
    "nyein2019_sweat": {
        "citation": "Nyein HYY et al. Sci Adv 2019;5(8):eaaw9906. doi:10.1126/sciadv.aaw9906",
        "design": "iontophoretic sweat; fasting population study 20 healthy + 28 diabetic",
        "sweat_umol": [20, 122],
        "pearson_r_all": 0.30,
        "pearson_r_diabetic": 0.42,
    },
    "vaquer2021_sweat_tmb": {
        "citation": "Vaquer A, Baron E, de la Rica R. Analyst 2021;146:3273. doi:10.1039/D1AN00283J",
        "design": "9 healthy volunteers, exercise sweat, GOx/HRP/TMB paper sensor",
        "sweat_physiological_mmol": [0.04, 0.1],
        "lod_mmol": 0.01,
        "r2_sweat_vs_blood_volume_corrected": 0.80,
    },
}


def historical_estimate(value_mgdl: float, fluid: str) -> dict:
    key = "tear_linear_2026" if fluid == "tear" else "sweat_ratio_2026"
    h = HISTORICAL[key]
    return {"model": key, "equation": h["equation"], "estimate_mgdl": float(h["f"](value_mgdl)),
            "interval_mgdl": None, "uncertainty": "not quantified in the original report", **RESEARCH_FLAG}


def aihara_population_estimate(tear_mgdl: float, level: float = 0.95) -> dict:
    """Invert the Aihara random-intercept model, propagating the between-person intercept SD.

    Ignores residual within-person variance and slope uncertainty, so the interval is a
    LOWER bound on true uncertainty.
    """
    from scipy.stats import norm

    p = PUBLISHED["aihara2021_random_intercept"]
    tg_mmol = tear_mgdl / MGDL_PER_MMOL
    if tg_mmol <= 0:
        raise ValueError("tear glucose must be positive")
    z = norm.ppf(0.5 + level / 2)
    sd_int = np.sqrt(p["random_intercept_variance_log10"])
    pg = (np.log10(tg_mmol) - p["intercept"]) / p["slope_per_mmol"]
    half = z * sd_int / p["slope_per_mmol"]
    # Below TG = 10**intercept mmol/L (~0.9 mg/dL) the inverted line gives a negative blood value:
    # the published model has no support there, so no point estimate is returned.
    in_support = bool(pg > 0)
    return {
        "model": "aihara2021_population_inverse",
        "estimate_mgdl": float(pg * MGDL_PER_MMOL) if in_support else None,
        "in_model_support": in_support,
        "interval_mgdl": [float(max(0.0, (pg - half) * MGDL_PER_MMOL)), float((pg + half) * MGDL_PER_MMOL)],
        "interval_level": level,
        "note": "Interval reflects only between-person intercept variance reported by Aihara et al.; it is "
                "a lower bound. Derived from men with type 2 diabetes; no association in non-diabetic men.",
        **RESEARCH_FLAG,
    }


def chao_ratio_table() -> list[dict]:
    p = PUBLISHED["chao2022_ogtt"]
    return [{"t_h": t, "tear": tg, "blood": bg, "blood_over_tear": bg / tg}
            for t, tg, bg in zip(p["timepoints_h"], p["tear_mean"], p["blood_mean"], strict=False)]


# ---------------------------------------------------------------------------
# Synthetic paired-biofluid simulator (SYNTHETIC SIMULATION DATA)
# ---------------------------------------------------------------------------
@dataclass
class CohortParams:
    n_people: int = 40
    days: int = 3
    sample_every_min: float = 5.0
    lag_min_range: tuple[float, float] = (7.0, 15.0)  # Nat Commun 2024 animal lags 7-14 min
    log_ratio_mean: float = np.log10(1 / 50)  # Lee et al. 2019: human tear ~ 1/50 of blood
    log_ratio_sd_between: float = 0.255  # sqrt(0.065) from Aihara 2021 random intercept
    log_ratio_sd_within: float = 0.08  # assumed day-to-day/collection noise (log10)
    sensor_cv: float = 0.05
    seed: int = 1


def blood_profile(t_min: np.ndarray, rng: np.random.Generator, diabetic: bool) -> np.ndarray:
    """Plausible daily blood glucose (mg/dL): baseline + meal responses + slow drift (synthetic)."""
    base = rng.uniform(130, 170) if diabetic else rng.uniform(80, 98)
    amp = rng.uniform(80, 150) if diabetic else rng.uniform(25, 55)
    bg = np.full_like(t_min, base, dtype=float)
    for day in range(int(t_min.max() // 1440) + 1):
        for meal_h in (7.5, 12.5, 18.5):
            t0 = day * 1440 + meal_h * 60 + rng.normal(0, 20)
            a = amp * rng.uniform(0.7, 1.3)
            dt = t_min - t0
            bg += np.where(dt > 0, a * (dt / 45) * np.exp(1 - dt / 45), 0)
    bg += 8 * np.sin(2 * np.pi * t_min / 1440 + rng.uniform(0, 6.28))
    return np.clip(bg, 45, 400)


def simulate_cohort(p: CohortParams = CohortParams()) -> list[dict]:
    rng = np.random.default_rng(p.seed)
    t = np.arange(0, p.days * 1440, p.sample_every_min, dtype=float)
    people = []
    for i in range(p.n_people):
        diabetic = i % 2 == 1
        bg = blood_profile(t, rng, diabetic)
        lag = rng.uniform(*p.lag_min_range)
        bg_lag = np.interp(t - lag, t, bg, left=bg[0])
        offset = rng.normal(0, p.log_ratio_sd_between)
        day_noise = rng.normal(0, p.log_ratio_sd_within, p.days)[(t // 1440).astype(int)]
        tg = bg_lag * 10 ** (p.log_ratio_mean + offset + day_noise)
        tg_meas = tg * (1 + rng.normal(0, p.sensor_cv, len(t)))
        people.append({"id": f"sim-{i:03d}", "diabetic": diabetic, "lag_min": lag, "t_min": t,
                       "blood": bg, "tear_measured": np.clip(tg_meas, 1e-3, None), "log_offset": offset})
    return people


def _mard(est, ref):
    return float(np.mean(np.abs(est - ref) / ref) * 100)


def compare_conversion_strategies(p: CohortParams = CohortParams()) -> dict:
    """Population ratio vs historical equation vs per-person 2-point calibration vs lag-aware.

    Calibration uses day-1 fingerstick-like references (two points); evaluation on days 2-3.
    """
    people = simulate_cohort(p)
    out = {"population_ratio": [], "historical_tear_eq": [], "individual_2pt": [], "individual_2pt_lag": []}
    for s in people:
        t, bg, tg = s["t_min"], s["blood"], s["tear_measured"]
        test = t >= 1440
        ratio = 10 ** -p.log_ratio_mean
        out["population_ratio"].append(_mard(tg[test] * ratio, bg[test]))
        out["historical_tear_eq"].append(_mard(np.clip(26.67 * tg[test] + 43.33, 1, None), bg[test]))
        # two calibration references on day 1: fasting (07:00) and post-meal (13:15)
        idx = [int(np.argmin(np.abs(t - m))) for m in (7 * 60, 13.25 * 60)]
        k = np.mean(bg[idx] / tg[idx])
        out["individual_2pt"].append(_mard(tg[test] * k, bg[test]))
        # lag-aware: estimate blood at time t from tear at t + lag (requires waiting `lag` minutes)
        lag_est = np.mean(p.lag_min_range)
        tg_shift = np.interp(t + lag_est, t, tg, right=tg[-1])
        k2 = np.mean(bg[idx] / tg_shift[idx])
        out["individual_2pt_lag"].append(_mard(tg_shift[test] * k2, bg[test]))
    return {
        "data_category": "synthetic_simulation",
        "params": {k: (list(v) if isinstance(v, tuple) else v) for k, v in p.__dict__.items()},
        "mard_pct_median": {k: float(np.median(v)) for k, v in out.items()},
        "mard_pct_p90": {k: float(np.percentile(v, 90)) for k, v in out.items()},
        **RESEARCH_FLAG,
    }


SENSITIVITY_SCENARIOS: dict[str, dict] = {
    "default assumptions": {},
    "half day-to-day ratio drift (SD 0.04)": {"log_ratio_sd_within": 0.04},
    "no day-to-day ratio drift": {"log_ratio_sd_within": 0.0},
    "no ratio drift, no sensor noise": {"log_ratio_sd_within": 0.0, "sensor_cv": 0.0},
}


def sensitivity_analysis() -> dict:
    """Ablate the simulation's error sources to see which one dominates each strategy.

    Finding (synthetic): day-to-day drift of the person's tear/blood ratio dominates individual
    calibration error; lag correction only pays off once that drift is small.
    """
    rows = []
    for name, kw in SENSITIVITY_SCENARIOS.items():
        r = compare_conversion_strategies(CohortParams(**kw))
        rows.append({"scenario": name, "overrides": kw, "mard_pct_median": r["mard_pct_median"]})
    return {"data_category": "synthetic_simulation", "scenarios": rows, **RESEARCH_FLAG}
