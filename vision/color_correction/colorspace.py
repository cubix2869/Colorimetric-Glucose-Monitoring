"""Colour-space conversions used throughout the platform.

Every function works on numpy arrays whose last axis has length 3, so the same
code converts a single colour, a list of colours or a whole H x W x 3 image.

Conventions
-----------
* Encoded RGB ("sRGB", "Display P3") values are floats in [0, 1].
* Linear RGB is scene-referred relative to the encoding's primaries, [0, 1].
* XYZ is normalised so that the reference white has Y = 1 (not 100).
* CIELAB uses the CIE 1976 definition with a configurable reference white;
  the default is D65 to match the original project (colorspacious "sRGB255"
  -> "CIELab" uses D65 with the same matrix).

References
----------
* IEC 61966-2-1:1999 (sRGB transfer function and primaries).
* SMPTE EG 432-1 / Apple Display P3 (P3 primaries, D65 white, sRGB curve).
* CIE 15:2004 Colorimetry (CIELAB definition).
* Sharma, Wu & Dalal (2005), "The CIEDE2000 color-difference formula:
  implementation notes, supplementary test data, and mathematical
  observations", Color Res. Appl. 30(1):21-30.
* Lam (1985) / Lindbloom: Bradford chromatic adaptation transform.
"""
from __future__ import annotations

import re
from typing import Literal

import numpy as np

ArrayLike = np.ndarray | list | tuple

# Reference whites (CIE 1931 2 degree observer), Y normalised to 1.
WHITE_D65 = np.array([0.95047, 1.0, 1.08883])
WHITE_D50 = np.array([0.96422, 1.0, 0.82521])

# sRGB (D65) linear RGB -> XYZ, IEC 61966-2-1.
M_SRGB_TO_XYZ = np.array(
    [
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ]
)
M_XYZ_TO_SRGB = np.linalg.inv(M_SRGB_TO_XYZ)

# Display P3 (D65) linear RGB -> XYZ.
M_P3_TO_XYZ = np.array(
    [
        [0.4865709, 0.2656677, 0.1982173],
        [0.2289746, 0.6917385, 0.0792869],
        [0.0000000, 0.0451134, 1.0439444],
    ]
)
M_XYZ_TO_P3 = np.linalg.inv(M_P3_TO_XYZ)

# Bradford cone-response matrix.
M_BRADFORD = np.array(
    [
        [0.8951, 0.2664, -0.1614],
        [-0.7502, 1.7135, 0.0367],
        [0.0389, -0.0685, 1.0296],
    ]
)

ColourSpace = Literal["srgb", "display-p3"]

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


class ColourInputError(ValueError):
    """Raised when a colour value cannot be parsed or is out of range."""


# --------------------------------------------------------------------------
# Parsing helpers
# --------------------------------------------------------------------------
def parse_hex(hex_str: str) -> np.ndarray:
    """Parse '#rrggbb' (or 'rrggbb') into 8-bit integer RGB.

    Short forms (#abc), alpha (#rrggbbaa) and named colours are rejected so the
    caller never silently analyses something different from what was typed.
    """
    if not isinstance(hex_str, str):
        raise ColourInputError("HEX colour must be a string")
    m = _HEX_RE.match(hex_str.strip())
    if not m:
        raise ColourInputError(f"Invalid HEX colour {hex_str!r}; expected #RRGGBB")
    h = m.group(1)
    return np.array([int(h[i : i + 2], 16) for i in (0, 2, 4)], dtype=np.int64)


def rgb8_to_hex(rgb: ArrayLike) -> str:
    arr = np.asarray(rgb)
    if arr.shape != (3,):
        raise ColourInputError("rgb8_to_hex expects exactly three channels")
    if np.any(arr < 0) or np.any(arr > 255):
        raise ColourInputError("8-bit RGB channels must be within 0..255")
    r, g, b = (int(round(float(v))) for v in arr)
    return f"#{r:02x}{g:02x}{b:02x}"


def parse_rgb_string(s: str) -> np.ndarray:
    """Parse strings such as 'rgb(165, 159, 91)' (whitespace/newlines tolerated)."""
    nums = re.findall(r"-?\d+(?:\.\d+)?", s or "")
    if len(nums) != 3:
        raise ColourInputError(f"Could not parse RGB string {s!r}")
    arr = np.array([float(n) for n in nums])
    if np.any(arr < 0) or np.any(arr > 255):
        raise ColourInputError(f"RGB values out of 0..255 in {s!r}")
    return arr


# --------------------------------------------------------------------------
# Transfer functions
# --------------------------------------------------------------------------
def srgb_decode(v: ArrayLike) -> np.ndarray:
    """sRGB electro-optical transfer: encoded [0,1] -> linear [0,1].

    Display P3 uses the same piecewise curve.
    """
    v = np.asarray(v, dtype=float)
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def srgb_encode(v: ArrayLike) -> np.ndarray:
    """Inverse of :func:`srgb_decode`. Negative inputs are clipped to 0."""
    v = np.clip(np.asarray(v, dtype=float), 0.0, None)
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * np.power(v, 1 / 2.4) - 0.055)


# --------------------------------------------------------------------------
# RGB <-> XYZ <-> Lab
# --------------------------------------------------------------------------
def rgb_to_xyz(rgb: ArrayLike, space: ColourSpace = "srgb", encoded: bool = True) -> np.ndarray:
    rgb = np.asarray(rgb, dtype=float)
    lin = srgb_decode(rgb) if encoded else rgb
    m = M_SRGB_TO_XYZ if space == "srgb" else M_P3_TO_XYZ
    return lin @ m.T


def xyz_to_rgb(xyz: ArrayLike, space: ColourSpace = "srgb", encode: bool = True) -> np.ndarray:
    m = M_XYZ_TO_SRGB if space == "srgb" else M_XYZ_TO_P3
    lin = np.asarray(xyz, dtype=float) @ m.T
    return srgb_encode(lin) if encode else lin


_EPS = 216 / 24389  # (6/29)^3
_KAPPA = 24389 / 27


def xyz_to_lab(xyz: ArrayLike, white: np.ndarray = WHITE_D65) -> np.ndarray:
    t = np.asarray(xyz, dtype=float) / white
    f = np.where(t > _EPS, np.cbrt(t), (_KAPPA * t + 16) / 116)
    L = 116 * f[..., 1] - 16
    a = 500 * (f[..., 0] - f[..., 1])
    b = 200 * (f[..., 1] - f[..., 2])
    return np.stack([L, a, b], axis=-1)


def lab_to_xyz(lab: ArrayLike, white: np.ndarray = WHITE_D65) -> np.ndarray:
    lab = np.asarray(lab, dtype=float)
    fy = (lab[..., 0] + 16) / 116
    fx = fy + lab[..., 1] / 500
    fz = fy - lab[..., 2] / 200

    def finv(f: np.ndarray) -> np.ndarray:
        return np.where(f**3 > _EPS, f**3, (116 * f - 16) / _KAPPA)

    return np.stack([finv(fx), finv(fy), finv(fz)], axis=-1) * white


def rgb8_to_lab(rgb8: ArrayLike, space: ColourSpace = "srgb", white: np.ndarray = WHITE_D65) -> np.ndarray:
    """8-bit encoded RGB -> CIELAB (the original project's conversion when space='srgb')."""
    rgb8 = np.asarray(rgb8, dtype=float)
    if np.any(rgb8 < 0) or np.any(rgb8 > 255):
        raise ColourInputError("8-bit RGB channels must be within 0..255")
    xyz = rgb_to_xyz(rgb8 / 255.0, space=space)
    if not np.allclose(white, WHITE_D65):
        xyz = chromatic_adaptation(xyz, WHITE_D65, white)
    return xyz_to_lab(xyz, white)


def hex_to_lab(hex_str: str) -> np.ndarray:
    return rgb8_to_lab(parse_hex(hex_str))


def lab_to_lch(lab: ArrayLike) -> np.ndarray:
    """CIELAB -> (L*, C*ab, h_ab in degrees [0, 360))."""
    lab = np.asarray(lab, dtype=float)
    c = np.hypot(lab[..., 1], lab[..., 2])
    h = np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360
    return np.stack([lab[..., 0], c, h], axis=-1)


# --------------------------------------------------------------------------
# Chromatic adaptation
# --------------------------------------------------------------------------
def bradford_matrix(src_white: np.ndarray, dst_white: np.ndarray) -> np.ndarray:
    src = M_BRADFORD @ np.asarray(src_white, dtype=float)
    dst = M_BRADFORD @ np.asarray(dst_white, dtype=float)
    return np.linalg.inv(M_BRADFORD) @ np.diag(dst / src) @ M_BRADFORD


def chromatic_adaptation(xyz: ArrayLike, src_white: np.ndarray, dst_white: np.ndarray) -> np.ndarray:
    """Bradford von-Kries style adaptation of XYZ from one white to another."""
    return np.asarray(xyz, dtype=float) @ bradford_matrix(src_white, dst_white).T


# --------------------------------------------------------------------------
# Colour difference
# --------------------------------------------------------------------------
def delta_e76(lab1: ArrayLike, lab2: ArrayLike) -> np.ndarray:
    return np.linalg.norm(np.asarray(lab1, float) - np.asarray(lab2, float), axis=-1)


def delta_e2000(lab1: ArrayLike, lab2: ArrayLike, kL: float = 1, kC: float = 1, kH: float = 1) -> np.ndarray:
    """CIEDE2000 colour difference (Sharma et al. 2005), vectorised."""
    lab1 = np.asarray(lab1, dtype=float)
    lab2 = np.asarray(lab2, dtype=float)
    L1, a1, b1 = lab1[..., 0], lab1[..., 1], lab1[..., 2]
    L2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]

    C1 = np.hypot(a1, b1)
    C2 = np.hypot(a2, b2)
    Cbar = (C1 + C2) / 2
    G = 0.5 * (1 - np.sqrt(Cbar**7 / (Cbar**7 + 25.0**7)))
    a1p = (1 + G) * a1
    a2p = (1 + G) * a2
    C1p = np.hypot(a1p, b1)
    C2p = np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360

    dLp = L2 - L1
    dCp = C2p - C1p
    dhp = h2p - h1p
    dhp = np.where(dhp > 180, dhp - 360, dhp)
    dhp = np.where(dhp < -180, dhp + 360, dhp)
    dhp = np.where(C1p * C2p == 0, 0.0, dhp)
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dhp) / 2)

    Lbarp = (L1 + L2) / 2
    Cbarp = (C1p + C2p) / 2
    hsum = h1p + h2p
    habs = np.abs(h1p - h2p)
    hbarp = np.where(
        C1p * C2p == 0,
        hsum,
        np.where(habs <= 180, hsum / 2, np.where(hsum < 360, (hsum + 360) / 2, (hsum - 360) / 2)),
    )
    T = (
        1
        - 0.17 * np.cos(np.radians(hbarp - 30))
        + 0.24 * np.cos(np.radians(2 * hbarp))
        + 0.32 * np.cos(np.radians(3 * hbarp + 6))
        - 0.20 * np.cos(np.radians(4 * hbarp - 63))
    )
    dtheta = 30 * np.exp(-(((hbarp - 275) / 25) ** 2))
    Rc = 2 * np.sqrt(Cbarp**7 / (Cbarp**7 + 25.0**7))
    Sl = 1 + 0.015 * (Lbarp - 50) ** 2 / np.sqrt(20 + (Lbarp - 50) ** 2)
    Sc = 1 + 0.045 * Cbarp
    Sh = 1 + 0.015 * Cbarp * T
    Rt = -np.sin(np.radians(2 * dtheta)) * Rc
    return np.sqrt(
        (dLp / (kL * Sl)) ** 2
        + (dCp / (kC * Sc)) ** 2
        + (dHp / (kH * Sh)) ** 2
        + Rt * (dCp / (kC * Sc)) * (dHp / (kH * Sh))
    )
