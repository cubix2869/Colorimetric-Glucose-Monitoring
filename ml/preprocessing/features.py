"""Feature definitions shared by training, the API and (mirrored) the web app.

All features derive from a single robust colour estimate of the reactive pad,
expressed as 8-bit sRGB (what the original dataset recorded). Keeping the
feature definitions here, with a version string, lets the model registry state
exactly what preprocessing a model expects.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from vision.color_correction.colorspace import lab_to_lch, rgb8_to_lab, srgb_decode

FEATURE_VERSION = "features-v1"

FEATURE_SETS: dict[str, list[str]] = {
    # The original project's inputs.
    "lab": ["L", "a", "b"],
    # Polar CIELAB: hue tracks the yellow -> green -> teal reaction path.
    "lab_lch": ["L", "a", "b", "chroma", "hue_deg"],
    # Exposure-robust chromaticities from linear RGB.
    "chromaticity": ["r_chrom", "g_chrom", "lin_g_over_r", "lin_b_over_g"],
    "full": ["L", "a", "b", "chroma", "hue_deg", "r_chrom", "g_chrom", "lin_g_over_r", "lin_b_over_g"],
    # 1-D optical response for physically motivated calibration curves.
    "hue_only": ["hue_deg"],
}


def features_from_rgb8(rgb8: np.ndarray) -> pd.DataFrame:
    """Compute every feature column from an (N, 3) array of 8-bit sRGB."""
    rgb8 = np.atleast_2d(np.asarray(rgb8, dtype=float))
    lab = rgb8_to_lab(rgb8)
    lch = lab_to_lch(lab)
    lin = srgb_decode(rgb8 / 255.0)
    s = rgb8.sum(axis=1, keepdims=True)
    s[s == 0] = 1
    eps = 1e-6
    return pd.DataFrame(
        {
            "L": lab[:, 0],
            "a": lab[:, 1],
            "b": lab[:, 2],
            "chroma": lch[:, 1],
            "hue_deg": lch[:, 2],
            "r_chrom": rgb8[:, 0] / s[:, 0],
            "g_chrom": rgb8[:, 1] / s[:, 0],
            "lin_g_over_r": lin[:, 1] / (lin[:, 0] + eps),
            "lin_b_over_g": lin[:, 2] / (lin[:, 1] + eps),
        }
    )


def features_from_df(df: pd.DataFrame) -> pd.DataFrame:
    return features_from_rgb8(df[["R", "G", "B"]].to_numpy())
