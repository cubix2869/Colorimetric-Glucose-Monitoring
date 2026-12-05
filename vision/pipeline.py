"""Photo -> calibrated pad colour -> features, with quality gating.

Pipeline
  bytes -> safe decode (format/size limits, EXIF orientation, ICC -> sRGB,
  metadata discarded) -> calibration-card detection (ArUco + homography) ->
  perspective-corrected card -> reference patch sampling -> colour correction
  (linear RGB) -> reactive pad localisation (colour segmentation + erosion)
  -> quality metrics -> robust colour features.

If no card is visible the pipeline falls back to locating the pad in the
frame (or a user-supplied region) and marks the result `uncalibrated`.
Invalid photos are rejected with explicit reasons instead of producing a
number.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageOps

from vision.color_correction.calibration import ColourCorrection, fit_correction
from vision.color_correction.colorspace import (
    delta_e2000,
    lab_to_lch,
    rgb8_to_hex,
    rgb_to_xyz,
    srgb_decode,
    srgb_encode,
    xyz_to_lab,
)
from vision.detection.card import (
    ARUCO_DICT,
    CARD_H_MM,
    CARD_W_MM,
    MARKER_IDS,
    PAD_TARGET,
    PATCHES,
    STRIP_WINDOW,
    CardProfile,
    marker_corners_mm,
)

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 40_000_000
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "TIFF"}
PX_PER_MM = 12.0

# Quality thresholds (tuned on synthetic renders; see tests/test_vision.py).
BLUR_MIN = 25.0  # variance of Laplacian (used only when no card is present)
EDGE_BLUR_MAX_MM = 0.8  # 10-90 % width of the ArUco marker edges on the card; ~ Gaussian sigma 0.3 mm
MIN_NATIVE_PX_PER_MM = 6.0  # below this the card is too far away / too small in the frame
PATCH_SPREAD_MAX = 40.0  # 8-bit DN, p90-p10 within a printed (flat) patch
PATCH_LOO_OUTLIER = 8.0  # dE00 leave-one-out error marking a patch as inconsistent
PAD_MIN_PX = 18
CLIP_MAX_FRAC = 0.01
GLARE_MAX_FRAC = 0.03
UNIFORMITY_MAX_DE = 6.0
L_MIN, L_MAX = 12.0, 96.0


class ImageRejected(ValueError):
    def __init__(self, reason: str, code: str):
        super().__init__(reason)
        self.code = code


@dataclass
class DecodedImage:
    rgb: np.ndarray
    source_format: str
    colour_space: str
    icc_converted: bool
    width: int
    height: int


def decode_image(data: bytes) -> DecodedImage:
    if not data:
        raise ImageRejected("Empty file", "empty")
    if len(data) > MAX_BYTES:
        raise ImageRejected(f"File larger than {MAX_BYTES // 1024 // 1024} MB", "too_large")
    try:
        probe = Image.open(io.BytesIO(data))
        fmt = probe.format
        probe.verify()
    except Exception as e:  # noqa: BLE001 - any decoder error means a bad file
        raise ImageRejected(f"Not a readable image ({type(e).__name__})", "corrupt") from None
    if fmt not in ALLOWED_FORMATS:
        raise ImageRejected(f"Unsupported format {fmt}; use JPEG, PNG, WEBP or TIFF", "format")
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        im = Image.open(io.BytesIO(data))
        if im.width * im.height > MAX_PIXELS:
            raise ImageRejected("Image resolution too large", "too_large")
        im.load()
    except Image.DecompressionBombError:
        raise ImageRejected("Image resolution too large", "too_large") from None
    except ImageRejected:
        raise
    except Exception as e:  # noqa: BLE001
        raise ImageRejected(f"Image could not be decoded ({type(e).__name__})", "corrupt") from None
    im = ImageOps.exif_transpose(im)
    colour_space = "sRGB (assumed, no ICC profile)"
    converted = False
    icc = im.info.get("icc_profile")
    if icc:
        try:
            src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            desc = ImageCms.getProfileDescription(src).strip()
            colour_space = desc or "embedded ICC"
            if "srgb" not in desc.lower():
                im = ImageCms.profileToProfile(im.convert("RGB"), src, ImageCms.createProfile("sRGB"),
                                               renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
                                               outputMode="RGB")
                converted = True
        except Exception:  # noqa: BLE001 - malformed profile: fall back to sRGB assumption
            colour_space = "sRGB (embedded ICC unreadable)"
    rgb = np.asarray(im.convert("RGB"))  # metadata (EXIF, GPS) is not carried forward
    return DecodedImage(rgb, fmt, colour_space, converted, rgb.shape[1], rgb.shape[0])


def detect_card(rgb: np.ndarray) -> tuple[np.ndarray | None, int]:
    """Return homography image->card(px at PX_PER_MM) if >= 3 markers found, and marker count."""
    grey = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    d = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, ARUCO_DICT))
    params = cv2.aruco.DetectorParameters()
    det = cv2.aruco.ArucoDetector(d, params)
    corners, ids, _ = det.detectMarkers(grey)
    if ids is None:
        return None, 0
    ref = marker_corners_mm()
    src, dst = [], []
    found = 0
    for c, i in zip(corners, ids.ravel(), strict=False):
        if int(i) in MARKER_IDS:
            found += 1
            src.append(c.reshape(4, 2))
            dst.append(ref[int(i)] * PX_PER_MM)
    if found < 3:
        return None, found
    H, _ = cv2.findHomography(np.concatenate(src), np.concatenate(dst), cv2.RANSAC, 3.0)
    return H, found


def _rect_px(x, y, w, h, inset_frac=0.2):
    ix, iy = w * inset_frac, h * inset_frac
    return (int(round((x + ix) * PX_PER_MM)), int(round((y + iy) * PX_PER_MM)),
            int(round((w - 2 * ix) * PX_PER_MM)), int(round((h - 2 * iy) * PX_PER_MM)))


# Blank card-paper sample points (mm) used to estimate illumination non-uniformity.
_PAPER_POINTS_MM = [(x, y) for y in (17.0, 37.5) for x in np.linspace(16, 74, 8)] + \
    [(x, y) for x in (6.0, 84.0) for y in (20.0, 27.5, 35.0)]


def marker_edge_width_mm(card_rgb: np.ndarray) -> float:
    """Median 10-90 % edge width (mm) across the left/right edges of the four ArUco markers in the
    rectified card. A sharp print gives ~0.1-0.2 mm; Gaussian blur of sigma s mm gives ~2.56 s."""
    grey = cv2.cvtColor(card_rgb, cv2.COLOR_RGB2GRAY).astype(float)
    widths = []
    for c in marker_corners_mm().values():
        y0, y1 = float(c[:, 1].min()), float(c[:, 1].max())
        for x_edge, sign in ((float(c[:, 0].min()), 1), (float(c[:, 0].max()), -1)):
            for y_mm in np.linspace(y0 + 0.25 * (y1 - y0), y1 - 0.25 * (y1 - y0), 5):
                y = int(round(y_mm * PX_PER_MM))
                xa, xb = int(round((x_edge - 1.2) * PX_PER_MM)), int(round((x_edge + 1.2) * PX_PER_MM))
                if xa < 0 or xb >= grey.shape[1] or y >= grey.shape[0]:
                    continue
                prof = grey[y, xa:xb] if sign > 0 else grey[y, xa:xb][::-1]
                hi, lo = np.percentile(prof, 95), np.percentile(prof, 5)
                if hi - lo < 40:  # marker not visible here (occluded)
                    continue
                n = (prof - lo) / (hi - lo)  # paper (1) -> black marker border (0)
                i90, i10 = int(np.argmax(n < 0.9)), int(np.argmax(n < 0.1))
                if i10 > i90:
                    widths.append((i10 - i90) / PX_PER_MM)
    return float(np.median(widths)) if len(widths) >= 4 else float("nan")


def native_px_per_mm(H: np.ndarray) -> float:
    """Image pixels per card millimetre (geometric mean over the card), from the homography."""
    Hi = np.linalg.inv(H)
    pts = np.float32([[0, 0], [CARD_W_MM, 0], [CARD_W_MM, CARD_H_MM], [0, CARD_H_MM]]) * PX_PER_MM
    img = cv2.perspectiveTransform(pts[None], Hi)[0]
    area = 0.5 * abs(np.dot(img[:, 0], np.roll(img[:, 1], 1)) - np.dot(img[:, 1], np.roll(img[:, 0], 1)))
    return float(np.sqrt(area / (CARD_W_MM * CARD_H_MM)))


def flat_field(card_rgb: np.ndarray) -> tuple[np.ndarray, float]:
    """Estimate a planar illumination gradient from blank paper and divide it out (linear light).

    Returns the corrected card and the measured peak-to-peak illumination variation (fraction).
    """
    lin = srgb_decode(card_rgb.astype(float) / 255.0)
    pts, vals = [], []
    r = int(1.0 * PX_PER_MM)
    for x_mm, y_mm in _PAPER_POINTS_MM:
        x, y = int(x_mm * PX_PER_MM), int(y_mm * PX_PER_MM)
        patch = lin[max(0, y - r): y + r, max(0, x - r): x + r].reshape(-1, 3)
        if len(patch):
            med = np.median(patch, 0)
            spread = np.percentile(patch, 90, 0) - np.percentile(patch, 10, 0)
            # Blank paper is flat; skip samples crossed by a finger, shadow edge or object.
            if spread.max() <= 0.25 * max(med.mean(), 1e-6):
                pts.append((x, y))
                vals.append(med)
    if len(pts) >= 6:
        # Paper has one colour under one light: drop samples whose chromaticity differs from the
        # majority (an object covering the sample), whatever the colour cast of the light.
        v = np.array(vals)
        chrom = v / np.clip(v.sum(1, keepdims=True), 1e-6, None)
        ok = np.abs(chrom - np.median(chrom, 0)).max(1) <= 0.04
        pts = [p for p, k in zip(pts, ok, strict=True) if k]
        vals = [x for x, k in zip(vals, ok, strict=True) if k]
    if len(pts) < 6:
        return card_rgb.copy(), float("nan")
    pts = np.array(pts, float)
    vals = np.array(vals)
    A = np.column_stack([np.ones(len(pts)), pts])
    y_ = vals.mean(1)
    keep = np.ones(len(y_), bool)
    for _ in range(3):  # robust refit: drop samples far below/above the fitted plane
        coef, *_ = np.linalg.lstsq(A[keep], y_[keep], rcond=None)
        rel = np.abs(y_ - A @ coef) / np.clip(A @ coef, 1e-6, None)
        new_keep = rel <= 0.12
        if new_keep.sum() < 6 or (new_keep == keep).all():
            break
        keep = new_keep
    A = A[keep]
    Hc, Wc = card_rgb.shape[:2]
    yy, xx = np.mgrid[0:Hc, 0:Wc]
    field_ = coef[0] + coef[1] * xx + coef[2] * yy
    mean = float(np.mean(A @ coef))
    variation = float((field_.max() - field_.min()) / mean) if mean > 0 else 0.0
    gain = np.clip(mean / np.clip(field_, 1e-4, None), 0.5, 2.0)
    corrected = srgb_encode(np.clip(lin * gain[..., None], 0, 1))
    return np.round(corrected * 255).astype(np.uint8), variation


def _lab_of(rgb01: np.ndarray) -> np.ndarray:
    return xyz_to_lab(rgb_to_xyz(rgb01))


def locate_pad(region_rgb: np.ndarray, white_rgb01: np.ndarray | None = None) -> tuple[np.ndarray, tuple] | None:
    """Find the reactive pad inside a region: pixels clearly different from the strip's white
    plastic, largest connected component, eroded to exclude boundaries. Returns (mask, bbox)."""
    lab = _lab_of(region_rgb.astype(float) / 255.0)
    if white_rgb01 is None:
        # strip white ~ brightest 10% of the region
        L = lab[..., 0]
        white = np.median(lab[L >= np.percentile(L, 90)], axis=0)
    else:
        white = _lab_of(white_rgb01)
    de = delta_e2000(lab, white[None, None, :])
    chroma = np.hypot(lab[..., 1], lab[..., 2])
    cand = ((de > 8) & (chroma > 6)).astype(np.uint8)
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lbl, stats, _ = cv2.connectedComponentsWithStats(cand, 8)
    if n <= 1:
        return None
    best = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    x, y, w, h, area = stats[best]
    if area < PAD_MIN_PX * PAD_MIN_PX:
        return None
    aspect = w / h if h else 0
    if not 0.4 <= aspect <= 2.5 or area / (w * h) < 0.6:
        return None
    mask = (lbl == best).astype(np.uint8)
    k = max(3, int(0.15 * min(w, h)) | 1)
    mask = cv2.erode(mask, np.ones((k, k), np.uint8))
    if mask.sum() < (PAD_MIN_PX // 2) ** 2:
        return None
    return mask.astype(bool), (int(x), int(y), int(w), int(h))


def find_pad_without_card(rgb: np.ndarray, roi: tuple[float, float, float, float] | None):
    H, W = rgb.shape[:2]
    if roi is not None:
        x, y, w, h = roi
        if not (0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1 and 0 < h <= 1):
            raise ImageRejected("Region of interest must be given as fractions of the image", "bad_roi")
        x0, y0 = int(x * W), int(y * H)
        x1, y1 = min(W, int((x + w) * W)), min(H, int((y + h) * H))
    else:  # centre guide region used by the app's alignment overlay
        x0, y0, x1, y1 = int(0.2 * W), int(0.3 * H), int(0.8 * W), int(0.7 * H)
    region = rgb[y0:y1, x0:x1]
    if region.size == 0:
        raise ImageRejected("Empty region of interest", "bad_roi")
    scale = 1.0
    if max(region.shape[:2]) > 900:
        scale = 900 / max(region.shape[:2])
        region = cv2.resize(region, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    found = locate_pad(region)
    return region, found, scale


@dataclass
class AnalysisResult:
    status: str  # accepted | rejected
    calibrated: bool
    reasons: list[dict] = field(default_factory=list)  # {code, message, severity}
    quality: dict = field(default_factory=dict)
    colour: dict = field(default_factory=dict)
    features: dict = field(default_factory=dict)
    correction: dict | None = None
    patches: list[dict] = field(default_factory=list)
    image: dict = field(default_factory=dict)
    pad_bbox_rectified: tuple | None = None
    rectified_preview: np.ndarray | None = None
    corrected_preview: np.ndarray | None = None

    def add(self, code: str, message: str, severity: str = "error"):
        self.reasons.append({"code": code, "message": message, "severity": severity})

    def to_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k not in ("rectified_preview", "corrected_preview")}
        return d


def pad_features(pixels_rgb8: np.ndarray, correction: ColourCorrection | None, white_lab: np.ndarray | None) -> dict:
    px = pixels_rgb8.reshape(-1, 3).astype(float) / 255.0
    if correction is not None:
        px = correction.apply_encoded(px)
    lab = _lab_of(px)
    med_rgb = np.median(px, 0)
    # 10 % trimmed mean in Lab
    order = np.argsort(lab[:, 0])
    k = int(0.1 * len(order))
    trimmed = lab[order[k : len(order) - k]].mean(0) if len(order) > 10 else lab.mean(0)
    med_lab = _lab_of(med_rgb)
    lch = lab_to_lch(med_lab)
    de_spread = delta_e2000(lab, med_lab[None, :])
    q = np.percentile(lab, [5, 25, 50, 75, 95], axis=0)
    hist, _ = np.histogram(lab_to_lch(lab)[:, 2], bins=18, range=(0, 360))
    out = {
        "n_pixels": len(px),
        "rgb8_median": (med_rgb * 255).round(2).tolist(),
        "rgb8_mean": (px.mean(0) * 255).round(2).tolist(),
        "hex": rgb8_to_hex(np.clip(np.round(med_rgb * 255), 0, 255)),
        "lab_median": med_lab.round(3).tolist(),
        "lab_mean": lab.mean(0).round(3).tolist(),
        "lab_trimmed_mean": trimmed.round(3).tolist(),
        "lab_std": lab.std(0).round(3).tolist(),
        "lab_quantiles": {str(p): q[i].round(3).tolist() for i, p in enumerate([5, 25, 50, 75, 95])},
        "chroma": float(lch[1]),
        "hue_deg": float(lch[2]),
        "uniformity_dE00_p90": float(np.percentile(de_spread, 90)),
        "hue_histogram": hist.tolist(),
    }
    if white_lab is not None:
        out["relative_to_white"] = {
            "dL": float(med_lab[0] - white_lab[0]),
            "da": float(med_lab[1] - white_lab[1]),
            "db": float(med_lab[2] - white_lab[2]),
            "dE00": float(delta_e2000(med_lab, white_lab)),
        }
    return out


def analyse(data: bytes, roi: tuple[float, float, float, float] | None = None,
            profile: CardProfile | None = None, method: str = "ccm_affine",
            reaction_seconds: float | None = None, reaction_window: tuple[float, float] | None = None
            ) -> AnalysisResult:
    """Analyse a photo. Any rejection becomes a 'rejected' result, never an exception."""
    try:
        return _analyse(data, roi, profile, method, reaction_seconds, reaction_window)
    except ImageRejected as e:
        r = AnalysisResult("rejected", False)
        r.add(e.code, str(e))
        return r


def _analyse(data: bytes, roi: tuple[float, float, float, float] | None,
             profile: CardProfile | None, method: str,
             reaction_seconds: float | None, reaction_window: tuple[float, float] | None
             ) -> AnalysisResult:
    if profile is None:
        from vision.detection.card_profile import default_profile

        profile = default_profile()
    try:
        dec = decode_image(data)
    except ImageRejected as e:
        r = AnalysisResult("rejected", False)
        r.add(e.code, str(e))
        return r
    rgb = dec.rgb
    res = AnalysisResult("accepted", False)
    res.image = {"width": dec.width, "height": dec.height, "format": dec.source_format,
                 "colour_space": dec.colour_space, "icc_converted": dec.icc_converted,
                 "metadata_retained": False}
    if min(rgb.shape[:2]) < 200:
        res.add("too_small", "Image is too small; move closer or use a higher resolution")
        res.status = "rejected"
        return res

    H, n_markers = detect_card(rgb)
    res.quality["markers_found"] = n_markers
    if H is not None:
        Wc, Hc = int(CARD_W_MM * PX_PER_MM), int(CARD_H_MM * PX_PER_MM)
        card = cv2.warpPerspective(rgb, H, (Wc, Hc), flags=cv2.INTER_AREA)
        res.rectified_preview = card
        card, illum_var = flat_field(card)
        if not np.isfinite(illum_var):
            res.quality["illumination_variation"] = None
            res.add("card_obscured", "Too little blank card is visible to check the lighting; uncover the card",
                    "warning")
        else:
            res.quality["illumination_variation"] = illum_var
        if np.isfinite(illum_var) and illum_var > 0.35:
            res.add("uneven_lighting", "Lighting is very uneven across the card; avoid shadows", "warning")
        grey = cv2.cvtColor(card, cv2.COLOR_RGB2GRAY)
        sharp = float(cv2.Laplacian(grey, cv2.CV_64F).var())
        res.quality["sharpness_laplacian_var"] = sharp
        # Physical blur estimate: how wide (in mm on the card) the sharp marker edges have become.
        # Independent of how large the card is in the frame, unlike the Laplacian variance.
        edge_mm = marker_edge_width_mm(res.rectified_preview)
        res.quality["edge_blur_mm"] = edge_mm if np.isfinite(edge_mm) else None
        if (np.isfinite(edge_mm) and edge_mm > EDGE_BLUR_MAX_MM) or (not np.isfinite(edge_mm) and sharp < BLUR_MIN):
            res.add("blurry", "Image out of focus; hold the camera steady and tap to focus")
        native = native_px_per_mm(H)
        res.quality["native_px_per_mm"] = native
        if native < MIN_NATIVE_PX_PER_MM:
            res.add("too_far", "The card is small in the picture; move the camera closer", "warning")
        if n_markers == 3:
            res.add("card_partial", "3 of 4 calibration markers visible; geometry estimated from 3 markers",
                    "warning")
        names, meas, clipped, obscured = [], [], [], []
        for p in PATCHES:
            x, y, w, h = _rect_px(p.x_mm, p.y_mm, p.w_mm, p.h_mm)
            patch = card[y : y + h, x : x + w].reshape(-1, 3).astype(float)
            names.append(p.name)
            meas.append(np.median(patch, 0) / 255.0)
            clipped.append(bool(((patch >= 253).any(axis=1)).mean() > 0.05 or ((patch <= 2).all(axis=1)).mean() > 0.05))
            # A printed patch is flat: a large spread inside it means a shadow edge, finger or object.
            spread = np.percentile(patch, 90, axis=0) - np.percentile(patch, 10, axis=0)
            obscured.append(bool(spread.max() > PATCH_SPREAD_MAX))
        meas = np.array(meas)
        clipped = np.array(clipped)
        obscured = np.array(obscured) & ~clipped
        res.quality["clipped_patches"] = [n for n, c in zip(names, clipped, strict=False) if c]
        res.quality["obscured_patches"] = [n for n, c in zip(names, obscured, strict=False) if c]
        if obscured.any():
            res.add("patch_obscured", "Some reference patches are partly covered or shadowed and were excluded",
                    "warning")
        white_L = float(_lab_of(meas[names.index("white")])[0])
        res.quality["white_patch_L"] = white_L
        if clipped.sum() >= 3:
            res.add("overexposed", "Image overexposed: several reference patches are clipped")
        elif clipped.any():
            res.add("patch_clipped", "Some reference patches are clipped and were excluded from calibration",
                    "warning")
        if white_L < 35:
            res.add("underexposed", "Insufficient lighting: the white reference patch is too dark")
        ref = profile.reference_srgb01(names)
        neutral = np.array([profile.patches[n]["neutral"] for n in names])
        use = ~clipped & ~obscured
        if use.sum() < 6:
            res.add("too_few_patches", "Too few usable reference patches for calibration; uncover the card")
        try:
            corr = fit_correction(meas[use], ref[use], method, neutral_mask=neutral[use])
            # Robustness: a uniformly covered patch passes the flatness test but disagrees with the
            # others. Drop the single worst leave-one-out outlier (if extreme) and refit once.
            loo = np.array(corr.loo_delta_e) if corr.loo_delta_e else np.array([])
            if len(loo) == use.sum() and len(loo) > 6:
                worst = int(np.argmax(loo))
                if loo[worst] > PATCH_LOO_OUTLIER and loo[worst] > 4 * np.median(loo):
                    idx = np.flatnonzero(use)[worst]
                    use[idx] = False
                    res.quality["outlier_patches"] = [names[idx]]
                    res.add("patch_outlier", f"Reference patch '{names[idx]}' disagrees with the rest of the card "
                            "(covered or damaged?) and was excluded", "warning")
                    corr = fit_correction(meas[use], ref[use], method, neutral_mask=neutral[use])
            res.calibrated = True
            res.correction = corr.to_dict() | {"card_profile": profile.card_id, "card_measured": profile.measured}
            if not profile.measured:
                res.add("card_unmeasured", "Calibration card patches are design values, not measured; "
                        "absolute colour accuracy is not established", "warning")
        except Exception as e:  # noqa: BLE001
            corr = None
            res.add("calibration_failed", f"Colour correction failed: {e}")
        corrected_meas = corr.apply_encoded(meas) if corr is not None else meas
        res.patches = [
            {"name": n, "measured_rgb8": (m * 255).round(1).tolist(), "reference_rgb8": (r * 255).round(1).tolist(),
             "corrected_rgb8": (c * 255).round(1).tolist(),
             "dE00_before": float(delta_e2000(_lab_of(m), _lab_of(r))),
             "dE00_after": float(delta_e2000(_lab_of(c), _lab_of(r)))}
            for n, m, r, c in zip(names, meas, ref, corrected_meas, strict=False)
        ]
        if corr is not None:
            res.corrected_preview = (corr.apply_encoded(card.astype(float) / 255.0) * 255).round().astype(np.uint8)
        # Strip window and pad
        x, y, w, h = _rect_px(*STRIP_WINDOW, inset_frac=0.0)
        window = card[y : y + h, x : x + w]
        white_meas = meas[names.index("white")]
        found = locate_pad(window)
        raw_window = res.rectified_preview[y : y + h, x : x + w]
        if found is None and (raw_window >= 254).all(axis=2).mean() > 0.03:
            res.add("glare", "Excessive glare detected over the strip; tilt the phone or diffuse the light")
            res.status = "rejected"
            return res
        # Glare that washes out part of the pad leaves a smaller, still-coloured region that the
        # pad finder accepts, so also look for saturation in the target square itself.
        tx, ty, tw, th = _rect_px(*PAD_TARGET, inset_frac=0.0)
        target_raw = res.rectified_preview[ty : ty + th, tx : tx + tw]
        sat = float((target_raw >= 250).all(axis=2).mean()) if target_raw.size else 0.0
        res.quality["target_saturated_fraction"] = sat
        pad_area_frac = (found[1][2] * found[1][3]) / max(tw * th, 1) if found is not None else None
        if found is not None and sat > 0.1 and pad_area_frac < 0.6:
            res.add("glare", "Glare is washing out part of the pad; tilt the phone or diffuse the light")
            res.status = "rejected"
            return res
        if found is None:
            res.add("strip_not_detected", "No reacted pad found in the strip window; place the strip with "
                    "its pad inside the teal square")
            res.status = "rejected"
            return res
        mask, (bx, by, bw, bh) = found
        res.pad_bbox_rectified = (x + bx, y + by, bw, bh)
        tx = (PAD_TARGET[0] - STRIP_WINDOW[0]) * PX_PER_MM
        centre_offset_mm = abs((bx + bw / 2) - (tx + PAD_TARGET[2] * PX_PER_MM / 2)) / PX_PER_MM
        res.quality["pad_offset_from_target_mm"] = float(centre_offset_mm)
        if centre_offset_mm > 8:
            res.add("pad_off_target", "Pad is not inside the target square", "warning")
        pad_px = window[mask]
        white_lab = _lab_of(corr.apply_encoded(white_meas)) if corr is not None else _lab_of(white_meas)
    else:
        if n_markers:
            res.add("card_partial", f"Only {n_markers} of 4 calibration markers visible", "warning")
        res.add("calibration_missing", "Calibration card not detected; colour values are uncorrected camera "
                "sRGB and depend on lighting and phone processing", "warning")
        region, found, scale = find_pad_without_card(rgb, roi)
        grey = cv2.cvtColor(region, cv2.COLOR_RGB2GRAY)
        sharp = float(cv2.Laplacian(grey, cv2.CV_64F).var())
        res.quality["sharpness_laplacian_var"] = sharp
        if sharp < BLUR_MIN * 0.5:
            res.add("blurry", "Image out of focus; hold the camera steady and tap to focus")
        if found is None:
            res.add("strip_not_detected", "Strip pad not detected in the guide area")
            res.status = "rejected"
            return res
        mask, _bbox = found
        pad_px = region[mask]
        corr = None
        white_lab = None

    # Exposure / glare checks on the pad itself
    clip_frac = float((pad_px >= 254).any(axis=1).mean())
    dark_frac = float((pad_px <= 2).all(axis=1).mean())
    res.quality["pad_clipped_fraction"] = clip_frac
    if clip_frac > CLIP_MAX_FRAC:
        res.add("overexposed", "Pad is overexposed; reduce light or exposure")
    if dark_frac > 0.05:
        res.add("underexposed", "Pad is underexposed; insufficient lighting")
    lab_px = _lab_of(pad_px.astype(float) / 255.0)
    med = np.median(lab_px, 0)
    glare = float(((lab_px[:, 0] > med[0] + 15) & (np.hypot(lab_px[:, 1], lab_px[:, 2]) < 0.5 *
                                                     np.hypot(med[1], med[2]))).mean())
    res.quality["glare_fraction"] = glare
    if glare > GLARE_MAX_FRAC:
        res.add("glare", "Excessive glare detected on the pad; tilt the phone or diffuse the light")
    feats = pad_features(pad_px, corr, white_lab)
    res.colour = {k: feats[k] for k in ("rgb8_median", "hex", "lab_median", "chroma", "hue_deg")}
    res.features = feats
    res.quality["pad_pixels"] = feats["n_pixels"]
    res.quality["uniformity_dE00_p90"] = feats["uniformity_dE00_p90"]
    if feats["uniformity_dE00_p90"] > UNIFORMITY_MAX_DE:
        res.add("non_uniform", "Pad colour is uneven (shadow, reflection or incomplete wetting)", "warning")
    if not L_MIN <= feats["lab_median"][0] <= L_MAX:
        res.add("exposure_extreme", "Pad lightness outside the usable range")
    if reaction_window is not None:
        if reaction_seconds is None:
            res.add("reaction_time_unknown", "Reaction time not recorded", "warning")
        elif not reaction_window[0] <= reaction_seconds <= reaction_window[1]:
            code = "reaction_incomplete" if reaction_seconds < reaction_window[0] else "reaction_overdue"
            res.add(code, f"Photo taken at {reaction_seconds:.0f}s; validated window is "
                    f"{reaction_window[0]:.0f}-{reaction_window[1]:.0f}s")
    if any(r["severity"] == "error" for r in res.reasons):
        res.status = "rejected"
    return res


def _to_png(rgb: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", rgb[..., ::-1])
    return buf.tobytes()


def srgb01_to_lab(rgb01: np.ndarray) -> np.ndarray:
    return _lab_of(rgb01)


__all__ = [
    "AnalysisResult",
    "ImageRejected",
    "analyse",
    "decode_image",
    "detect_card",
    "srgb01_to_lab",
    "srgb_decode",
    "srgb_encode",
]
