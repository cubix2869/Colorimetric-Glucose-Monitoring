import { useCallback, useEffect, useRef, useState } from "react";
import { useApp } from "../App";
import { frameQuality, locatePad, StabilityTracker, type FrameQuality, type PadMeasurement } from "../engine/frame";
import { predict, type Prediction } from "../engine/model";
import { apiBaseOf, uid, type Measurement } from "../engine/store";
import type { Vec3 } from "../engine/colour";
import { ErrorState, Loading } from "../ui/components";

type CamState = "idle" | "requesting" | "active" | "denied" | "unavailable" | "error";
const GUIDE = { x: 0.2, y: 0.3, w: 0.6, h: 0.4 };
const REACTION_S = 180;
const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(Math.max(0, s) % 60)).padStart(2, "0")}`;
const WINDOW: [number, number] = [160, 200]; // see sensor profile gox-dipstick-yellow-green-v1

function cropRegion(src: CanvasImageSource, sw: number, sh: number, r: typeof GUIDE, maxW = 480) {
  const w = Math.max(1, Math.round(r.w * sw)), h = Math.max(1, Math.round(r.h * sh));
  const scale = Math.min(1, maxW / w);
  const c = document.createElement("canvas");
  c.width = Math.max(1, Math.round(w * scale)); c.height = Math.max(1, Math.round(h * scale));
  const ctx = c.getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(src, r.x * sw, r.y * sh, w, h, 0, 0, c.width, c.height);
  return { canvas: c, img: ctx.getImageData(0, 0, c.width, c.height) };
}

function padCrop(canvas: HTMLCanvasElement, pad: PadMeasurement): string {
  const [x, y, w, h] = pad.bbox;
  const m = Math.round(0.4 * Math.max(w, h));
  const c = document.createElement("canvas");
  const cw = Math.min(canvas.width, w + 2 * m), ch = Math.min(canvas.height, h + 2 * m);
  c.width = cw; c.height = ch;
  const ctx = c.getContext("2d")!;
  const sx = Math.max(0, x - m), sy = Math.max(0, y - m);
  ctx.drawImage(canvas, sx, sy, cw, ch, 0, 0, cw, ch);
  ctx.strokeStyle = "#7fd3c8"; ctx.lineWidth = 2;
  ctx.setLineDash([4, 3]);
  ctx.strokeRect(x - sx + 0.15 * w, y - sy + 0.15 * h, 0.7 * w, 0.7 * h); // analysed (eroded) region
  return c.toDataURL("image/png");
}

export default function Scan() {
  const { data, dataError, settings, setPending, setPendingCrop, go } = useApp();
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [cam, setCam] = useState<CamState>("idle");
  const [camError, setCamError] = useState("");
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState<string>("");
  const [quality, setQuality] = useState<FrameQuality | null>(null);
  const [pad, setPad] = useState<PadMeasurement | null>(null);
  const [timerStart, setTimerStart] = useState<number | null>(null);
  const [now, setNow] = useState(Date.now());
  const [auto, setAuto] = useState(false);
  const [still, setStill] = useState<HTMLImageElement | null>(null);
  const [serverFailed, setServerFailed] = useState(false);
  const [roi, setRoi] = useState(GUIDE);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string>("");
  const stability = useRef(new StabilityTracker());
  const dragRef = useRef<{ x: number; y: number } | null>(null);
  const elapsed = timerStart ? (now - timerStart) / 1000 : null;
  const inWindow = elapsed !== null && elapsed >= WINDOW[0] && elapsed <= WINDOW[1];

  const stop = useCallback(() => {
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
  }, []);

  const start = useCallback(async (id?: string) => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setCam("unavailable");
      setCamError(window.isSecureContext ? "This browser does not expose a camera API." : "Camera access requires HTTPS or localhost.");
      return;
    }
    stop();
    setCam("requesting");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: id ? { deviceId: { exact: id }, width: { ideal: 1920 }, height: { ideal: 1440 } }
          : { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1440 } },
      });
      streamRef.current = stream;
      if (videoRef.current) { videoRef.current.srcObject = stream; await videoRef.current.play().catch(() => undefined); }
      setCam("active");
      const all = await navigator.mediaDevices.enumerateDevices();
      setDevices(all.filter((d) => d.kind === "videoinput"));
      setDeviceId(stream.getVideoTracks()[0]?.getSettings().deviceId ?? "");
    } catch (e) {
      const name = (e as DOMException).name;
      if (name === "NotAllowedError" || name === "SecurityError") { setCam("denied"); setCamError("Camera permission was denied. Allow camera access in your browser settings, or upload a photo instead."); }
      else if (name === "NotFoundError" || name === "OverconstrainedError") { setCam("unavailable"); setCamError("No camera was found on this device. Upload a photo instead."); }
      else { setCam("error"); setCamError(`Camera could not start (${name}).`); }
    }
  }, [stop]);

  useEffect(() => () => stop(), [stop]);

  // live analysis loop (~4 fps) — optical capture quality only
  useEffect(() => {
    if (cam !== "active") return;
    const id = setInterval(() => {
      const v = videoRef.current;
      if (!v || !v.videoWidth) return;
      const { img } = cropRegion(v, v.videoWidth, v.videoHeight, GUIDE, 320);
      const p = locatePad(img.data, img.width, img.height);
      const q = frameQuality(img.data, img.width, img.height, p);
      setPad(p); setQuality(q);
      const stable = stability.current.push(q.acceptable && p ? p.lab : null);
      if (auto && stable && inWindowRef.current) captureRef.current?.();
    }, 250);
    return () => clearInterval(id);
  }, [cam, auto]);

  useEffect(() => {
    if (timerStart === null) return;
    const id = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(id);
  }, [timerStart]);

  const inWindowRef = useRef(false);
  inWindowRef.current = inWindow;

  const finish = useCallback((rgb: Vec3, lab: Vec3, prediction: Prediction, source: Measurement["source"], analysis: Measurement["analysis"], q: Record<string, number | boolean | string>, crop: string | null) => {
    const m: Measurement = {
      id: uid(), createdAt: Date.now(), sensorProfile: "gox-dipstick-yellow-green-v1", source, analysis,
      prediction: { ...prediction, lab }, rgb, quality: q, reactionSeconds: elapsed !== null ? Math.round(elapsed) : null,
      dataCategory: "user_experimental",
    };
    setPending(m); setPendingCrop(crop);
    stop();
    go("results");
  }, [elapsed, go, setPending, setPendingCrop, stop]);

  const analyseOnDevice = useCallback((src: CanvasImageSource, w: number, h: number, region: typeof GUIDE, source: Measurement["source"]) => {
    if (!data) return;
    const { canvas, img } = cropRegion(src, w, h, region, 640);
    const p = locatePad(img.data, img.width, img.height);
    const q = frameQuality(img.data, img.width, img.height, p);
    if (!p) { setMsg("We could not find the coloured square of the strip. Drag a box around it, or take the photo again."); return; }
    if (!q.acceptable) { setMsg("The photo can't be read: " + q.messages.filter((m) => m.level === "block").map((m) => m.text).join("; ")); return; }
    if (elapsed !== null && (elapsed < WINDOW[0] || elapsed > WINDOW[1])) {
      setMsg(elapsed < WINDOW[0]
        ? `It is too early. Wait about ${fmt(WINDOW[0] - elapsed)} more, until the timer says "Take the photo now".`
        : "The strip waited too long and the colour may have changed. Please use a new strip and start the timer again."); return;
    }
    const model = data.models[settings.modelId] ?? Object.values(data.models)[0];
    const pred = predict(model, data.calibration, p.lab, { level: settings.intervalLevel, calibrated: false });
    finish(p.rgb, p.lab, pred, source, "on-device-uncalibrated", { sharpness: +q.sharpness.toFixed(1), brightness: +q.brightness.toFixed(0), uniformity_dE00_p90: +p.uniformity.toFixed(2), glare_fraction: +q.glareFrac.toFixed(3), pad_pixels: p.nPixels }, padCrop(canvas, p));
  }, [data, settings, finish, elapsed]);

  const analyseOnServer = useCallback(async (blob: Blob, source: Measurement["source"]) => {
    const fd = new FormData();
    fd.append("image", blob, "strip.jpg");
    fd.append("consent", "true");
    if (elapsed !== null) fd.append("reaction_seconds", String(Math.round(elapsed)));
    fd.append("model_id", settings.modelId);
    setBusy(true); setMsg(""); setServerFailed(false);
    try {
      const r = await fetch(`${apiBaseOf(settings)}/api/analyze`, { method: "POST", body: fd });
      if (r.status === 429) { setMsg("Too many photos in a short time. Please wait a minute and try again."); return; }
      if (!r.ok) throw new Error(`Server responded ${r.status}`);
      const j = await r.json();
      if (j.status !== "accepted" || !j.prediction) {
        const errs = (j.reasons ?? []).filter((x: { severity: string }) => x.severity === "error").map((x: { message: string }) => x.message);
        setMsg("The photo can't be read: " + (errs.join("; ") || "please take the photo again."));
        return;
      }
      const sp = j.prediction;
      if (!sp.domain || !Array.isArray(sp.lab)) throw new Error(sp.reason ?? "no reading");
      const pred: Prediction = {
        status: sp.status, modelId: sp.model_id, modelVersion: sp.model_version, estimateMgdl: sp.estimate_mgdl,
        intervalMgdl: sp.interval_mgdl, level: sp.interval_level, lab: sp.lab, lch: sp.lch,
        domain: { status: sp.domain.status, nearestDE: sp.domain.nearest_dE00, nearest: sp.domain.nearest_indices.map((index: number, k: number) => ({ index, dE: sp.domain.nearest_dE00_list[k] })), reasons: sp.domain.reasons },
        reason: sp.reason, warnings: [...sp.warnings, ...j.reasons.filter((x: { severity: string }) => x.severity === "warning").map((x: { message: string }) => x.message)], isBloodGlucose: false,
      };
      finish(j.colour.rgb8_median, sp.lab, pred, source, "server-calibrated", { ...j.quality, calibration_loo_dE00: j.correction?.loo_delta_e_mean ?? "n/a" }, j.previews.pad);
    } catch (e) {
      setMsg(`The research server could not read the colour card right now (${(e as Error).message}). You can still read the strip on this device.`);
      setServerFailed(true);
    } finally { setBusy(false); }
  }, [elapsed, settings, finish]);

  const capture = useCallback(() => {
    const v = videoRef.current;
    if (!v || !v.videoWidth) return;
    if (settings.serverAnalysisConsent) {
      const c = document.createElement("canvas");
      c.width = v.videoWidth; c.height = v.videoHeight;
      c.getContext("2d")!.drawImage(v, 0, 0);
      c.toBlob((b) => b && analyseOnServer(b, "camera"), "image/jpeg", 0.95);
    } else analyseOnDevice(v, v.videoWidth, v.videoHeight, GUIDE, "camera");
  }, [analyseOnDevice, analyseOnServer, settings.serverAnalysisConsent]);
  const captureRef = useRef(capture);
  captureRef.current = capture;

  const onUpload = (f: File | undefined) => {
    if (!f) return;
    if (!/^image\/(jpeg|png|webp)$/.test(f.type)) { setMsg("Unsupported file type. Use JPEG, PNG or WEBP."); return; }
    if (f.size > 15 * 1024 * 1024) { setMsg("File larger than 15 MB."); return; }
    const url = URL.createObjectURL(f);
    const img = new Image();
    img.onload = () => { stop(); setCam("idle"); setStill(img); setRoi(GUIDE); setMsg(""); };
    img.onerror = () => setMsg("The file could not be decoded as an image.");
    img.src = url;
    (img as HTMLImageElement & { _file?: File })._file = f;
  };

  // manual ROI drag on still image
  const onPointer = (e: React.PointerEvent<HTMLDivElement>, phase: "down" | "move" | "up") => {
    const rect = e.currentTarget.getBoundingClientRect();
    const px = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    const py = Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height));
    if (phase === "down") { dragRef.current = { x: px, y: py }; e.currentTarget.setPointerCapture(e.pointerId); }
    else if (dragRef.current) {
      const a = dragRef.current;
      const r = { x: Math.min(a.x, px), y: Math.min(a.y, py), w: Math.abs(px - a.x), h: Math.abs(py - a.y) };
      if (r.w > 0.02 && r.h > 0.02) setRoi(r);
      if (phase === "up") dragRef.current = null;
    }
  };

  if (dataError || !data) {
    return (
      <div className="page">
        <div className="page-head"><div><h1>Scan a strip</h1><p>Loading…</p></div></div>
        {dataError ? <ErrorState error={dataError} /> : <Loading what="calibration models" />}
      </div>
    );
  }

  const top = quality?.messages[0];
  return (
    <div className="page narrow fade-in">
      <div className="page-head">
        <div><h1>Scan a strip</h1><p>Takes about 4 minutes. Works with the original glucose test strips.</p></div>
      </div>
      <ol className="steps" aria-label="How to scan">
        <li>
          <div><b>Put a drop of the liquid on the strip, then start the timer.</b><span>The colour needs 3 minutes to develop.</span></div>
          <div className="row">
            <button className="btn" onClick={() => { setTimerStart(Date.now()); setNow(Date.now()); }}>{timerStart ? "Restart timer" : `Start ${fmt(REACTION_S)} timer`}</button>
            {timerStart !== null && <span className="timer-big" role="timer" aria-live="off">{fmt(elapsed!)}</span>}
            {timerStart !== null && <span className={`tag ${inWindow ? "tag-ok" : elapsed! > WINDOW[1] ? "tag-bad" : "tag-warn"}`}>{elapsed! < WINDOW[0] ? "Keep waiting" : inWindow ? "Take the photo now" : "Too late, use a new strip"}</span>}
          </div>
        </li>
        <li>
          <div><b>When the timer says so, take a photo of the strip.</b><span>Use good, even light and hold the phone steady. Or choose a photo you already took.</span></div>
          <div className="row">
            {!still && cam !== "active" && <button className="btn btn-primary" onClick={() => start()}>Open camera</button>}
            <label className="btn" style={{ cursor: "pointer" }}>Choose a photo<input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" onChange={(e) => onUpload(e.target.files?.[0])} /></label>
          </div>
        </li>
        <li>
          <div><b>Check the dashed box covers the coloured square, then read the strip.</b><span>Drag on the photo to move the box.</span></div>
          {still && (
            <div className="row">
              <button className="btn btn-primary" disabled={busy} onClick={() => analyseOnDevice(still, still.naturalWidth, still.naturalHeight, roi, "upload")}>Read the strip</button>
              <button className="btn" disabled={busy || !settings.serverAnalysisConsent} title={settings.serverAnalysisConsent ? "" : "Turn on photo sending in Settings first"}
                onClick={() => { const f = (still as HTMLImageElement & { _file?: File })._file; if (f) analyseOnServer(f, "upload"); }}>Read with colour card</button>
              <button className="btn btn-quiet" onClick={() => { setStill(null); start(deviceId || undefined); }}>Retake</button>
            </div>
          )}
        </li>
      </ol>
      <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr)", gap: 12 }}>
        <div className="scan" data-testid="scan-view" hidden={!still && cam === "idle"}>
          {!still && <video ref={videoRef} playsInline muted aria-label="Live camera preview" />}
          {still && <img src={still.src} alt="Uploaded strip photograph" />}
          {!still && cam !== "active" && (
            <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", color: "#d9e2ec", padding: 24, textAlign: "center" }}>
              <div className="stack" style={{ alignItems: "center", maxWidth: 360 }}>
                {cam === "idle" && <><p>The camera is off. Photos stay on this device unless you choose otherwise in Settings.</p><button className="btn btn-primary" onClick={() => start()}>Open camera</button></>}
                {cam === "requesting" && <p>Please allow camera access in the pop-up.</p>}
                {(cam === "denied" || cam === "unavailable" || cam === "error") && <><p role="alert">{camError}</p><button className="btn" onClick={() => start()}>Try again</button></>}
              </div>
            </div>
          )}
          {!still && cam === "active" && (
            <div className="scan-overlay">
              <div className={`guide ${quality?.acceptable ? "ok" : ""}`} style={{ left: `${GUIDE.x * 100}%`, top: `${GUIDE.y * 100}%`, width: `${GUIDE.w * 100}%`, height: `${GUIDE.h * 100}%` }}>
                <span className="guide-corner tl" /><span className="guide-corner tr" /><span className="guide-corner bl" /><span className="guide-corner br" />
                {pad && quality && (
                  <div className="pad-box" style={{ left: `${(pad.bbox[0] / 320) * 100}%`, top: `${(pad.bbox[1] / (320 * (GUIDE.h / GUIDE.w) * ((videoRef.current?.videoHeight ?? 3) / (videoRef.current?.videoWidth ?? 4)))) * 100}%`, width: `${(pad.bbox[2] / 320) * 100}%`, height: `${(pad.bbox[3] / (320 * (GUIDE.h / GUIDE.w) * ((videoRef.current?.videoHeight ?? 3) / (videoRef.current?.videoWidth ?? 4)))) * 100}%` }} />
                )}
              </div>
            </div>
          )}
          {still && (
            <div className="roi-layer" onPointerDown={(e) => onPointer(e, "down")} onPointerMove={(e) => onPointer(e, "move")} onPointerUp={(e) => onPointer(e, "up")} aria-label="Drag to select the reactive pad region">
              <div className="roi-rect" style={{ left: `${roi.x * 100}%`, top: `${roi.y * 100}%`, width: `${roi.w * 100}%`, height: `${roi.h * 100}%` }} />
            </div>
          )}
          <div className="scan-hud">
            {!still && cam === "active" && top ? <span className={`hud-chip ${top.level}`} role="status" aria-live="polite">{top.text}</span> : <span />}
            {timerStart !== null && (
              <span className={`hud-chip ${inWindow ? "ok" : elapsed! > WINDOW[1] ? "block" : "warn"}`}>
                <span className="timer-ring">{fmt(elapsed!)}</span>
                {elapsed! < WINDOW[0] ? "Keep waiting" : inWindow ? "Take the photo now" : "Too late"}
              </span>
            )}
          </div>
          {!still && cam === "active" && (
            <div className="scan-bottom">
              <button className="shutter" aria-label="Take photo" disabled={busy || !quality?.acceptable} onClick={capture} />
            </div>
          )}
        </div>
        {msg && <div className="notice notice-bad" role="alert">{msg}</div>}
        {serverFailed && !still && cam === "active" && (
          <button className="btn btn-sm" onClick={() => { const v = videoRef.current; setServerFailed(false); if (v?.videoWidth) analyseOnDevice(v, v.videoWidth, v.videoHeight, GUIDE, "camera"); }}>
            Read this photo on this device instead
          </button>
        )}
        <details className="details panel panel-pad">
          <summary>Camera settings and technical details</summary>
          <div className="stack" style={{ marginTop: 12 }}>
            <label className="row small"><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> Take the photo automatically when the picture is steady and the timer is ready</label>
            {devices.length > 1 && (
              <label className="field">Camera
                <select value={deviceId} onChange={(e) => { setDeviceId(e.target.value); start(e.target.value); }}>
                  {devices.map((d, i) => <option key={d.deviceId} value={d.deviceId}>{d.label || `Camera ${i + 1}`}</option>)}
                </select>
              </label>
            )}
            <p className="small muted">Accepted photo time: {WINDOW[0]}–{WINDOW[1]} s after wetting (assumed tolerance around the original 3:00 protocol). {settings.serverAnalysisConsent ? "With your consent, photos can be sent to the research server for colour-card calibration." : "Photos are read on this device without colour-card calibration."}</p>
            {quality ? (
              <dl className="kv small">
                <dt>Sharpness</dt><dd>{quality.sharpness.toFixed(0)}</dd>
                <dt>Brightness</dt><dd>{quality.brightness.toFixed(0)} / 255</dd>
                <dt>Glare</dt><dd>{(quality.glareFrac * 100).toFixed(1)} %</dd>
                <dt>Pad colour</dt><dd>{pad ? <span className="row"><span className="swatch" style={{ background: `rgb(${pad.rgb.join(",")})` }} />L* {pad.lab[0].toFixed(1)} a* {pad.lab[1].toFixed(1)} b* {pad.lab[2].toFixed(1)}</span> : "not found"}</dd>
              </dl>
            ) : <p className="small muted">Open the camera to see live picture-quality checks.</p>}
          </div>
        </details>
      </div>
    </div>
  );
}
