// App-wide telemetry hub: owns device adapters and the validated packet buffer so that live
// simulated telemetry keeps flowing while the user moves between screens.
import { SimulatedAdapter, TelemetryBuffer, WebSocketAdapter, type ConnectionState, type DeviceAdapter } from "./devices";
import { DEFAULT_LENS, type Packet, type SimConfig } from "./simulator";

export interface DeviceSlot {
  adapter: DeviceAdapter;
  state: ConnectionState;
  detail?: string;
  buffer: TelemetryBuffer;
}

export class TelemetryHub {
  slots = new Map<string, DeviceSlot>();
  private listeners = new Set<() => void>();
  version = 0;

  constructor() {
    this.register(new SimulatedAdapter({ ...DEFAULT_LENS }));
    this.register(new SimulatedAdapter({ ...DEFAULT_LENS, deviceId: "patch-sim-001", sensorType: "sweat_patch_glucose", partitionRatio: 1 / 100, lagMin: 15, sensorNoiseNa: 0.35, seed: 7 }));
    // Hosted builds set VITE_API_BASE (e.g. the Render URL); locally the dev proxy serves /ws on this host.
    const api = (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/$/, "");
    const base = api ? new URL(api) : new URL(location.href);
    const proto = base.protocol === "https:" ? "wss" : "ws";
    this.register(new WebSocketAdapter(`${proto}://${base.host}/ws/telemetry?device_id=lens-sim-server&speed=60`, "lens-sim-server"));
  }

  register(adapter: DeviceAdapter) {
    const slot: DeviceSlot = { adapter, state: "disconnected", buffer: new TelemetryBuffer() };
    adapter.onPacket((p: Packet) => { slot.buffer.push(p); this.bump(); });
    adapter.onState((s, d) => { slot.state = s; slot.detail = d; this.bump(); });
    this.slots.set(adapter.info.id, slot);
  }

  subscribe(cb: () => void) { this.listeners.add(cb); return () => { this.listeners.delete(cb); }; }
  private bump() { this.version++; this.listeners.forEach((l) => l()); }

  /** Fast-forward a simulated device without real-time delay. */
  fastForward(id: string, samples: number) {
    const a = this.sim(id);
    const slot = this.slots.get(id);
    if (!a || !slot) return;
    for (const p of a.backfill(samples)) slot.buffer.push(p);
    this.bump();
  }

  sim(id: string): SimulatedAdapter | null {
    const a = this.slots.get(id)?.adapter;
    return a instanceof SimulatedAdapter ? a : null;
  }

  resetSim(id: string, cfg: Partial<SimConfig>) {
    const a = this.sim(id);
    const slot = this.slots.get(id);
    if (!a || !slot) return;
    const wasRunning = slot.state === "connected";
    a.disconnect();
    a.reset({ ...a.cfg, ...cfg });
    slot.buffer.clear();
    if (wasRunning) a.connect();
    this.bump();
  }
}
