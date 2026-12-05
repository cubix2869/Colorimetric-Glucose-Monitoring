import pytest
from fastapi.testclient import TestClient

from backend.api import main
from backend.api.storage import Store
from vision.synthetic import Scene, encode_jpeg, render_scene


@pytest.fixture()
def client():
    main.set_store(Store(":memory:"))
    return TestClient(main.app)


def test_health_and_profiles(client):
    assert client.get("/api/health").json()["medical_device"] is False
    ids = [p["id"] for p in client.get("/api/profiles").json()]
    assert "gox-dipstick-yellow-green-v1" in ids


def test_card_svg(client):
    r = client.get("/api/card.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg")


def test_predict_validation(client):
    assert client.post("/api/predict", json={"hex": "#zzzzzz"}).status_code == 422
    assert client.post("/api/predict", json={"hex": "#787878", "lab": [1, 2, 3]}).status_code == 422
    assert client.post("/api/predict", json={}).status_code == 422


def test_predict_hex(client):
    r = client.post("/api/predict", json={"hex": "#789256"})
    if r.status_code == 503:
        pytest.skip("models not trained")
    j = r.json()
    assert j["status"] == "quantified_uncalibrated" and j["is_blood_glucose"] is False


def test_analyze_requires_consent(client):
    img = encode_jpeg(render_scene(Scene()))
    r = client.post("/api/analyze", files={"image": ("a.jpg", img, "image/jpeg")}, data={"consent": "false"})
    assert r.status_code == 400


def test_analyze_end_to_end(client):
    img = encode_jpeg(render_scene(Scene(pad_rgb=(120, 146, 86))))
    r = client.post("/api/analyze", files={"image": ("a.jpg", img, "image/jpeg")},
                    data={"consent": "true", "reaction_seconds": "180", "save": "true"})
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "accepted" and j["calibrated"]
    assert j["previews"]["pad"].startswith("data:image/png;base64,")
    if j["prediction"] and j["prediction"].get("status") != "model_unavailable":
        assert j["prediction"]["status"].startswith("quantified")
        assert len(client.get("/api/history").json()) == 1


def test_analyze_rejects_garbage(client):
    r = client.post("/api/analyze", files={"image": ("a.jpg", b"garbage", "image/jpeg")}, data={"consent": "true"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"


def test_unsupported_profile(client):
    img = encode_jpeg(render_scene(Scene()))
    r = client.post("/api/analyze", files={"image": ("a.jpg", img, "image/jpeg")},
                    data={"consent": "true", "sensor_profile": "tmb-sweat-patch-research"})
    assert r.status_code == 409


def test_history_crud(client):
    rec = {"sensor_profile": "gox-dipstick-yellow-green-v1", "status": "quantified", "estimate_mgdl": 500}
    a = client.post("/api/history", json=rec).json()
    assert client.get("/api/history").json()[0]["id"] == a["id"]
    assert client.delete(f"/api/history/{a['id']}").status_code == 200
    assert client.delete("/api/history/nope").status_code == 404
    client.post("/api/history", json=rec)
    assert client.delete("/api/history").status_code == 400
    assert client.delete("/api/history?confirm=true").json()["deleted"] == 1


def test_biofluid_requires_ack(client):
    body = {"fluid": "tear", "value": 1.5, "unit": "mg/dL"}
    assert client.post("/api/research/biofluid", json=body).status_code == 403
    j = client.post("/api/research/biofluid", json=body | {"research_acknowledged": True}).json()
    assert j["research_only"] is True and len(j["models"]) == 2
    assert client.post("/api/research/biofluid", json=body | {"research_acknowledged": True, "unit": "g"}).status_code == 422


def test_units(client):
    assert client.get("/api/units/convert", params={"value": 18.0156, "src": "mg/dL", "dst": "mmol/L"}).json()["value"] == pytest.approx(1.0)


def test_websocket_telemetry(client):
    with client.websocket_connect("/ws/telemetry?seed=1&speed=3600&interval_s=60&dropout=0") as ws:
        pkts = [ws.receive_json() for _ in range(3)]
    assert [p["seq"] for p in pkts] == [1, 2, 3]
    assert all(p["simulated"] for p in pkts)


def test_model_id_path_traversal_refused(client):
    for bad in ["../../etc", "..", "gox-v1-gp/../../x", "UPPER", "a" * 80]:
        r = client.post("/api/predict", json={"hex": "#789256", "model_id": bad})
        assert r.status_code in (404, 503), (bad, r.status_code)
        assert r.status_code != 200


def test_unregistered_model_is_404_when_models_exist(client):
    r = client.post("/api/predict", json={"hex": "#789256", "model_id": "not-a-model"})
    if client.get("/api/health").json()["models_available"]:
        assert r.status_code == 404
    else:
        assert r.status_code in (404, 503)


def test_history_payload_bounds(client):
    big = {"x": "y" * 9000}
    r = client.post("/api/history", json={"sensor_profile": "gox-dipstick-yellow-green-v1", "status": "quantified",
                                          "quality": big})
    assert r.status_code == 422
    r = client.post("/api/history", json={"sensor_profile": "gox-dipstick-yellow-green-v1", "status": "quantified",
                                          "lab": [1, 2, 3, 4]})
    assert r.status_code == 422


def test_public_mode_disables_server_history(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.api import main

    monkeypatch.setattr(main, "PUBLIC_MODE", True)
    c = TestClient(main.app)
    assert c.get("/api/history").status_code == 403
    assert c.delete("/api/history?confirm=true").status_code == 403
    assert c.get("/api/health").status_code == 200
