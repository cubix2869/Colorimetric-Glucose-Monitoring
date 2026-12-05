"""Bad or unusual inputs must give a clear answer, never a server error (bug sweep, 2026-12-05)."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.api import main
from backend.api.security import RateLimiter
from backend.api.storage import Store
from backend.inference import predictor
from vision.pipeline import analyse


def _png(w, h, colour=(120, 145, 87)):
    b = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(b, "PNG")
    return b.getvalue()


@pytest.fixture()
def client(monkeypatch):
    main.set_store(Store(":memory:"))
    monkeypatch.setattr(main, "ANALYZE_LIMIT", RateLimiter(rate=1000, per=60))
    return TestClient(main.app, raise_server_exceptions=False)


@pytest.mark.parametrize("size", [(1, 1), (1, 500), (500, 1), (3, 3), (150, 150)])
def test_tiny_images_are_rejected_not_crashing(size):
    r = analyse(_png(*size))
    assert r.status == "rejected"
    assert r.reasons[0]["code"] == "too_small"


@pytest.mark.parametrize("roi", [(0.1, 0.1, 0, 0), (-1, -1, 2, 2), (0.4, 0.4, 1e-4, 1e-4)])
def test_bad_regions_are_rejected_not_crashing(roi):
    r = analyse(_png(400, 300), roi=roi)
    assert r.status == "rejected"
    assert any(x["code"] == "bad_roi" for x in r.reasons)


@pytest.mark.parametrize("form", [
    {"roi": "0.1,0.1,0,0"}, {"roi": "-1,-1,2,2"}, {"roi": "nan,0,1,1"}, {"roi": "1,2,3"},
    {"reaction_seconds": "nan"}, {"reaction_seconds": "-5"}, {"reaction_seconds": "inf"},
])
def test_analyze_endpoint_edge_forms(client, form):
    r = client.post("/api/analyze", files={"image": ("x.png", _png(400, 300), "image/png")},
                    data={"consent": "true", **form})
    assert r.status_code in (200, 422), r.text


def test_analyze_one_pixel_image(client):
    r = client.post("/api/analyze", files={"image": ("x.png", _png(1, 1), "image/png")}, data={"consent": "true"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"


def test_pure_white_is_inside_cielab():
    # sRGB white converts to L* slightly above 100 in floating point; it must not be rejected.
    out = predictor.predict_from_lab([100.0000004, 0, 0])
    assert out["lab"][0] <= 100
    assert out["is_blood_glucose"] is False


def test_white_hex_predicts(client):
    assert client.post("/api/predict", json={"hex": "#FFFFFF"}).status_code == 200
    assert client.post("/api/predict", json={"rgb": [255, 255, 255]}).status_code == 200


@pytest.mark.parametrize("value", ["1e400", "-1", "nan"])
def test_unit_conversion_rejects_impossible_values(client, value):
    r = client.get(f"/api/units/convert?value={value}&src=mg/dL&dst=mmol/L")
    assert r.status_code == 422
