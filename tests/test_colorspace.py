"""Known-value tests for the colour engine.

Oracles: IEC 61966-2-1 constants, CIE white points, Sharma et al. (2005)
CIEDE2000 supplementary test data, and colour-science (if installed) as an
independent implementation.
"""
import numpy as np
import pytest

from vision.color_correction import colorspace as cs


def test_srgb_white_maps_to_d65():
    xyz = cs.rgb_to_xyz([1.0, 1.0, 1.0])
    assert np.allclose(xyz, cs.WHITE_D65, atol=1e-4)
    assert np.allclose(cs.xyz_to_lab(xyz), [100, 0, 0], atol=1e-2)


def test_black_is_zero():
    assert np.allclose(cs.rgb8_to_lab([0, 0, 0]), [0, 0, 0], atol=1e-9)


def test_transfer_roundtrip_and_breakpoint():
    v = np.linspace(0, 1, 1001)
    assert np.allclose(cs.srgb_encode(cs.srgb_decode(v)), v, atol=1e-9)
    assert cs.srgb_decode(0.04045) == pytest.approx(0.04045 / 12.92)
    assert cs.srgb_decode(0.5) == pytest.approx(0.214041, abs=1e-6)


@pytest.mark.parametrize(
    "rgb8,lab",
    [
        ((255, 0, 0), (53.2408, 80.0925, 67.2032)),
        ((0, 255, 0), (87.7347, -86.1827, 83.1793)),
        ((0, 0, 255), (32.2970, 79.1875, -107.8602)),
        ((128, 128, 128), (53.5850, 0.0, 0.0)),
    ],
)
def test_reference_srgb_to_lab(rgb8, lab):
    assert np.allclose(cs.rgb8_to_lab(rgb8), lab, atol=2e-3)


def test_original_project_first_row():
    # Row 2 of the original spreadsheet: rgb(165,159,91) -> stored L*a*b*
    # colorspacious (used originally) applies the 4-decimal IEC matrix, so agreement is
    # ~0.005 in L*a*b* (dE00 < 0.01), not bit-exact.
    lab = cs.rgb8_to_lab([165, 159, 91])
    assert np.allclose(lab, [64.6033122, -7.7435755, 36.1340594], atol=0.01)
    assert cs.delta_e2000(lab, [64.6033122, -7.7435755, 36.1340594]) < 0.01


def test_lab_xyz_roundtrip():
    rng = np.random.default_rng(0)
    rgb = rng.uniform(0, 1, size=(500, 3))
    xyz = cs.rgb_to_xyz(rgb)
    assert np.allclose(cs.lab_to_xyz(cs.xyz_to_lab(xyz)), xyz, atol=1e-10)
    assert np.allclose(cs.xyz_to_rgb(xyz), rgb, atol=1e-7)


def test_display_p3_white_and_gamut():
    assert np.allclose(cs.rgb_to_xyz([1, 1, 1], space="display-p3"), cs.WHITE_D65, atol=5e-4)
    # P3 pure green is outside sRGB: converting to linear sRGB gives a negative channel.
    lin = cs.xyz_to_rgb(cs.rgb_to_xyz([0, 1, 0], space="display-p3"), encode=False)
    assert lin.min() < 0


def test_bradford_identity_and_white_mapping():
    m = cs.bradford_matrix(cs.WHITE_D65, cs.WHITE_D65)
    assert np.allclose(m, np.eye(3))
    assert np.allclose(cs.chromatic_adaptation(cs.WHITE_D65, cs.WHITE_D65, cs.WHITE_D50), cs.WHITE_D50, atol=1e-6)


# Sharma, Wu & Dalal (2005) Table 1 (subset).
SHARMA = [
    ((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485), 2.0425),
    ((50.0, 3.1571, -77.2803), (50.0, 0.0, -82.7485), 2.8615),
    ((50.0, 2.8361, -74.0200), (50.0, 0.0, -82.7485), 3.4412),
    ((50.0, 0.0, 0.0), (50.0, -1.0, 2.0), 2.3669),
    ((50.0, 2.5, 0.0), (73.0, 25.0, -18.0), 27.1492),
    ((50.0, 2.5, 0.0), (61.0, -5.0, 29.0), 22.8977),
    ((50.0, 2.5, 0.0), (56.0, -27.0, -3.0), 31.9030),
    ((50.0, 2.5, 0.0), (58.0, 24.0, 15.0), 19.4535),
    ((50.0, 2.5, 0.0), (50.0, 3.1736, 0.5854), 1.0000),
    ((60.2574, -34.0099, 36.2677), (60.4626, -34.1751, 39.4387), 1.2644),
]


@pytest.mark.parametrize("lab1,lab2,expected", SHARMA)
def test_ciede2000_sharma(lab1, lab2, expected):
    assert cs.delta_e2000(lab1, lab2) == pytest.approx(expected, abs=1e-4)
    assert cs.delta_e2000(lab2, lab1) == pytest.approx(expected, abs=1e-4)


def test_lch():
    lch = cs.lab_to_lch([50, 0, 10])
    assert np.allclose(lch, [50, 10, 90])


@pytest.mark.parametrize("bad", ["#12345", "12345g", "#abc", "", "#1234567", "red", None, "#12345678"])
def test_invalid_hex_rejected(bad):
    with pytest.raises(cs.ColourInputError):
        cs.parse_hex(bad)


def test_hex_roundtrip():
    assert cs.rgb8_to_hex(cs.parse_hex("#A59F5B")) == "#a59f5b"


def test_rgb_string_parser_tolerates_newline():
    assert np.allclose(cs.parse_rgb_string("rgb(165, 159, 91)\n"), [165, 159, 91])
    with pytest.raises(cs.ColourInputError):
        cs.parse_rgb_string("rgb(300, 1, 1)")


def test_against_colour_science():
    colour = pytest.importorskip("colour")
    rng = np.random.default_rng(1)
    rgb = rng.uniform(0, 1, size=(200, 3))
    ref = colour.XYZ_to_Lab(colour.sRGB_to_XYZ(rgb), illuminant=colour.CCS_ILLUMINANTS["CIE 1931 2 Degree Standard Observer"]["D65"])
    ours = cs.xyz_to_lab(cs.rgb_to_xyz(rgb))
    assert np.allclose(ours, ref, atol=0.02)
    lab2 = ref + rng.normal(0, 3, size=ref.shape)
    assert np.allclose(cs.delta_e2000(ref, lab2), colour.delta_E(ref, lab2, method="CIE 2000"), atol=1e-6)
