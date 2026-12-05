"""Physically motivated and monotonic calibration models (sklearn-compatible).

A glucose-oxidase / peroxidase / chromogen strip produces a colour response
that, at fixed reaction time, rises monotonically with glucose and saturates
once the chromogen or enzyme capacity is exhausted. Analytical chemistry
commonly describes such dose-response curves with a four-parameter logistic
(4PL). We fit the forward curve signal = f(log10 conc) and invert it, which
gives a model that is monotonic, smooth, extrapolation-aware (it refuses to
invert outside the asymptotes) and has only four parameters.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import curve_fit
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.isotonic import IsotonicRegression


def _4pl(logx: np.ndarray, bottom: float, top: float, logec50: float, hill: float) -> np.ndarray:
    return bottom + (top - bottom) / (1 + 10 ** ((logec50 - logx) * hill))


class FourPLInverse(BaseEstimator, RegressorMixin):
    """Fit signal = 4PL(log10 conc) on one optical feature, predict conc by inversion.

    Expects X with a single column (e.g. hue angle). Predictions for signals
    beyond the fitted asymptotes are clipped to [conc_min, conc_max] of the
    training data, and `in_curve_range` reports which inputs needed clipping.
    """

    def __init__(self, margin: float = 0.02):
        self.margin = margin

    def fit(self, X, y):
        s = np.asarray(X, float).ravel()
        logx = np.log10(np.asarray(y, float))
        p0 = [s[np.argmin(logx)], s[np.argmax(logx)], np.median(logx), 1.5]
        self.params_, _ = curve_fit(_4pl, logx, s, p0=p0, maxfev=20000)
        self.ymin_, self.ymax_ = float(np.min(y)), float(np.max(y))
        return self

    def _invert(self, s: np.ndarray) -> np.ndarray:
        bottom, top, logec50, hill = self.params_
        lo, hi = min(bottom, top), max(bottom, top)
        span = hi - lo
        s_c = np.clip(s, lo + self.margin * span, hi - self.margin * span)
        frac = (top - bottom) / (s_c - bottom) - 1
        logx = logec50 - np.log10(np.clip(frac, 1e-12, None)) / hill
        return np.clip(10**logx, self.ymin_, self.ymax_)

    def predict(self, X):
        return self._invert(np.asarray(X, float).ravel())

    def in_curve_range(self, X) -> np.ndarray:
        s = np.asarray(X, float).ravel()
        pred = self._invert(s)
        return (pred > self.ymin_) & (pred < self.ymax_)


class IsotonicOnFeature(BaseEstimator, RegressorMixin):
    """Monotonic (non-parametric) calibration of log-concentration on one feature."""

    def __init__(self, increasing: bool | str = "auto"):
        self.increasing = increasing

    def fit(self, X, y):
        self.iso_ = IsotonicRegression(increasing=self.increasing, out_of_bounds="clip")
        self.iso_.fit(np.asarray(X, float).ravel(), np.log10(np.asarray(y, float)))
        return self

    def predict(self, X):
        return 10 ** self.iso_.predict(np.asarray(X, float).ravel())
