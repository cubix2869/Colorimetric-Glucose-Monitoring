"""FastAPI research API for Blood, Sweat & Tears 2.0.

Run:  uvicorn backend.api.main:app --port 8000   (or `make api`)
Docs: http://localhost:8000/docs

Safety boundaries enforced here:
  * /api/analyze and /api/predict return SAMPLE concentration only.
  * Blood-glucose conversion lives under /api/research/biofluid and requires
    `research_acknowledged=true`; responses carry research_only flags.
  * Image uploads require explicit consent, are size/format limited, decoded
    defensively, never written to disk, and their metadata is discarded.
"""
from __future__ import annotations

import asyncio
import base64
import json
import math
import os
from typing import Literal

import cv2
import numpy as np
from fastapi import (
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator

from backend.api.security import BodySizeLimit, RateLimiter, SecurityHeaders, enforce
from backend.api.storage import Store
from backend.inference import predictor
from backend.inference.sensor_profiles import PROFILES
from backend.telemetry.simulator import LensSimulator, PacketValidator, SimConfig
from ml.biofluid_models import research
from ml.biofluid_models.units import UNITS, convert, to_mgdl
from vision.color_correction.colorspace import ColourInputError, parse_hex, rgb8_to_lab
from vision.detection.card import card_svg
from vision.detection.card_profile import default_profile
from vision.pipeline import MAX_BYTES, analyse

# Hosted (public) deployments: no server-side history (anyone could read or delete a shared store, and
# measurements are personal data), no interactive docs, and tighter limits. History stays in the browser.
PUBLIC_MODE = os.environ.get("BST_PUBLIC_MODE", "0") == "1"
app = FastAPI(title="Blood, Sweat & Tears 2.0 research API", version="2.0.0a1",
              description="Research prototype. Not a medical device. No diagnosis or treatment guidance.",
              docs_url=None if PUBLIC_MODE else "/docs", redoc_url=None,
              openapi_url=None if PUBLIC_MODE else "/openapi.json")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip().rstrip("/") for o in os.environ.get(
        "BST_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)
app.add_middleware(SecurityHeaders)
app.add_middleware(BodySizeLimit)
ANALYZE_LIMIT = RateLimiter(rate=10, per=60)    # photo analyses per client per minute
PREDICT_LIMIT = RateLimiter(rate=120, per=60)
WS_MAX_TOTAL, WS_MAX_PER_CLIENT, WS_MAX_SECONDS = 50, 3, 30 * 60
_ws_clients: dict[str, int] = {}
_store: Store | None = None


def _no_public_history() -> None:
    if PUBLIC_MODE:
        raise HTTPException(403, "Server-side history is disabled on the public deployment; "
                                 "history is kept in your browser")


def store() -> Store:
    global _store
    if _store is None:
        _store = Store()
    return _store


def set_store(s: Store) -> None:
    global _store
    _store = s


# ---------------------------------------------------------------- meta
@app.get("/api/health")
def health():
    try:
        reg = predictor.registry()
        models_ok = True
    except predictor.ModelUnavailable:
        reg, models_ok = None, False
    return {"status": "ok", "models_available": models_ok, "default_model": reg and reg["default"],
            "medical_device": False}


@app.get("/api/models")
def models():
    try:
        return predictor.registry()
    except predictor.ModelUnavailable as e:
        raise HTTPException(503, str(e)) from None


@app.get("/api/models/{model_id}")
def model_info(model_id: str):
    if not model_id.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(400, "invalid model id")
    try:
        return predictor.model_card(model_id)
    except predictor.ModelUnavailable as e:
        raise HTTPException(404, str(e)) from None


@app.get("/api/profiles")
def profiles():
    return [p.to_dict() for p in PROFILES.values()]


@app.get("/api/card.svg")
def card():
    return Response(card_svg(), media_type="image/svg+xml")


@app.get("/api/card/profile")
def card_profile():
    return json.loads(default_profile().to_json())


# ---------------------------------------------------------------- prediction
class PredictRequest(BaseModel):
    hex: str | None = None
    rgb: list[float] | None = Field(None, min_length=3, max_length=3)
    lab: list[float] | None = Field(None, min_length=3, max_length=3)
    model_id: str | None = None
    level: float = 0.9
    calibrated: bool = False

    @model_validator(mode="after")
    def one_input(self):
        if sum(x is not None for x in (self.hex, self.rgb, self.lab)) != 1:
            raise ValueError("provide exactly one of hex, rgb or lab")
        return self


@app.post("/api/predict")
def predict(req: PredictRequest, request: Request):
    enforce(PREDICT_LIMIT, request)
    try:
        if req.hex is not None:
            lab = rgb8_to_lab(parse_hex(req.hex))
        elif req.rgb is not None:
            lab = rgb8_to_lab(np.array(req.rgb, float))
        else:
            lab = np.array(req.lab, float)
        return predictor.predict_from_lab(lab, req.model_id, req.level, calibrated=req.calibrated)
    except (ColourInputError, ValueError) as e:
        raise HTTPException(422, str(e)) from None
    except predictor.UnknownModel as e:
        raise HTTPException(404, str(e)) from None
    except predictor.ModelUnavailable as e:
        raise HTTPException(503, str(e)) from None
    except KeyError:
        raise HTTPException(404, "unknown model") from None


def _png_b64(rgb: np.ndarray | None, max_w: int = 720) -> str | None:
    if rgb is None:
        return None
    if rgb.shape[1] > max_w:
        rgb = cv2.resize(rgb, None, fx=max_w / rgb.shape[1], fy=max_w / rgb.shape[1], interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".png", rgb[..., ::-1])
    return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode()


@app.post("/api/analyze")
async def analyze(
    request: Request,
    image: UploadFile = File(...),
    consent: bool = Form(False),
    roi: str | None = Form(None, description="x,y,w,h as fractions of the image"),
    reaction_seconds: float | None = Form(None),
    model_id: str | None = Form(None),
    sensor_profile: str = Form("gox-dipstick-yellow-green-v1"),
    save: bool = Form(False),
):
    enforce(ANALYZE_LIMIT, request)
    if not consent:
        raise HTTPException(400, "Explicit consent is required before a photo is uploaded for analysis")
    if sensor_profile not in PROFILES:
        raise HTTPException(422, "unknown sensor profile")
    prof = PROFILES[sensor_profile]
    if prof.status != "calibrated":
        raise HTTPException(409, f"Sensor profile '{prof.id}' has no calibration model; it cannot be analysed")
    if reaction_seconds is not None and not (math.isfinite(reaction_seconds) and 0 <= reaction_seconds <= 86400):
        raise HTTPException(422, "reaction_seconds must be between 0 and 86400")
    data = await image.read(MAX_BYTES + 1)
    roi_t = None
    if roi:
        try:
            roi_t = tuple(float(v) for v in roi.split(","))
            assert len(roi_t) == 4 and all(math.isfinite(v) for v in roi_t)
        except Exception:
            raise HTTPException(422, "roi must be 'x,y,w,h' fractions") from None
    # CPU-bound: run off the event loop so one large photo cannot stall every other request.
    res = await run_in_threadpool(analyse, data, roi=roi_t, reaction_seconds=reaction_seconds,
                                  reaction_window=prof.reaction_window_seconds)
    body = res.to_dict()
    pad_preview = None
    if res.rectified_preview is not None and res.pad_bbox_rectified is not None:
        src = res.corrected_preview if res.corrected_preview is not None else res.rectified_preview
        x, y, w, h = res.pad_bbox_rectified
        m = 12
        pad_preview = src[max(0, y - m): y + h + m, max(0, x - m): x + w + m]
    body["previews"] = {"rectified": _png_b64(res.rectified_preview), "corrected": _png_b64(res.corrected_preview),
                        "pad": _png_b64(pad_preview)}
    body["prediction"] = None
    if res.status == "accepted":
        try:
            body["prediction"] = predictor.predict_from_lab(res.colour["lab_median"], model_id or prof.default_model,
                                                            calibrated=res.calibrated)
        except predictor.ModelUnavailable as e:
            body["prediction"] = {"status": "model_unavailable", "reason": str(e)}
    if save and body["prediction"] and not PUBLIC_MODE:
        p = body["prediction"]
        store().add({"sensor_profile": prof.id, "model_id": p.get("model_id"), "model_version": p.get("model_version"),
                     "status": p.get("status"), "estimate_mgdl": p.get("estimate_mgdl"),
                     "interval_mgdl": p.get("interval_mgdl"), "lab": p.get("lab"), "calibrated": res.calibrated,
                     "quality": res.quality})
    return body


# ---------------------------------------------------------------- history
class HistoryIn(BaseModel):
    sensor_profile: str
    status: str
    model_id: str | None = None
    model_version: str | None = None
    estimate_mgdl: float | None = None
    interval_mgdl: list[float | None] | None = Field(None, min_length=2, max_length=2)
    lab: list[float] | None = Field(None, min_length=3, max_length=3)
    calibrated: bool = False
    quality: dict = Field(default_factory=dict)
    note: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def bounded(self):
        if len(json.dumps(self.quality, default=str)) > 8000:
            raise ValueError("quality block too large")
        for f in ("status", "model_id", "model_version"):
            v = getattr(self, f)
            if v is not None and len(v) > 64:
                raise ValueError(f"{f} too long")
        return self


@app.get("/api/history")
def history(limit: int = Query(200, ge=1, le=5000)):
    _no_public_history()
    return store().list(limit)


@app.post("/api/history")
def history_add(rec: HistoryIn):
    _no_public_history()
    if rec.sensor_profile not in PROFILES:
        raise HTTPException(422, "unknown sensor profile")
    return store().add(rec.model_dump())


@app.delete("/api/history/{rid}")
def history_delete(rid: str):
    _no_public_history()
    if not store().delete(rid):
        raise HTTPException(404, "not found")
    return {"deleted": rid}


@app.delete("/api/history")
def history_delete_all(confirm: bool = Query(False)):
    _no_public_history()
    if not confirm:
        raise HTTPException(400, "pass confirm=true to delete all local history")
    return {"deleted": store().delete_all()}


# ---------------------------------------------------------------- units & research
@app.get("/api/units/convert")
def units_convert(value: float, src: str, dst: str):
    if not math.isfinite(value) or not 0 <= value <= 1e6:
        raise HTTPException(422, "value must be a concentration between 0 and 1,000,000")
    try:
        return {"value": convert(value, src, dst), "unit": dst}
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


class BiofluidRequest(BaseModel):
    fluid: Literal["tear", "sweat"]
    value: float = Field(gt=0, le=10000)
    unit: str = "mg/dL"
    research_acknowledged: bool = False


@app.post("/api/research/biofluid")
def biofluid(req: BiofluidRequest):
    if not req.research_acknowledged:
        raise HTTPException(403, "Research-only feature: set research_acknowledged=true. "
                                 "Outputs are not blood glucose measurements and must not guide treatment.")
    if req.unit not in UNITS:
        raise HTTPException(422, f"unit must be one of {UNITS}")
    mgdl = to_mgdl(req.value, req.unit)
    out = {"input_mgdl": mgdl, "fluid": req.fluid, "models": [research.historical_estimate(mgdl, req.fluid)],
           **research.RESEARCH_FLAG}
    if req.fluid == "tear":
        out["models"].append(research.aihara_population_estimate(mgdl))
    out["published"] = research.PUBLISHED
    out["warning"] = ("No universal conversion between biofluid and blood glucose exists. Published correlations "
                      "are moderate (tear rho~0.57, sweat r~0.3) and highly individual.")
    return out


@app.get("/api/research/biofluid/simulation")
def biofluid_sim(seed: int = 1, n_people: int = Query(40, ge=4, le=200)):
    return research.compare_conversion_strategies(research.CohortParams(seed=seed, n_people=n_people))


# ---------------------------------------------------------------- telemetry
@app.get("/api/devices")
def devices():
    return [
        {"device_id": "lens-sim-001", "sensor_type": "contact_lens_tear_glucose", "transport": "websocket",
         "simulated": True, "status": "available"},
        {"device_id": "patch-sim-001", "sensor_type": "sweat_patch_glucose", "transport": "websocket",
         "simulated": True, "status": "available"},
    ]


@app.websocket("/ws/telemetry")
async def telemetry(ws: WebSocket, device_id: str = "lens-sim-001", seed: int = 42, speed: float = 60.0,
                    interval_s: float = 60.0, dropout: float = 0.03):
    who = ws.client.host if ws.client else "unknown"
    if sum(_ws_clients.values()) >= WS_MAX_TOTAL or _ws_clients.get(who, 0) >= WS_MAX_PER_CLIENT:
        await ws.close(code=1013)  # try again later
        return
    _ws_clients[who] = _ws_clients.get(who, 0) + 1
    try:
        await _telemetry(ws, device_id, seed, speed, interval_s, dropout)
    finally:
        _ws_clients[who] -= 1
        if _ws_clients[who] <= 0:
            _ws_clients.pop(who, None)


async def _telemetry(ws: WebSocket, device_id: str, seed: int, speed: float, interval_s: float, dropout: float):
    if not (len(device_id) <= 64 and device_id.replace("-", "").replace("_", "").isalnum()):
        await ws.close(code=1008)
        return
    await ws.accept()
    sensor = "sweat_patch_glucose" if device_id.startswith("patch") else "contact_lens_tear_glucose"
    try:
        cfg = SimConfig(device_id=device_id, sensor_type=sensor, seed=seed, sample_interval_s=interval_s,
                        dropout_prob=dropout, partition_ratio=1 / 50 if sensor.startswith("contact") else 1 / 100)
        sim = LensSimulator(cfg)
    except ValueError as e:
        await ws.send_json({"error": str(e)})
        await ws.close()
        return
    speed = min(max(speed, 1.0), 3600.0)
    # Never send faster than 20 packets/s, whatever the query parameters say.
    min_sleep = 0.05
    started = asyncio.get_running_loop().time()
    try:
        while asyncio.get_running_loop().time() - started < WS_MAX_SECONDS:
            pkt = sim.step()
            if pkt is not None:
                await ws.send_json(pkt.to_json())
            await asyncio.sleep(max(cfg.sample_interval_s / speed, min_sleep))
        await ws.close(code=1000)
    except WebSocketDisconnect:
        return


__all__ = ["PacketValidator", "app"]
