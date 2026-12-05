"""Physically based simulation: how much do lighting and camera processing move
strip colours, and how much does each colour-correction method recover?

DATA CATEGORY: SYNTHETIC SIMULATION. Nothing here is an experimental
measurement. Results quantify the *expected size* of an effect under stated
assumptions and must not be reported as validation of the strip assay.

Model
-----
1. Spectral reflectances
   * Reference patches: X-Rite ColorChecker "BabelColor Average" spectra
     (shipped with colour-science).
   * Strip colours: the 132 original strip sRGB values are upsampled to
     plausible reflectance spectra with Mallett & Yuksel (2019). Real strip
     spectra were not measured, so this step is an assumption: metamerism
     between true and upsampled spectra is not captured.
2. Illuminants: CIE D65, D50, A (tungsten), FL2 (cool white fluorescent),
   FL11 (tri-band fluorescent), LED-B3 (phosphor LED) from CIE 15:2018 tables.
3. Camera: Nikon D5100 spectral sensitivities measured by NPL (colour-science
   dataset). Pipeline: raw = integral(E * R * S), exposure normalised on the
   white patch, grey-world-free "auto white balance" from the white patch
   with a random +/-3 % gain error, a fixed camera->sRGB matrix fitted under
   D65 (the camera's built-in colour matrix), sRGB encoding, 8-bit
   quantisation and Gaussian sensor noise.
4. Ground truth: CIELAB of each surface under D65 (2 deg observer).
5. Each correction method is fitted on the reference card patches visible in
   the simulated photo and applied to the strip colours.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from ml.training.baseline import load_table
from vision.color_correction.calibration import fit_correction
from vision.color_correction.colorspace import delta_e2000, rgb_to_xyz, srgb_decode, srgb_encode, xyz_to_lab

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "data" / "synthetic" / "lighting_simulation.json"
ILLUMINANTS = ["D65", "D50", "A", "FL2", "FL11", "LED-B3"]
SEED = 7


def _spectral_setup():
    import colour

    shape = colour.SpectralShape(400, 700, 10)
    cmfs = colour.MSDS_CMFS["CIE 1931 2 Degree Standard Observer"].copy().align(shape)
    cam = colour.MSDS_CAMERA_SENSITIVITIES["Nikon 5100 (NPL)"].copy().align(shape)
    cc = colour.SDS_COLOURCHECKERS["BabelColor Average"]
    cc_names = list(cc.keys())
    cc_refl = np.stack([cc[n].copy().align(shape).values for n in cc_names])
    illum = {k: colour.SDS_ILLUMINANTS[k].copy().align(shape).values for k in ILLUMINANTS}
    return colour, shape, cmfs.values, cam.values, cc_names, cc_refl, illum


def _strip_reflectances(colour, shape, rgb8: np.ndarray) -> np.ndarray:
    basis = colour.recovery.MSDS_BASIS_FUNCTIONS_sRGB_MALLETT2019.copy().align(shape)
    out = []
    for c in rgb8 / 255.0:
        sd = colour.recovery.RGB_to_sd_Mallett2019(srgb_decode(c), basis)
        out.append(np.clip(sd.align(shape).values, 0, 1))
    return np.stack(out)


def _xyz(refl, illum, cmfs):
    k = 1 / np.sum(illum * cmfs[:, 1])
    return k * (refl * illum) @ cmfs


def run(n_noise_draws: int = 5) -> dict:
    colour, shape, cmfs, cam, cc_names, cc_refl, illum = _spectral_setup()
    df = load_table()
    rgb8 = df[["R", "G", "B"]].to_numpy()
    strip_refl = _strip_reflectances(colour, shape, rgb8)
    white_idx = cc_names.index("white 9.5 (.05 D)")
    neutral = np.array([n.startswith(("white", "neutral", "black")) for n in cc_names])

    d65 = illum["D65"]
    gt_cc_lab = xyz_to_lab(_xyz(cc_refl, d65, cmfs))
    gt_strip_lab = xyz_to_lab(_xyz(strip_refl, d65, cmfs))
    # Spectral upsampling fidelity check (D65 render vs original sRGB-derived LAB).
    from vision.color_correction.colorspace import rgb8_to_lab

    upsample_de = delta_e2000(gt_strip_lab, rgb8_to_lab(rgb8))

    # Camera's built-in colour matrix: fitted once under D65 on the ColorChecker.
    raw_d65 = cc_refl * d65 @ cam
    raw_d65 /= raw_d65[white_idx, 1]
    wb = raw_d65[white_idx, 1] / raw_d65[white_idx]
    lin_target = srgb_decode(np.clip(colour.XYZ_to_sRGB(_xyz(cc_refl, d65, cmfs)), 0, 1))
    cam_matrix, *_ = np.linalg.lstsq(raw_d65 * wb, lin_target, rcond=None)

    rng = np.random.default_rng(SEED)
    methods = ["none", "white_balance", "neutral_ramp", "ccm_linear", "ccm_affine", "polynomial", "root_polynomial"]
    results: dict = {}
    for ill_name, E in illum.items():
        per_method = {m: {"strip_dE": [], "patch_loo_dE": []} for m in methods}
        for _ in range(n_noise_draws):
            exposure = rng.uniform(0.75, 0.95)

            def render(refl):
                raw = refl * E @ cam
                return raw

            raw_cc = render(cc_refl)
            raw_strip = render(strip_refl)
            norm = exposure / raw_cc[white_idx, 1]
            gains = raw_cc[white_idx, 1] / raw_cc[white_idx] * rng.uniform(0.97, 1.03, 3)

            def pipeline(raw):
                lin = np.clip((raw * norm * gains) @ cam_matrix, 0, 1)
                enc = srgb_encode(lin)
                enc = enc + rng.normal(0, 0.004, enc.shape)  # ~1 DN of 8-bit noise
                return np.round(np.clip(enc, 0, 1) * 255) / 255

            cc_img = pipeline(raw_cc)
            strip_img = pipeline(raw_strip)
            ref_cc = np.clip(colour.XYZ_to_sRGB(_xyz(cc_refl, d65, cmfs)), 0, 1)
            for m in methods:
                corr = fit_correction(cc_img, ref_cc, m, neutral_mask=neutral, ridge=1e-5,
                                      leave_one_out=(m not in ("none", "white_balance")))
                est = corr.apply_encoded(strip_img)
                lab = xyz_to_lab(rgb_to_xyz(est))
                per_method[m]["strip_dE"].append(delta_e2000(lab, gt_strip_lab))
                if corr.loo_delta_e:
                    per_method[m]["patch_loo_dE"].append(np.mean(corr.loo_delta_e))
        results[ill_name] = {
            m: {
                "strip_dE00_mean": float(np.mean(v["strip_dE"])),
                "strip_dE00_p95": float(np.percentile(np.concatenate(v["strip_dE"]), 95)),
                "patch_loo_dE00_mean": float(np.mean(v["patch_loo_dE"])) if v["patch_loo_dE"] else None,
            }
            for m, v in per_method.items()
        }
    out = {
        "data_category": "synthetic_simulation",
        "assumptions": __doc__,
        "camera": "Nikon 5100 (NPL) spectral sensitivities",
        "reference_card": "ColorChecker BabelColor Average (24 patches)",
        "spectral_upsampling": "Mallett & Yuksel 2019",
        "upsampling_check_dE00_mean": float(upsample_de.mean()),
        "upsampling_check_dE00_max": float(upsample_de.max()),
        "n_noise_draws": n_noise_draws,
        "results": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2))
    return out


def main():
    out = run()
    print(f"Upsampling check dE00 mean {out['upsampling_check_dE00_mean']:.3f} max {out['upsampling_check_dE00_max']:.3f}")
    hdr = f"{'illuminant':8s} " + " ".join(f"{m[:12]:>12s}" for m in out["results"]["D65"])
    print("Mean dE00 on strip colours after correction\n" + hdr)
    for ill, r in out["results"].items():
        print(f"{ill:8s} " + " ".join(f"{v['strip_dE00_mean']:12.2f}" for v in r.values()))


if __name__ == "__main__":
    main()
