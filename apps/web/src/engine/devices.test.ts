import { afterEach, describe, expect, it, vi } from "vitest";
import { TelemetryBuffer, WebSocketAdapter } from "./devices";
import { DEFAULT_LENS, LensSimulator, type Packet } from "./simulator";

function packets(n: number, seed = 1): Packet[] {
  const sim = new LensSimulator({ ...DEFAULT_LENS, seed, dropoutProb: 0 });
  const out: Packet[] = [];
  while (out.length < n) { const p = sim.step(); if (p) out.push(p); }
  return out;
}

describe("TelemetryBuffer", () => {
  it("rejects duplicates and counts gaps", () => {
    const b = new TelemetryBuffer();
    const ps = packets(10);
    ps.forEach((p) => b.push(p));
    expect(b.push(ps[3])).toBe("duplicate");
    const b2 = new TelemetryBuffer();
    ps.filter((_, i) => i !== 4 && i !== 5).forEach((p) => b2.push(p));
    expect(b2.gaps).toBe(2);
  });

  it("treats a sequence reset as a device restart, not duplicates", () => {
    const b = new TelemetryBuffer(10_000);
    packets(1500, 1).forEach((p) => b.push(p));
    const reboot = packets(20, 2).map((p) => ({ ...p, timestampS: p.timestampS + 1e6 }));
    const res = reboot.map((p) => b.push(p));
    expect(res[0]).toBe("restart");
    expect(res.slice(1).every((r) => r === "ok")).toBe(true);
    expect(b.resets).toBe(1);
    expect(b.duplicates).toBe(0);
  });

  it("keeps memory bounded and packets time-ordered", () => {
    const b = new TelemetryBuffer(1000);
    const ps = packets(7000);
    [...ps.slice(0, 50).reverse(), ...ps.slice(50)].forEach((p) => b.push(p));
    expect(b.packets.length).toBe(1000);
    for (let i = 1; i < b.packets.length; i++) expect(b.packets[i].timestampS).toBeGreaterThanOrEqual(b.packets[i - 1].timestampS);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const seen = (b as any).seen.get(ps[0].deviceId) as Set<number>;
    expect(seen.size).toBeLessThanOrEqual(TelemetryBuffer.WINDOW * 1.2 + 1);
  });

  it("rejects malformed packets", () => {
    const b = new TelemetryBuffer();
    const p = packets(1)[0];
    for (const bad of [{ ...p, schema: "x" }, { ...p, seq: 1.5 }, { ...p, seq: -1 }, { ...p, sampleGlucoseMmol: NaN }, { ...p, unit: "mg/dL" }, { ...p, deviceId: "" }]) {
      expect(b.push(bad as Packet)).toBe("invalid");
    }
    expect(b.invalid).toBe(6);
  });
});

class FakeWS {
  static instances: FakeWS[] = [];
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  constructor(public url: string) { FakeWS.instances.push(this); }
  close() { this.onclose?.(); }
}

describe("WebSocketAdapter", () => {
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); FakeWS.instances = []; });

  it("reconnects with backoff, and a pending retry does not fire after disconnect", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("WebSocket", FakeWS);
    const a = new WebSocketAdapter("ws://x/ws/telemetry");
    const states: string[] = [];
    a.onState((s) => states.push(s));
    await a.connect();
    FakeWS.instances[0].onopen?.();
    FakeWS.instances[0].onclose?.(); // server dropped
    expect(states.at(-1)).toBe("reconnecting");
    vi.advanceTimersByTime(1000);
    expect(FakeWS.instances.length).toBe(2);
    FakeWS.instances[1].onclose?.(); // drop again -> retry scheduled
    a.disconnect(); // user disconnects while a retry is pending
    vi.advanceTimersByTime(20_000);
    expect(FakeWS.instances.length).toBe(2);
    expect(states.at(-1)).toBe("disconnected");
  });

  it("gives up after the maximum number of attempts", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("WebSocket", FakeWS);
    const a = new WebSocketAdapter("ws://x");
    let detail = "";
    a.onState((s, d) => { if (s === "disconnected") detail = d ?? ""; });
    await a.connect();
    for (let i = 0; i <= WebSocketAdapter.maxAttempts; i++) {
      FakeWS.instances.at(-1)!.onclose?.();
      vi.advanceTimersByTime(10_000);
    }
    expect(detail).toMatch(/unreachable/);
  });

  it("maps snake_case packets and survives malformed JSON", async () => {
    vi.stubGlobal("WebSocket", FakeWS);
    const a = new WebSocketAdapter("ws://x");
    const got: Packet[] = [];
    a.onPacket((p) => got.push(p));
    await a.connect();
    FakeWS.instances[0].onmessage?.({ data: "{not json" });
    FakeWS.instances[0].onmessage?.({ data: JSON.stringify({ schema: "bst-telemetry-1.0", device_id: "d", seq: 1, timestamp_s: 5, unit: "mmol/L", sample_glucose_mmol: 0.2 }) });
    expect(got.length).toBe(1);
    expect(got[0].deviceId).toBe("d");
    expect(new TelemetryBuffer().push(got[0])).toBe("ok");
  });
});

import { apiBaseOf, DEFAULT_SETTINGS, validApiBase } from "./store";

describe("research server address", () => {
  it("accepts https and localhost only", () => {
    expect(validApiBase("https://bst-research-api.onrender.com")).toBe(true);
    expect(validApiBase("http://localhost:8000")).toBe(true);
    expect(validApiBase("http://example.com")).toBe(false);
    expect(validApiBase("javascript:alert(1)")).toBe(false);
    expect(apiBaseOf({ ...DEFAULT_SETTINGS, apiBase: "http://example.com" })).toBe("");
  });
});
