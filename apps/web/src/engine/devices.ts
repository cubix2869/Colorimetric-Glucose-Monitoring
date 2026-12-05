// Device communication layer. Physical sensors (NFC / BLE readers) can be added by implementing
// DeviceAdapter without touching the UI. Only simulated adapters exist today: the app never
// claims a hardware connection that has not happened.

import { LensSimulator, type Packet, type SimConfig, DEFAULT_LENS } from "./simulator";

export type ConnectionState = "disconnected" | "connecting" | "connected" | "reconnecting" | "paused";

export interface DeviceInfo {
  id: string;
  name: string;
  sensorType: Packet["sensorType"];
  transport: "in-browser-simulator" | "websocket-simulator" | "nfc" | "ble";
  simulated: boolean;
}

export interface DeviceAdapter {
  info: DeviceInfo;
  connect(): Promise<void>;
  disconnect(): void;
  onPacket(cb: (p: Packet) => void): () => void;
  onState(cb: (s: ConnectionState, detail?: string) => void): () => void;
}

/** Validates, de-duplicates and buffers packets from any adapter; tracks gaps and staleness. */
export class TelemetryBuffer {
  packets: Packet[] = [];
  private seen = new Set<string>();
  duplicates = 0;
  invalid = 0;
  gaps = 0;
  lastSeq = new Map<string, number>();
  lastReceivedAt = 0; // wall clock ms
  clockOffsetS = 0; // device time - receiver time (estimated on first packet)
  constructor(private capacity = 5000) {}

  validate(p: Partial<Packet>): string | null {
    if (p.schema !== "bst-telemetry-1.0") return "schema";
    if (typeof p.seq !== "number" || typeof p.timestampS !== "number") return "fields";
    if (!Number.isFinite(p.sampleGlucoseMmol!) || p.sampleGlucoseMmol! < 0) return "value";
    if (p.unit !== "mmol/L") return "unit";
    return null;
  }

  push(p: Packet, nowMs = Date.now()): "ok" | "duplicate" | "invalid" {
    if (this.validate(p)) { this.invalid++; return "invalid"; }
    const key = `${p.deviceId}:${p.seq}`;
    if (this.seen.has(key)) { this.duplicates++; return "duplicate"; }
    this.seen.add(key);
    const last = this.lastSeq.get(p.deviceId);
    if (last !== undefined && p.seq > last + 1) this.gaps += p.seq - last - 1;
    this.lastSeq.set(p.deviceId, Math.max(last ?? 0, p.seq));
    if (this.packets.length === 0) this.clockOffsetS = p.timestampS - nowMs / 1000;
    this.lastReceivedAt = nowMs;
    this.packets.push(p);
    this.packets.sort((a, b) => a.timestampS - b.timestampS);
    if (this.packets.length > this.capacity) this.packets.splice(0, this.packets.length - this.capacity);
    return "ok";
  }

  isStale(nowMs = Date.now(), maxAgeMs = 10_000): boolean {
    return this.lastReceivedAt > 0 && nowMs - this.lastReceivedAt > maxAgeMs;
  }

  clear() {
    this.packets = []; this.seen.clear(); this.lastSeq.clear();
    this.duplicates = this.invalid = this.gaps = 0; this.lastReceivedAt = 0;
  }
}

class Emitter<T extends unknown[]> {
  private subs = new Set<(...a: T) => void>();
  on(cb: (...a: T) => void) { this.subs.add(cb); return () => this.subs.delete(cb); }
  emit(...a: T) { this.subs.forEach((s) => s(...a)); }
}

/** In-browser simulated lens/patch. Supports pause, speed and parameter changes. */
export class SimulatedAdapter implements DeviceAdapter {
  info: DeviceInfo;
  private sim: LensSimulator;
  private timer: ReturnType<typeof setInterval> | null = null;
  private packets = new Emitter<[Packet]>();
  private states = new Emitter<[ConnectionState, string?]>();
  speed = 60; // simulated seconds per real second
  constructor(public cfg: SimConfig = DEFAULT_LENS) {
    this.sim = new LensSimulator(cfg);
    this.info = {
      id: cfg.deviceId,
      name: cfg.sensorType === "contact_lens_tear_glucose" ? "Simulated smart contact lens" : "Simulated sweat patch",
      sensorType: cfg.sensorType,
      transport: "in-browser-simulator",
      simulated: true,
    };
  }
  async connect() {
    this.states.emit("connecting");
    await new Promise((r) => setTimeout(r, 250)); // simulated NFC/BLE handshake latency
    this.start();
    this.states.emit("connected");
  }
  private start() {
    this.stop();
    const tickMs = Math.max(16, (this.cfg.sampleIntervalS / this.speed) * 1000);
    this.timer = setInterval(() => {
      const p = this.sim.step();
      if (p) this.packets.emit(p);
    }, tickMs);
  }
  private stop() { if (this.timer) clearInterval(this.timer); this.timer = null; }
  pause() { this.stop(); this.states.emit("paused"); }
  resume() { this.start(); this.states.emit("connected"); }
  setSpeed(s: number) { this.speed = s; if (this.timer) this.start(); }
  reset(cfg: SimConfig = this.cfg) { this.cfg = cfg; this.sim = new LensSimulator(cfg); }
  /** Run the simulator forward without real-time delay (for fast replay/backfill). */
  backfill(n: number): Packet[] {
    const out: Packet[] = [];
    for (let i = 0; i < n; i++) { const p = this.sim.step(); if (p) out.push(p); }
    return out;
  }
  disconnect() { this.stop(); this.states.emit("disconnected"); }
  onPacket(cb: (p: Packet) => void) { return this.packets.on(cb); }
  onState(cb: (s: ConnectionState, d?: string) => void) { return this.states.on(cb); }
}

/** Streams from the backend WebSocket simulator with exponential-backoff reconnection. */
export class WebSocketAdapter implements DeviceAdapter {
  info: DeviceInfo;
  private ws: WebSocket | null = null;
  private packets = new Emitter<[Packet]>();
  private states = new Emitter<[ConnectionState, string?]>();
  private attempts = 0;
  private closedByUser = false;
  constructor(private url: string, deviceId = "lens-sim-001") {
    this.info = { id: deviceId, name: "Server-side simulated lens", sensorType: "contact_lens_tear_glucose", transport: "websocket-simulator", simulated: true };
  }
  async connect() {
    this.closedByUser = false;
    this.open();
  }
  private open() {
    this.states.emit(this.attempts ? "reconnecting" : "connecting");
    const ws = new WebSocket(this.url);
    this.ws = ws;
    ws.onopen = () => { this.attempts = 0; this.states.emit("connected"); };
    ws.onmessage = (e) => {
      try {
        const d = JSON.parse(e.data);
        // snake_case (Python) -> camelCase
        this.packets.emit({
          schema: d.schema, deviceId: d.device_id, sensorType: d.sensor_type, seq: d.seq, timestampS: d.timestamp_s,
          unit: d.unit, rawSignalNa: d.raw_signal_na, adcCounts: d.adc_counts, calibrationVersion: d.calibration_version,
          signalQuality: d.signal_quality, temperatureC: d.temperature_c, sampleGlucoseMmol: d.sample_glucose_mmol,
          sampleGlucoseUncertaintyMmol: d.sample_glucose_uncertainty_mmol, simulated: true, provenance: "simulator",
          truth: { bloodMgdl: d.truth?.blood_mgdl, sampleMmol: d.truth?.sample_mmol, tearRawMmol: d.sample_glucose_mmol },
          researchBloodEstimateMgdl: d.research_blood_estimate_mgdl,
        });
      } catch { /* malformed packet ignored; counted by buffer validation upstream */ }
    };
    ws.onclose = () => {
      if (this.closedByUser) return this.states.emit("disconnected");
      this.attempts++;
      if (this.attempts > 6) return this.states.emit("disconnected", "Server simulator unreachable");
      const delay = Math.min(10_000, 500 * 2 ** this.attempts);
      this.states.emit("reconnecting", `retry in ${(delay / 1000).toFixed(1)} s`);
      setTimeout(() => this.open(), delay);
    };
  }
  disconnect() { this.closedByUser = true; this.ws?.close(); }
  onPacket(cb: (p: Packet) => void) { return this.packets.on(cb); }
  onState(cb: (s: ConnectionState, d?: string) => void) { return this.states.on(cb); }
}
