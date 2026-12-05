"""External Castelblanco glucose-patch analysis: loader safety and maths on synthetic pads.
The real data is gitignored; the end-to-end test skips when it is absent."""
import pickle

import numpy as np
import pytest

from ml.evaluation import castelblanco as cb


def _synthetic_pixels(rng):
    """Six levels; red channel stays, green/blue fall with log concentration (a pink chromogen)."""
    names = ["01_glucose_0.jpg", "02_glucose_0_0391.jpg", "03_glucose_0_0781.jpg",
             "04_glucose_0_15625.jpg", "05_glucose_0_3125.jpg", "06_glucose_0_625.jpg"]
    out = {}
    for n in names:
        c = cb.conc_from_name(n)
        g = 200 - 50 * np.log10(c + 1)
        out[n] = {p: np.clip(np.vstack([rng.normal(210, 2, 400), rng.normal(g, 2, 400),
                                        rng.normal(g * 0.6, 2, 400)]), 0, 255).astype(np.uint8)
                  for p in ("g_ul", "g_ur", "g_d")}
    return out


def test_conc_from_name():
    assert cb.conc_from_name("01_glucose_0.jpg") == 0.0
    assert cb.conc_from_name("02_glucose_0_0391.jpg") == pytest.approx(3.91)
    assert cb.conc_from_name("06_glucose_0_625.jpg") == pytest.approx(62.5)
    with pytest.raises(ValueError):
        cb.conc_from_name("photo.jpg")


def test_safe_loader_accepts_numpy_and_blocks_code(tmp_path):
    ok = tmp_path / "ok.pkl"
    ok.write_bytes(pickle.dumps({"a.jpg": {"g_ul": np.zeros((3, 4), np.uint8)}}))
    assert cb.safe_load_pickle(ok)["a.jpg"]["g_ul"].shape == (3, 4)

    class Evil:
        def __reduce__(self):
            import os
            return (os.system, ("echo pwned",))

    bad = tmp_path / "bad.pkl"
    bad.write_bytes(pickle.dumps(Evil()))
    with pytest.raises(pickle.UnpicklingError):
        cb.safe_load_pickle(bad)


def test_pad_table_loco_and_lod():
    df = cb.pad_table(_synthetic_pixels(np.random.default_rng(0)))
    assert len(df) == 18 and set(df.data_category) == {"external"}
    assert cb._spearman(df.glucose_mgdl, df.de_blank) > 0.95
    lo = cb.loco(df, "G")
    interior = lo[~lo.extrapolation]
    assert interior.abs_err.max() < 0.25 * interior.glucose_mgdl.max()
    lod = cb.lod_estimate(df, "G")
    assert lod["slope_per_mgdl"] < 0 and 0 < lod["lod_mgdl"] < 5


@pytest.mark.skipif(not (cb.RAW / "sensor_characterization").exists(), reason="external data not present")
def test_real_data_end_to_end(tmp_path):
    s = cb.run(out=tmp_path)
    assert s["n_pads"] == 18 and s["spearman"]["de_blank"] > 0.9
    zs = s["zero_shot_gox_model"]
    if zs.get("available"):
        assert zs["refused_all"], "GOx dipstick model must not quantify a different chemistry"
