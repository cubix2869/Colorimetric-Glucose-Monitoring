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

/** Validates, de-duplicates and buffers packets from any adapter; tracks gaps, restarts and staleness.
 *  Mirrors backend/telemetry/simulator.py PacketValidator. Memory is bounded. */
export class TelemetryBuffer {
  static readonly RESET_BACKSTEP = 1000; // seq this far below the last => device restarted
  static readonly WINDOW = 5000; // remembered sequence numbers per device
  packets: Packet[] = [];
  private seen = new Map<string, Set<number>>();
  duplicates = 0;
  invalid = 0;
  gaps = 0;
  resets = 0;
  lastSeq = new Map<string, number>();
  lastReceivedAt = 0; // wall clock ms
  clockOffsetS = 0; // device time - receiver time (estimated on first packet)
  constructor(private capacity = 5000) {}

  validate(p: Partial<Packet>): string | null {
    if (!p || typeof p !== "object") return "fields";
    if (p.schema !== "bst-telemetry-1.0") return "schema";
    if (typeof p.deviceId !== "string" || !p.deviceId) return "fields";
    if (!Number.isInteger(p.seq) || p.seq! < 0 || !Number.isFinite(p.timestampS!)) return "fields";
    if (!Number.isFinite(p.sampleGlucoseMmol!) || p.sampleGlucoseMmol! < 0) return "value";
    if (p.unit !== "mmol/L") return "unit";
    return null;
  }

  push(p: Packet, nowMs = Date.now()): "ok" | "duplicate" | "invalid" | "restart" {
    if (this.validate(p)) { this.invalid++; return "invalid"; }
    let last = this.lastSeq.get(p.deviceId);
    let result: "ok" | "restart" = "ok";
    if (last !== undefined && p.seq + TelemetryBuffer.RESET_BACKSTEP < last) {
      // Device restarted: its sequence counter began again. Keep the history, forget old seq numbers.
      this.seen.set(p.deviceId, new Set());
      this.resets++;
      last = undefined;
      result = "restart";
    }
    let seen = this.seen.get(p.deviceId);
    if (!seen) { seen = new Set(); this.seen.set(p.deviceId, seen); }
    if (seen.has(p.seq)) { this.duplicates++; return "duplicate"; }
    seen.add(p.seq);
    if (last !== undefined && p.seq > last + 1) this.gaps += p.seq - last - 1;
    const newLast = last === undefined ? p.seq : Math.max(last, p.seq);
    this.lastSeq.set(p.deviceId, newLast);
    if (seen.size > TelemetryBuffer.WINDOW * 1.2) {
      const floor = newLast - TelemetryBuffer.WINDOW;
      this.seen.set(p.deviceId, new Set([...seen].filter((x) => x > floor)));
    }
    if (this.packets.length === 0) this.clockOffsetS = p.timestampS - nowMs / 1000;
    this.lastReceivedAt = nowMs;
    // Insert in time order (packets almost always arrive in order, so scan from the end).
    let i = this.packets.length;
    while (i > 0 && this.packets[i - 1].timestampS > p.timestampS) i--;
    this.packets.splice(i, 0, p);
    if (this.packets.length > this.capacity) this.packets.splice(0, this.packets.length - this.capacity);
    return result;
  }

  isStale(nowMs = Date.now(), maxAgeMs = 10_000): boolean {
    return this.lastReceivedAt > 0 && nowMs - this.lastReceivedAt > maxAgeMs;
  }

  clear() {
    this.packets = []; this.seen.clear(); this.lastSeq.clear();
    this.duplicates = this.invalid = this.gaps = this.resets = 0; this.lastReceivedAt = 0;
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
  private retryTimer: ReturnType<typeof setTimeout> | null = null;
  static maxAttempts = 6;
  constructor(private url: string, deviceId = "lens-sim-001") {
    this.info = { id: deviceId, name: "Server-side simulated lens", sensorType: "contact_lens_tear_glucose", transport: "websocket-simulator", simulated: true };
  }
  async connect() {
    this.closedByUser = false;
    this.attempts = 0;
    if (this.retryTimer) { clearTimeout(this.retryTimer); this.retryTimer = null; }
    this.open();
  }
  private open() {
    if (this.closedByUser) return; // a pending retry must not reconnect after the user disconnected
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
      if (this.attempts > WebSocketAdapter.maxAttempts) return this.states.emit("disconnected", "Server simulator unreachable");
      const delay = Math.min(10_000, 500 * 2 ** this.attempts);
      this.states.emit("reconnecting", `retry in ${(delay / 1000).toFixed(1)} s`);
      this.retryTimer = setTimeout(() => { this.retryTimer = null; this.open(); }, delay);
    };
  }
  disconnect() {
    this.closedByUser = true;
    if (this.retryTimer) { clearTimeout(this.retryTimer); this.retryTimer = null; this.states.emit("disconnected"); }
    this.ws?.close();
  }
  onPacket(cb: (p: Packet) => void) { return this.packets.on(cb); }
  onState(cb: (s: ConnectionState, d?: string) => void) { return this.states.on(cb); }
}
