"""Reference-based colour correction.

Why this exists: converting camera RGB to CIELAB with the sRGB equations (what
the original project did) assumes the image is already a colorimetrically
correct sRGB rendering under D65. A phone photo is not: auto white balance,
auto exposure, tone curves, HDR fusion and the sensor's spectral sensitivities
all change the RGB values of the same physical strip. CIELAB is only
device-independent once the RGB values have been mapped to true XYZ, which
requires references of known colour photographed in the same scene.

All corrections operate in *linear* RGB (sRGB transfer removed), because
illumination and exposure act (approximately) multiplicatively on linear
signals, not on gamma-encoded values.

Implemented methods
-------------------
white_balance    diagonal (von Kries) gains from one neutral patch
neutral_ramp     per-channel gain + offset fitted to several neutral patches
ccm_linear       3x3 least-squares colour correction matrix
ccm_affine       3x4 (adds offset, absorbs flare/black level)
polynomial       2nd-order polynomial expansion (10 terms) least squares
root_polynomial  2nd-order root-polynomial (Finlayson, Mackiewicz & Hurlbert,
                 IEEE TIP 2015) - exposure invariant, 6 terms
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from vision.color_correction.colorspace import (
    delta_e2000,
    rgb_to_xyz,
    srgb_decode,
    srgb_encode,
    xyz_to_lab,
)

METHODS = ["none", "white_balance", "neutral_ramp", "ccm_linear", "ccm_affine", "polynomial", "root_polynomial"]
MIN_PATCHES = {"none": 0, "white_balance": 1, "neutral_ramp": 2, "ccm_linear": 3, "ccm_affine": 4,
               "polynomial": 10, "root_polynomial": 6}


class CalibrationError(ValueError):
    pass


def _expand(lin: np.ndarray, method: str) -> np.ndarray:
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    if method == "ccm_linear":
        return lin
    if method == "ccm_affine":
        return np.concatenate([lin, np.ones(lin.shape[:-1] + (1,))], axis=-1)
    if method == "polynomial":
        return np.stack([r, g, b, r * g, r * b, g * b, r * r, g * g, b * b, np.ones_like(r)], axis=-1)
    if method == "root_polynomial":
        c = np.clip(lin, 0, None)
        r, g, b = c[..., 0], c[..., 1], c[..., 2]
        return np.stack([r, g, b, np.sqrt(r * g), np.sqrt(g * b), np.sqrt(r * b)], axis=-1)
    raise CalibrationError(method)


@dataclass
class ColourCorrection:
    """A fitted mapping from measured linear camera RGB to reference linear sRGB."""

    method: str
    matrix: np.ndarray | None = None  # (n_terms, 3) for regression methods
    gains: np.ndarray | None = None
    offsets: np.ndarray | None = None
    fit_delta_e: list[float] = field(default_factory=list)
    loo_delta_e: list[float] = field(default_factory=list)

    def apply_linear(self, lin: np.ndarray) -> np.ndarray:
        lin = np.asarray(lin, float)
        if self.method == "none":
            return lin
        if self.method in ("white_balance", "neutral_ramp"):
            return lin * self.gains + (self.offsets if self.offsets is not None else 0)
        return _expand(lin, self.method) @ self.matrix

    def apply_encoded(self, rgb01: np.ndarray) -> np.ndarray:
        """Apply to encoded sRGB [0,1] and return corrected encoded sRGB [0,1] (clipped)."""
        return np.clip(srgb_encode(self.apply_linear(srgb_decode(rgb01))), 0, 1)

    def to_dict(self) -> dict:
        return {
            "method": self.method,
            "matrix": None if self.matrix is None else self.matrix.round(6).tolist(),
            "gains": None if self.gains is None else self.gains.round(6).tolist(),
            "offsets": None if self.offsets is None else self.offsets.round(6).tolist(),
            "fit_delta_e_mean": float(np.mean(self.fit_delta_e)) if self.fit_delta_e else None,
            "loo_delta_e_mean": float(np.mean(self.loo_delta_e)) if self.loo_delta_e else None,
            "loo_delta_e_max": float(np.max(self.loo_delta_e)) if self.loo_delta_e else None,
        }


def _lab_from_linear(lin: np.ndarray) -> np.ndarray:
    return xyz_to_lab(rgb_to_xyz(np.clip(lin, 0, None), encoded=False))


def _fit_once(meas_lin: np.ndarray, ref_lin: np.ndarray, method: str, neutral_mask: np.ndarray | None,
              ridge: float) -> ColourCorrection:
    if method == "none":
        return ColourCorrection("none")
    if method == "white_balance":
        idx = np.where(neutral_mask)[0] if neutral_mask is not None and neutral_mask.any() else None
        if idx is None:
            raise CalibrationError("white_balance needs at least one neutral patch")
        # Use the brightest neutral that is not clipped.
        bright = idx[np.argmax(ref_lin[idx, 1])]
        gains = ref_lin[bright] / np.clip(meas_lin[bright], 1e-6, None)
        return ColourCorrection("white_balance", gains=gains)
    if method == "neutral_ramp":
        idx = np.where(neutral_mask)[0] if neutral_mask is not None else np.array([], int)
        if len(idx) < 2:
            raise CalibrationError("neutral_ramp needs >= 2 neutral patches")
        gains, offs = np.zeros(3), np.zeros(3)
        for c in range(3):
            A = np.stack([meas_lin[idx, c], np.ones(len(idx))], 1)
            sol, *_ = np.linalg.lstsq(A, ref_lin[idx, c], rcond=None)
            gains[c], offs[c] = sol
        return ColourCorrection("neutral_ramp", gains=gains, offsets=offs)
    A = _expand(meas_lin, method)
    # Small ridge term keeps high-order fits stable with few patches.
    AtA = A.T @ A + ridge * np.eye(A.shape[1])
    M = np.linalg.solve(AtA, A.T @ ref_lin)
    return ColourCorrection(method, matrix=M)


def fit_correction(
    measured_rgb01: np.ndarray,
    reference_rgb01: np.ndarray,
    method: str,
    neutral_mask: np.ndarray | None = None,
    ridge: float = 1e-6,
    leave_one_out: bool = True,
) -> ColourCorrection:
    """Fit a correction from patch colours.

    measured_rgb01   (N,3) encoded RGB of the patches as captured, in [0,1]
    reference_rgb01  (N,3) encoded sRGB of the same patches' known colours
    neutral_mask     (N,) bool marking grey/white patches
    """
    meas = srgb_decode(np.asarray(measured_rgb01, float))
    ref = srgb_decode(np.asarray(reference_rgb01, float))
    if meas.shape != ref.shape or meas.ndim != 2 or meas.shape[1] != 3:
        raise CalibrationError("measured and reference must both be (N,3)")
    if method not in METHODS:
        raise CalibrationError(f"unknown method {method}")
    n = len(meas)
    if n < MIN_PATCHES[method]:
        raise CalibrationError(f"{method} needs >= {MIN_PATCHES[method]} patches, got {n}")
    cc = _fit_once(meas, ref, method, neutral_mask, ridge)
    ref_lab = _lab_from_linear(ref)
    cc.fit_delta_e = delta_e2000(_lab_from_linear(cc.apply_linear(meas)), ref_lab).tolist()
    if leave_one_out and method not in ("none", "white_balance") and n > MIN_PATCHES[method]:
        loo = []
        for i in range(n):
            keep = np.arange(n) != i
            nm = neutral_mask[keep] if neutral_mask is not None else None
            try:
                cci = _fit_once(meas[keep], ref[keep], method, nm, ridge)
            except CalibrationError:
                continue
            loo.append(float(delta_e2000(_lab_from_linear(cci.apply_linear(meas[i : i + 1])), ref_lab[i : i + 1])[0]))
        cc.loo_delta_e = loo
    return cc


def relative_to_reference(sample_lab: np.ndarray, blank_lab: np.ndarray) -> dict:
    """Differences between a reacted pad and an unreacted (blank) pad in the same photo.

    Differences cancel some illumination/camera bias to first order, but they
    are NOT invariant to lighting in general (CIELAB is non-linear), so they
    complement rather than replace reference-card calibration.
    """
    s = np.asarray(sample_lab, float)
    b = np.asarray(blank_lab, float)
    return {
        "dL": float(s[0] - b[0]),
        "da": float(s[1] - b[1]),
        "db": float(s[2] - b[2]),
        "dE00": float(delta_e2000(s, b)),
    }
