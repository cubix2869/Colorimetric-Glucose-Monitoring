"""Scanner robustness benchmark on randomised SYNTHETIC scenes.

DATA CATEGORY: synthetic_simulation. Pad colours are random yellow-to-green colours (not taken
from the original dataset). Measures how often a good scene is accepted, how accurate the
recovered pad colour is, and whether deliberately bad scenes are refused.

    python -m vision.benchmark.scanner  # writes data/synthetic/scanner_benchmark.json
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
from joblib import Parallel, delayed

from vision.color_correction.colorspace import delta_e2000, rgb8_to_lab
from vision.pipeline import analyse
from vision.synthetic import Scene, encode_jpeg, render_scene

OUT = Path(__file__).resolve().parents[2] / "data" / "synthetic" / "scanner_benchmark.json"
SEED = 20261205


def _random_scene(rng: np.random.Generator, i: int) -> Scene:
    t = rng.uniform(0, 1)  # yellow -> green
    pad = tuple(int(v) for v in np.round(np.array([200, 185, 90]) * (1 - t) + np.array([70, 125, 90]) * t))
    return Scene(
        pad_rgb=pad,
        illuminant_gain=tuple(rng.uniform([0.75, 0.9, 0.6], [1.25, 1.05, 1.3])),
        exposure=float(rng.uniform(0.55, 1.25)),
        rotation_deg=float(rng.uniform(-30, 30) + rng.choice([0, 180])),
        tilt=float(rng.uniform(0, 0.2)),
        scale=float(rng.uniform(0.4, 0.8)),
        blur_sigma=float(rng.choice([0, 0, 0, 0.8, 1.5])),
        noise_sigma=float(rng.uniform(0.5, 4)),
        shading=float(rng.uniform(0, 0.5)),
        jpeg_quality=int(rng.integers(60, 95)),
        seed=i,
    )


def _bad_scene(kind: str, i: int) -> Scene:
    base = {"pad_rgb": (120, 146, 86), "seed": 1000 + i}
    return Scene(**base, **{
        "blur": {"blur_sigma": 5.0},
        "glare": {"glare": True},
        "no_strip": {"with_strip": False},
        "dark": {"exposure": 0.05},
    }[kind])


def _eval(s: Scene) -> dict:
    r = analyse(encode_jpeg(render_scene(s)))
    de = float(delta_e2000(r.colour["lab_median"], rgb8_to_lab(s.pad_rgb))) if r.colour else None
    return {"status": r.status, "calibrated": r.calibrated, "dE00": de, "codes": sorted({x["code"] for x in r.reasons})}


def run(n: int = 200) -> dict:
    rng = np.random.default_rng(SEED)
    scenes = [_random_scene(rng, i) for i in range(n)]
    t0 = time.time()
    good = Parallel(n_jobs=-1)(delayed(_eval)(s) for s in scenes)
    bad_kinds = ["blur", "glare", "no_strip", "dark"]
    bad = {k: Parallel(n_jobs=-1)(delayed(_eval)(_bad_scene(k, i)) for i in range(10)) for k in bad_kinds}
    acc = [g for g in good if g["status"] == "accepted" and g["calibrated"]]
    de = np.array([g["dE00"] for g in acc if g["dE00"] is not None])
    rej_codes: dict[str, int] = {}
    for g in good:
        if g["status"] != "accepted":
            for c in g["codes"]:
                rej_codes[c] = rej_codes.get(c, 0) + 1
    return {
        "data_category": "synthetic_simulation",
        "description": "Randomised rendered scenes (colour cast, exposure, rotation, tilt, scale, blur, noise, "
                       "shading, JPEG). Not real photos.",
        "seed": SEED,
        "n_scenes": n,
        "accepted_calibrated_pct": 100 * len(acc) / n,
        "dE00_accepted": {"median": float(np.median(de)), "p90": float(np.percentile(de, 90)),
                          "p99": float(np.percentile(de, 99)), "max": float(de.max()),
                          "pct_below_1": float(100 * (de < 1).mean()), "pct_below_2": float(100 * (de < 2).mean())},
        "reasons_when_not_accepted": rej_codes,
        "bad_scene_refusal_pct": {k: 100 * sum(v["status"] != "accepted" for v in vs) / len(vs) for k, vs in bad.items()},
        "seconds": round(time.time() - t0, 1),
    }


def main() -> None:
    res = run()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
