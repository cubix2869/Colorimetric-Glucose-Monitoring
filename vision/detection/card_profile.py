"""Create a MEASURED calibration-card profile from instrument readings.

Home-printed cards do not reproduce the design colours exactly. Measuring each patch with a
spectrophotometer or colorimeter (CIELAB) and loading the result removes that error and the
`card_unmeasured` warning.

    python -m vision.detection.card_profile measurements.csv --card-id my-card-2027-01 \
        --illuminant D50 --instrument "X-Rite i1Pro 3, M0" --out data/local/card_profile.json
    export BST_CARD_PROFILE=data/local/card_profile.json   # the scanner then uses it

CSV columns: patch,L,a,b  (patch names as on the card: white, grey_1 ... blue).
"""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from vision.color_correction.colorspace import (
    WHITE_D50,
    WHITE_D65,
    chromatic_adaptation,
    lab_to_xyz,
    xyz_to_rgb,
)
from vision.detection.card import PATCHES, CardProfile

WHITES = {"D65": WHITE_D65, "D50": WHITE_D50}


class ProfileError(ValueError):
    pass


def profile_from_measurements(df: pd.DataFrame, card_id: str, illuminant: str = "D50",
                              instrument: str = "") -> tuple[CardProfile, list[str]]:
    if illuminant not in WHITES:
        raise ProfileError(f"illuminant must be one of {list(WHITES)}")
    cols = {c.lower().strip(): c for c in df.columns}
    for c in ("patch", "l", "a", "b"):
        if c not in cols:
            raise ProfileError("CSV needs columns patch,L,a,b")
    names = {p.name: p for p in PATCHES}
    got = {}
    warnings = []
    for _, r in df.iterrows():
        n = str(r[cols["patch"]]).strip()
        if n not in names:
            raise ProfileError(f"unknown patch '{n}' (expected {sorted(names)})")
        lab = np.array([float(r[cols["l"]]), float(r[cols["a"]]), float(r[cols["b"]])])
        if not (0 <= lab[0] <= 100) or np.any(np.abs(lab[1:]) > 128) or not np.all(np.isfinite(lab)):
            raise ProfileError(f"patch '{n}': L*a*b* out of range")
        got.setdefault(n, []).append(lab)
    missing = sorted(set(names) - set(got))
    if missing:
        raise ProfileError(f"missing patches: {missing}")
    patches = {}
    for n, labs in got.items():
        labs = np.array(labs)
        if len(labs) > 1 and np.ptp(labs, axis=0).max() > 2.0:
            warnings.append(f"patch '{n}': repeat readings differ by > 2 L*a*b* units (non-uniform print?)")
        lab = labs.mean(0)
        xyz = lab_to_xyz(lab, WHITES[illuminant])
        if illuminant != "D65":
            xyz = chromatic_adaptation(xyz, WHITES[illuminant], WHITE_D65)
        lin = xyz_to_rgb(xyz, encode=False)
        if np.any(lin < -0.002) or np.any(lin > 1.002):
            warnings.append(f"patch '{n}': measured colour is outside sRGB and was clipped")
        rgb = np.clip(xyz_to_rgb(xyz), 0, 1) * 255
        patches[n] = {"srgb": [round(float(v), 2) for v in rgb], "neutral": names[n].neutral,
                      "measured_lab": [round(float(v), 3) for v in lab], "n_readings": int(len(labs))}
    note = (f"Measured with {instrument or 'unspecified instrument'} under {illuminant}; "
            "converted to sRGB (D65, Bradford adaptation).")
    return CardProfile(card_id=card_id, measured=True, note=note, patches=patches), warnings


def default_profile() -> CardProfile:
    """The profile the scanner uses: $BST_CARD_PROFILE if set, else the design values."""
    p = os.environ.get("BST_CARD_PROFILE")
    if p and Path(p).is_file():
        return CardProfile.load(Path(p))
    return CardProfile.design()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--card-id", required=True)
    ap.add_argument("--illuminant", default="D50", choices=list(WHITES))
    ap.add_argument("--instrument", default="")
    ap.add_argument("--out", type=Path, default=Path("data/local/card_profile.json"))
    a = ap.parse_args(argv)
    prof, warnings = profile_from_measurements(pd.read_csv(a.csv), a.card_id, a.illuminant, a.instrument)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(asdict(prof), indent=2))
    for w in warnings:
        print("warning:", w)
    print(f"Wrote {a.out}. Set BST_CARD_PROFILE={a.out} to use it.")


if __name__ == "__main__":
    main()
