"""Measured card profiles (synthetic measurements derived from the design values)."""
import json

import numpy as np
import pandas as pd
import pytest

from vision.color_correction.colorspace import (
    WHITE_D50,
    WHITE_D65,
    chromatic_adaptation,
    rgb_to_xyz,
    xyz_to_lab,
)
from vision.detection.card import PATCHES
from vision.detection.card_profile import ProfileError, default_profile, main, profile_from_measurements
from vision.pipeline import analyse
from vision.synthetic import Scene, encode_jpeg, render_scene


def _measurements(illuminant="D50", repeats=2):
    rows = []
    for p in PATCHES:
        xyz = rgb_to_xyz(np.array(p.design_srgb) / 255.0)
        if illuminant == "D50":
            lab = xyz_to_lab(chromatic_adaptation(xyz, WHITE_D65, WHITE_D50), WHITE_D50)
        else:
            lab = xyz_to_lab(xyz, WHITE_D65)
        rows += [{"patch": p.name, "L": lab[0], "a": lab[1], "b": lab[2]}] * repeats
    return pd.DataFrame(rows)


@pytest.mark.parametrize("ill", ["D50", "D65"])
def test_profile_round_trips_design_values(ill):
    prof, warnings = profile_from_measurements(_measurements(ill), "t", ill, "synthetic")
    assert prof.measured and not warnings
    for p in PATCHES:
        assert np.allclose(prof.patches[p.name]["srgb"], p.design_srgb, atol=0.6)


def test_profile_errors():
    df = _measurements()
    with pytest.raises(ProfileError):
        profile_from_measurements(df[df.patch != "white"], "t")
    bad = df.copy()
    bad.loc[0, "patch"] = "nope"
    with pytest.raises(ProfileError):
        profile_from_measurements(bad, "t")
    bad = df.copy()
    bad.loc[0, "L"] = 140
    with pytest.raises(ProfileError):
        profile_from_measurements(bad, "t")


def test_inconsistent_repeats_warn():
    df = _measurements()
    i = df.index[df.patch == "grey_2"][0]
    df.loc[i, "L"] += 5
    _, warnings = profile_from_measurements(df, "t")
    assert any("repeat readings" in w for w in warnings)


def test_env_profile_used_by_scanner(tmp_path, monkeypatch):
    src = tmp_path / "m.csv"
    _measurements().to_csv(src, index=False)
    out = tmp_path / "card.json"
    main([str(src), "--card-id", "unit-card", "--out", str(out)])
    assert json.loads(out.read_text())["measured"] is True
    monkeypatch.setenv("BST_CARD_PROFILE", str(out))
    assert default_profile().card_id == "unit-card"
    r = analyse(encode_jpeg(render_scene(Scene())))
    assert r.calibrated and "card_unmeasured" not in {x["code"] for x in r.reasons}
    assert r.correction["card_measured"] is True
