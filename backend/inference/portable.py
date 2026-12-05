"""Pure-numpy inference from the committed portable model exports (apps/web/public/generated).

Used by the hosted API (Render) where the private `models/` directory (joblib/pickle files trained from
the original data) is absent. The maths mirrors apps/web/src/engine/model.ts and sklearn exactly, and
tests/test_portable.py checks parity against the joblib models when they are present.
JSON only: nothing here unpickles, so no file in the repository can execute code on load.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from backend.inference.domain import DomainModel

GENERATED = Path(__file__).resolve().parents[2] / "apps" / "web" / "public" / "generated"


@dataclass
class PortableModel:
    spec: dict

    def predict_log(self, X):
        X = np.atleast_2d(np.asarray(X, float))
        m = self.spec
        if m["type"] == "gp-rbf":
            xs = (X - np.asarray(m["scaler_mean"])) / np.asarray(m["scaler_scale"])
            Xt = np.asarray(m["X_train"])
            ls = np.asarray(m["length_scale"])
            d2 = (((xs[:, None, :] - Xt[None, :, :]) / ls) ** 2).sum(-1)
            K = m["constant"] * np.exp(-0.5 * d2)
            mean = K @ np.asarray(m["alpha"])
            L = np.asarray(m["L"])
            v = np.linalg.solve(L, K.T)  # L is lower-triangular
            var = np.maximum(0.0, m["constant"] + m["white_noise"] - (v**2).sum(0))
            trend = 0.0
            if m.get("trend"):
                trend = xs @ np.asarray(m["trend"]["coef"]) + m["trend"]["intercept"]
            return mean * m["y_std"] + m["y_mean"] + trend, np.sqrt(var) * m["y_std"]
        preds = np.stack([_tree(t, X) for t in m["trees"]])  # trees × n
        mean = preds.mean(0)
        if m["target"] == "mgdl":
            return np.log10(np.maximum(1.0, mean)), None
        return mean, preds.std(0) + 0.02


def _tree(t: dict, X: np.ndarray) -> np.ndarray:
    left, right, feat, thr, val = t["left"], t["right"], t["feature"], t["threshold"], t["value"]
    out = np.empty(len(X))
    for i, x in enumerate(X):
        node = 0
        while left[node] != -1:
            node = left[node] if x[feat[node]] <= thr[node] else right[node]
        out[i] = val[node]
    return out


def available(gen: Path = GENERATED) -> bool:
    return (gen / "registry.json").exists() and (gen / "dataset_original.json").exists()


def registry(gen: Path = GENERATED) -> dict:
    return json.loads((gen / "registry.json").read_text())


def load(model_id: str, gen: Path = GENERATED) -> tuple[dict, PortableModel]:
    d = gen / "models" / model_id
    return json.loads((d / "card.json").read_text()), PortableModel(json.loads((d / "portable.json").read_text()))


def domain(gen: Path = GENERATED) -> DomainModel:
    """Rebuild the applicability-domain model from the committed dataset and the default card's limits."""
    rows = json.loads((gen / "dataset_original.json").read_text())["rows"]
    reg = registry(gen)
    dom = json.loads((gen / "models" / reg["default"] / "card.json").read_text())["domain"]
    return DomainModel(np.asarray([r["lab"] for r in rows], float), float(dom["nn_warn"]), float(dom["nn_reject"]),
                       tuple(dom["hue_range"]), tuple(dom["L_range"]))
