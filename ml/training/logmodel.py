"""Model wrapper shared by training and inference (kept in its own module so pickles are importable)."""
from __future__ import annotations

import numpy as np
from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import RBF, ConstantKernel, WhiteKernel
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

SEED = 20261205


class LogModel:
    """Minimal wrapper: fits on log10(y); predict returns (mu_log10, sigma_log10 or None)."""

    def __init__(self, kind: str):
        self.kind = kind

    def fit(self, X, y):
        ly = np.log10(y) if self.kind != "rf-original" else y
        if self.kind == "gp":
            self.scaler = StandardScaler().fit(X)
            k = ConstantKernel(1.0, (1e-2, 1e2)) * RBF(np.ones(X.shape[1]), (1e-2, 1e3)) + WhiteKernel(1e-2, (1e-5, 1))
            self.est = GaussianProcessRegressor(k, normalize_y=True, n_restarts_optimizer=3, random_state=SEED)
            self.est.fit(self.scaler.transform(X), ly)
        elif self.kind == "gp-trend":
            # Linear trend in log concentration + GP on the residuals: the GP reverts to the trend
            # (not to the mean) away from the data, so extrapolation degrades gracefully.
            self.scaler = StandardScaler().fit(X)
            Z = self.scaler.transform(X)
            self.trend = Ridge(alpha=1.0).fit(Z, ly)
            k = ConstantKernel(0.1, (1e-3, 10)) * RBF(np.ones(X.shape[1]), (1e-1, 1e3)) + WhiteKernel(1e-2, (1e-5, 1))
            self.est = GaussianProcessRegressor(k, normalize_y=False, n_restarts_optimizer=3, random_state=SEED)
            self.est.fit(Z, ly - self.trend.predict(Z))
        elif self.kind == "extratrees":
            self.est = ExtraTreesRegressor(n_estimators=300, min_samples_leaf=3, max_depth=None,
                                           random_state=SEED).fit(X, ly)
        elif self.kind == "rf-original":
            self.est = RandomForestRegressor(n_estimators=50, max_depth=5, random_state=41).fit(X, y)
        else:
            raise ValueError(self.kind)
        return self

    def predict_log(self, X):
        if self.kind == "gp":
            mu, sd = self.est.predict(self.scaler.transform(X), return_std=True)
            return mu, sd
        if self.kind == "gp-trend":
            Z = self.scaler.transform(X)
            mu, sd = self.est.predict(Z, return_std=True)
            return self.trend.predict(Z) + mu, sd
        if self.kind == "extratrees":
            per_tree = np.stack([t.predict(X) for t in self.est.estimators_])
            return per_tree.mean(0), per_tree.std(0) + 0.02  # floor avoids zero-width scores
        p = np.clip(self.est.predict(X), 1, None)
        return np.log10(p), None


