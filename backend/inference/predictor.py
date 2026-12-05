"""Model registry access and sample-concentration inference (Stage A only).

The output is the *glucose concentration of the liquid applied to the strip*
under the calibration conditions of the sensor profile. It is never a blood
glucose value. Inputs outside the validated domain or range are reported as
not quantifiable instead of being extrapolated.
"""
from __future__ import annotations

import json
import pickle
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np

from backend.inference import portable
from backend.inference.sensor_profiles import PROFILES, SensorProfile
from vision.color_correction.colorspace import lab_to_lch

REPO = Path(__file__).resolve().parents[2]
MODELS = REPO / "models"
MGDL_PER_MMOL = 18.016  # glucose molar mass 180.16 g/mol


class ModelUnavailable(RuntimeError):
    pass


class UnknownModel(ModelUnavailable):
    """Requested model id is not registered."""


def mgdl_to_mmol(v: float) -> float:
    return v / MGDL_PER_MMOL


@dataclass
class LoadedModel:
    model_id: str
    card: dict
    model: object


_MODEL_ID_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


@lru_cache(maxsize=8)
def _load(model_id: str, models_dir: str) -> LoadedModel:
    # Model files are pickles: only ever load ids that are listed in the registry, never a path
    # built from arbitrary user input (path traversal -> loading an attacker's pickle).
    if not _MODEL_ID_RE.fullmatch(model_id or ""):
        raise UnknownModel("invalid model id")
    reg_ids = {m["model_id"] for m in registry(Path(models_dir))["models"]}
    if model_id not in reg_ids:
        raise UnknownModel(f"Model {model_id} is not in the registry")
    d = Path(models_dir) / model_id
    if not (d / "model.joblib").exists() and portable.available():
        card, model = portable.load(model_id)  # hosted API: committed JSON exports, no pickles
        return LoadedModel(model_id, card, model)
    if not (d / "model.joblib").exists():
        raise ModelUnavailable(f"Model {model_id} not found in {models_dir}; run `make train`")
    card = json.loads((d / "card.json").read_text())
    return LoadedModel(model_id, card, joblib.load(d / "model.joblib"))


@lru_cache(maxsize=2)
def _domain(models_dir: str):
    p = Path(models_dir) / "domain.pkl"
    if not p.exists() and portable.available():
        return portable.domain()
    if not p.exists():
        raise ModelUnavailable("Applicability-domain model missing; run `make train`")
    with open(p, "rb") as f:
        return pickle.load(f)


def registry(models_dir: Path = MODELS) -> dict:
    p = models_dir / "registry.json"
    if not p.exists() and portable.available():
        return portable.registry()
    if not p.exists():
        raise ModelUnavailable("No model registry; run `make train`")
    return json.loads(p.read_text())


def model_card(model_id: str, models_dir: Path = MODELS) -> dict:
    return _load(model_id, str(models_dir)).card


def conditional_coverage_warning(card: dict, est_mgdl: float, level: float) -> str | None:
    """Warn when held-out coverage in the estimate's concentration band fell short of the nominal level."""
    by_band = card.get("validation", {}).get("interval_coverage_by_band", {}).get(str(level))
    if not by_band:
        return None
    for name, cov in by_band.items():
        a, b = name.split("-")
        if float(a) <= est_mgdl < (float("inf") if b == "inf" else float(b)) and cov < level - 0.05:
            return (f"In the {name.replace('-inf', '+')} mg/dL band, {level:.0%} intervals covered only {cov:.0%} of "
                    "held-out strips during validation (few strips there): treat the interval as optimistic")
    return None


def predict_from_lab(lab, model_id: str | None = None, level: float = 0.9, models_dir: Path = MODELS,
                     calibrated: bool = True) -> dict:
    lab = np.array(lab, float).reshape(3)  # copy: the caller's array is never changed
    if not np.all(np.isfinite(lab)):
        raise ValueError("L*a*b* must be finite numbers")
    # Pure white converts to L* = 100.0000004 in floating point; allow rounding error, then clamp.
    tol = 1e-3
    if not (-tol <= lab[0] <= 100 + tol and -128 <= lab[1] <= 128 and -128 <= lab[2] <= 128):
        raise ValueError("L*a*b* outside the CIELAB range")
    lab[0] = min(max(lab[0], 0.0), 100.0)
    reg = registry(models_dir)
    model_id = model_id or reg["default"]
    lm = _load(model_id, str(models_dir))
    card = lm.card
    profile: SensorProfile = PROFILES[card["sensor_profile"]]
    q = card["conformal_quantiles"].get(str(level))
    if q is None:
        raise ValueError(f"Unsupported interval level {level}; use one of {list(card['conformal_quantiles'])}")
    dom = _domain(str(models_dir)).assess(lab)
    mu, sd = lm.model.predict_log(lab[None, :])
    mu = float(mu[0])
    half = q * float(sd[0]) if sd is not None else q
    est, lo, hi = 10**mu, 10 ** (mu - half), 10 ** (mu + half)
    lo_v, hi_v = card["validated_range_mgdl"]
    result: dict = {
        "model_id": model_id,
        "model_version": card["version"],
        "sensor_profile": profile.id,
        "quantity": "sample glucose concentration (aqueous calibration conditions)",
        "is_blood_glucose": False,
        "lab": lab.round(3).tolist(),
        "lch": lab_to_lch(lab).round(3).tolist(),
        "domain": dom,
        "validated_range_mgdl": [lo_v, hi_v],
        "interval_level": level,
        "calibrated_input": calibrated,
        "warnings": [],
    }
    if dom["status"] == "out_of_domain":
        result.update(status="not_quantifiable", reason="Colour outside the model's applicability domain",
                      estimate_mgdl=None, interval_mgdl=None)
        return result
    if est < lo_v:
        result.update(status="below_range", reason=f"Below the lowest calibrated concentration ({lo_v} mg/dL); "
                      "cannot be reliably quantified", estimate_mgdl=None, interval_mgdl=[None, lo_v])
        return result
    if est > hi_v:
        result.update(status="above_range", reason=f"Above the highest calibrated concentration ({hi_v} mg/dL); "
                      "strip response is saturating", estimate_mgdl=None, interval_mgdl=[hi_v, None])
        return result
    status = "quantified" if dom["status"] == "in_domain" else "quantified_low_confidence"
    if dom["status"] == "sparse":
        result["warnings"].append("Sparse calibration region: interval may be optimistic")
    if not calibrated:
        status = "quantified_uncalibrated"
        result["warnings"].append("No colour calibration: camera and lighting differences are not corrected; "
                                  "the estimate is only meaningful under the original rig's conditions")
    if lo < lo_v or hi > hi_v:
        result["warnings"].append("Interval extends beyond the calibrated range and is truncated")
    band_warning = conditional_coverage_warning(card, est, level)
    if band_warning:
        result["warnings"].append(band_warning)
    result.update(
        status=status,
        estimate_mgdl=round(est, 1),
        estimate_mmol_l=round(mgdl_to_mmol(est), 2),
        interval_mgdl=[round(max(lo, lo_v), 1), round(min(hi, hi_v), 1)],
        relative_halfwidth_pct=round(100 * (hi - lo) / 2 / est, 1),
    )
    return result
