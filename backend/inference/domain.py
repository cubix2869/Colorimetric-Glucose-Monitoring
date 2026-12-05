"""Applicability-domain (out-of-distribution) checks for colour inputs.

A regression model will happily output a number for any colour, including a
photo of a leaf. We refuse to quantify when the measured colour is far from
every calibration observation.

Checks
  * nearest-neighbour CIEDE2000 distance to the calibration set, compared with
    the leave-one-out nearest-neighbour distances observed inside the set;
  * hue angle and lightness inside the observed range (with margin).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from vision.color_correction.colorspace import delta_e2000, lab_to_lch


@dataclass
class DomainModel:
    train_lab: np.ndarray
    nn_warn: float
    nn_reject: float
    hue_range: tuple[float, float]
    L_range: tuple[float, float]

    @classmethod
    def fit(cls, lab: np.ndarray) -> "DomainModel":
        lab = np.asarray(lab, float)
        d = delta_e2000(lab[:, None, :], lab[None, :, :])
        np.fill_diagonal(d, np.inf)
        nn = d.min(1)
        warn = float(np.percentile(nn, 95) * 1.5)
        reject = float(max(np.percentile(nn, 99) * 3.0, 6.0))
        lch = lab_to_lch(lab)
        return cls(lab, warn, reject, (float(lch[:, 2].min()) - 5, float(lch[:, 2].max()) + 5),
                   (float(lab[:, 0].min()) - 8, float(lab[:, 0].max()) + 8))

    def assess(self, lab: np.ndarray, k: int = 5) -> dict:
        lab = np.asarray(lab, float).reshape(3)
        d = delta_e2000(self.train_lab, lab[None, :])
        order = np.argsort(d)[:k]
        nn = float(d[order[0]])
        h = float(lab_to_lch(lab)[2])
        reasons = []
        status = "in_domain"
        if nn > self.nn_reject:
            status = "out_of_domain"
            reasons.append(f"Colour is dE00={nn:.1f} from the nearest calibration strip (limit {self.nn_reject:.1f})")
        elif nn > self.nn_warn:
            status = "sparse"
            reasons.append(f"Colour lies in a sparsely sampled region (nearest strip dE00={nn:.1f})")
        if not self.hue_range[0] <= h <= self.hue_range[1]:
            status = "out_of_domain"
            reasons.append(f"Hue {h:.0f} deg is outside the strip reaction path "
                           f"({self.hue_range[0]:.0f}-{self.hue_range[1]:.0f} deg)")
        if not self.L_range[0] <= lab[0] <= self.L_range[1]:
            status = "out_of_domain"
            reasons.append(f"Lightness L*={lab[0]:.0f} outside calibrated range")
        return {"status": status, "nearest_dE00": nn, "nearest_indices": order.tolist(),
                "nearest_dE00_list": d[order].round(3).tolist(), "reasons": reasons}

    def to_dict(self) -> dict:
        return {"nn_warn": self.nn_warn, "nn_reject": self.nn_reject, "hue_range": list(self.hue_range),
                "L_range": list(self.L_range)}
