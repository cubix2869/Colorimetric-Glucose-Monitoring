"""Synthetic photo generator for testing the vision pipeline.

DATA CATEGORY: SYNTHETIC / AUGMENTED. These images are rendered, not
photographed. They exercise geometry, quality checks and colour correction
under controlled distortions; they are never used to train or score the
concentration model.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from vision.color_correction.colorspace import srgb_decode, srgb_encode
from vision.detection.card import render_card


@dataclass
class Scene:
    pad_rgb: tuple[int, int, int] = (120, 146, 86)
    with_card: bool = True
    with_strip: bool = True
    illuminant_gain: tuple[float, float, float] = (1.0, 1.0, 1.0)  # linear-light colour cast
    exposure: float = 1.0
    rotation_deg: float = 8.0
    tilt: float = 0.08  # perspective strength
    scale: float = 0.75  # fraction of frame width occupied by the card
    blur_sigma: float = 0.0
    noise_sigma: float = 1.5  # in 8-bit DN
    glare: bool = False
    shading: float = 0.0  # 0..1 linear illumination gradient across the frame
    jpeg_quality: int | None = 90
    size: tuple[int, int] = (1600, 1200)
    background: tuple[int, int, int] = (90, 84, 78)
    seed: int = 0


def render_scene(s: Scene) -> np.ndarray:
    """Return an RGB uint8 image."""
    rng = np.random.default_rng(s.seed)
    W, H = s.size
    bg = np.empty((H, W, 3), np.float32)
    bg[:] = s.background
    bg += rng.normal(0, 4, bg.shape).astype(np.float32)  # textured table
    if s.with_card:
        card = render_card(px_per_mm=12, pad_rgb=s.pad_rgb if s.with_strip else None, with_strip=s.with_strip)
    else:
        # A bare strip (white plastic with a pad) on the table.
        card = np.full((96, 480, 3), 238, np.uint8)
        if s.pad_rgb is not None:
            card[12:84, 180:252] = s.pad_rgb
    ch, cw = card.shape[:2]
    target_w = s.scale * W
    k = target_w / cw
    cx, cy = W / 2, H / 2
    src = np.float32([[0, 0], [cw, 0], [cw, ch], [0, ch]])
    dst = np.float32([[-cw / 2, -ch / 2], [cw / 2, -ch / 2], [cw / 2, ch / 2], [-cw / 2, ch / 2]]) * k
    th = np.radians(s.rotation_deg)
    R = np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]], np.float32)
    dst = dst @ R.T
    # perspective: shrink the top edge
    dst[0, 0] += s.tilt * target_w * 0.5
    dst[1, 0] -= s.tilt * target_w * 0.5
    dst += np.float32([cx, cy])
    Hm = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(card, Hm, (W, H), flags=cv2.INTER_AREA)
    mask = cv2.warpPerspective(np.full((ch, cw), 255, np.uint8), Hm, (W, H)) > 127
    img = bg.copy()
    img[mask] = warped[mask]

    # Lighting in linear light
    lin = srgb_decode(np.clip(img, 0, 255) / 255.0)
    lin = lin * np.array(s.illuminant_gain, np.float32) * s.exposure
    if s.shading > 0:
        ramp = np.linspace(1 - s.shading / 2, 1 + s.shading / 2, W, dtype=np.float32)
        lin = lin * ramp[None, :, None]
    if s.glare:
        yy, xx = np.mgrid[0:H, 0:W]
        gx, gy = cx + 0.02 * W, cy
        g = np.exp(-(((xx - gx) ** 2 + (yy - gy) ** 2) / (2 * (0.03 * W) ** 2)))
        lin = lin + 1.5 * g[..., None]
    img = srgb_encode(lin) * 255
    if s.blur_sigma > 0:
        img = cv2.GaussianBlur(img.astype(np.float32), (0, 0), s.blur_sigma)
    img = img + rng.normal(0, s.noise_sigma, img.shape)
    img = np.clip(np.round(img), 0, 255).astype(np.uint8)
    if s.jpeg_quality:
        ok, buf = cv2.imencode(".jpg", img[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, s.jpeg_quality])
        img = cv2.imdecode(buf, cv2.IMREAD_COLOR)[..., ::-1]
    return img


def encode_jpeg(rgb: np.ndarray, quality: int = 92) -> bytes:
    ok, buf = cv2.imencode(".jpg", rgb[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes()
