"""BST experimental calibration card: geometry, patch design and rendering.

Layout (millimetres, card 90 x 55 mm, landscape):
  * four ArUco markers (DICT_4X4_50, ids 0-3) at the corners, 10 mm square,
    clockwise from top-left; they define the card plane for perspective
    correction.
  * a row of 6 neutral patches (white -> black) along the top,
  * a row of 6 chromatic patches along the bottom chosen to bracket the
    yellow -> green -> teal path of the original glucose-oxidase strips,
  * a central window (40 x 8 mm) where the test strip is laid so its reactive
    pad sits inside the "pad target" square.

IMPORTANT: the `design_srgb` values are what we *ask* a printer to print.
Ordinary printers do not reproduce them accurately, and paper, ink and fading
change them over time. A printed card is only a reference after its patches
have been measured (spectrophotometer or colorimeter, D65/2 deg) and stored as
a card profile (`measured_lab`). Without a measured profile the card still
fixes geometry, exposure and white balance consistently, but absolute
colorimetric accuracy is not established. A commercial reference target
(e.g. X-Rite ColorChecker) with published values is preferable for research.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

CARD_W_MM = 90.0
CARD_H_MM = 55.0
MARKER_MM = 10.0
MARKER_MARGIN_MM = 3.0
ARUCO_DICT = "DICT_4X4_50"
MARKER_IDS = (0, 1, 2, 3)  # TL, TR, BR, BL


@dataclass(frozen=True)
class Patch:
    name: str
    x_mm: float
    y_mm: float
    w_mm: float
    h_mm: float
    design_srgb: tuple[int, int, int]
    neutral: bool = False


def _patches() -> list[Patch]:
    neutrals = [
        ("white", (243, 243, 242)),
        ("grey_1", (200, 200, 200)),
        ("grey_2", (160, 160, 160)),
        ("grey_3", (122, 122, 121)),
        ("grey_4", (85, 85, 85)),
        ("black", (52, 52, 52)),
    ]
    # Chromatic patches bracketing the strip gamut (from the original data: yellow
    # rgb(165,159,91) at 62.5 mg/dL to teal-green rgb(82,130,91) at 3500 mg/dL),
    # plus a red and blue patch so a 3x3 matrix is well conditioned.
    chroma = [
        ("strip_yellow", (178, 170, 96)),
        ("strip_olive", (138, 150, 88)),
        ("strip_green", (98, 136, 86)),
        ("strip_teal", (84, 132, 104)),
        ("red", (175, 54, 60)),
        ("blue", (56, 61, 150)),
    ]
    out = []
    x0, pw, gap = 15.0, 8.5, 1.5  # last patch ends at 73.5 mm, clear of the 77 mm marker
    for i, (n, c) in enumerate(neutrals):
        out.append(Patch(n, x0 + i * (pw + gap), 4.0, pw, 9.0, c, neutral=True))
    for i, (n, c) in enumerate(chroma):
        out.append(Patch(n, x0 + i * (pw + gap), CARD_H_MM - 13.0, pw, 9.0, c))
    return out


PATCHES: list[Patch] = _patches()
STRIP_WINDOW = (25.0, 23.5, 40.0, 8.0)  # x, y, w, h in mm
PAD_TARGET = (40.0, 23.5, 8.0, 8.0)  # where the reactive pad should sit


def marker_corners_mm() -> dict[int, np.ndarray]:
    """Outer corners (TL,TR,BR,BL order inside each marker) in card mm coordinates."""
    m, s = MARKER_MARGIN_MM, MARKER_MM
    origins = {
        0: (m, m),
        1: (CARD_W_MM - m - s, m),
        2: (CARD_W_MM - m - s, CARD_H_MM - m - s),
        3: (m, CARD_H_MM - m - s),
    }
    return {
        i: np.array([[x, y], [x + s, y], [x + s, y + s], [x, y + s]], dtype=np.float32)
        for i, (x, y) in origins.items()
    }


@dataclass
class CardProfile:
    """Measured reference values for a specific printed card (or a default design profile)."""

    card_id: str = "bst-card-v1-design"
    measured: bool = False
    note: str = "Design sRGB values only; not measured. Absolute colour accuracy not established."
    patches: dict[str, dict] = field(default_factory=dict)

    @classmethod
    def design(cls) -> "CardProfile":
        return cls(patches={p.name: {"srgb": list(p.design_srgb), "neutral": p.neutral} for p in PATCHES})

    @classmethod
    def load(cls, path: Path) -> "CardProfile":
        return cls(**json.loads(Path(path).read_text()))

    def reference_srgb01(self, names: list[str]) -> np.ndarray:
        return np.array([self.patches[n]["srgb"] for n in names], float) / 255.0

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


def render_card(px_per_mm: float = 12.0, pad_rgb: tuple[int, int, int] | None = None,
                with_strip: bool = True) -> np.ndarray:
    """Render the card as an RGB uint8 image (ideal, unlit). Used for printing previews and
    for synthetic test-image generation."""
    import cv2

    W, H = int(round(CARD_W_MM * px_per_mm)), int(round(CARD_H_MM * px_per_mm))
    img = np.full((H, W, 3), 250, np.uint8)
    d = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, ARUCO_DICT))
    for mid, corners in marker_corners_mm().items():
        s = int(round(MARKER_MM * px_per_mm))
        mk = cv2.aruco.generateImageMarker(d, mid, s)
        x, y = (corners[0] * px_per_mm).round().astype(int)
        img[y : y + s, x : x + s] = mk[..., None]
    for p in PATCHES:
        x, y = int(round(p.x_mm * px_per_mm)), int(round(p.y_mm * px_per_mm))
        w, h = int(round(p.w_mm * px_per_mm)), int(round(p.h_mm * px_per_mm))
        img[y : y + h, x : x + w] = p.design_srgb
    # Strip window outline
    x, y, w, h = (np.array(STRIP_WINDOW) * px_per_mm).round().astype(int)
    cv2.rectangle(img, (x - 2, y - 2), (x + w + 1, y + h + 1), (120, 120, 120), 1)
    if with_strip:
        img[y : y + h, x : x + w] = (238, 238, 232)  # white plastic strip
        if pad_rgb is not None:
            px, py, pw, ph = (np.array(PAD_TARGET) * px_per_mm).round().astype(int)
            inset = int(round(0.6 * px_per_mm))
            img[py + inset : py + ph - inset, px + inset : px + pw - inset] = pad_rgb
    return img


def card_svg() -> str:
    """Printable SVG at true scale (mm). Print at 100 % with colour management off."""
    import cv2

    d = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, ARUCO_DICT))
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CARD_W_MM}mm" height="{CARD_H_MM}mm" '
        f'viewBox="0 0 {CARD_W_MM} {CARD_H_MM}">',
        f'<rect width="{CARD_W_MM}" height="{CARD_H_MM}" fill="rgb(250,250,250)" stroke="#999" stroke-width="0.2"/>',
    ]
    for mid, corners in marker_corners_mm().items():
        bits = cv2.aruco.generateImageMarker(d, mid, 6)  # 4x4 + 1-cell border each side
        cell = MARKER_MM / 6
        x0, y0 = corners[0]
        for r in range(6):
            for c in range(6):
                if bits[r, c] < 128:
                    parts.append(f'<rect x="{x0 + c * cell:.3f}" y="{y0 + r * cell:.3f}" width="{cell:.3f}" '
                                 f'height="{cell:.3f}" fill="#000"/>')
    for p in PATCHES:
        r, g, b = p.design_srgb
        parts.append(f'<rect x="{p.x_mm}" y="{p.y_mm}" width="{p.w_mm}" height="{p.h_mm}" fill="rgb({r},{g},{b})"/>')
    x, y, w, h = STRIP_WINDOW
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none" stroke="#777" stroke-width="0.25" '
                 'stroke-dasharray="1 0.6"/>')
    px, py, pw, ph = PAD_TARGET
    parts.append(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="none" stroke="#2f6f73" stroke-width="0.3"/>')
    parts.append(f'<text x="{x}" y="{y - 1.2}" font-size="2.2" font-family="Helvetica" fill="#444">'
                 'Place strip here, reactive pad inside the teal square</text>')
    parts.append(f'<text x="{MARKER_MARGIN_MM}" y="{CARD_H_MM - 0.8}" font-size="1.8" font-family="Helvetica" '
                 'fill="#666">BST card v1 - experimental, uncertified colours. Measure patches before research use.'
                 '</text>')
    parts.append("</svg>")
    return "\n".join(parts)
