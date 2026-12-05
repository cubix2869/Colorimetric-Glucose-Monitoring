import { beforeEach, describe, expect, it } from "vitest";
import { DEFAULT_SETTINGS, cleanSettings, isMeasurement, store } from "./store";

class MemStorage {
  data = new Map<string, string>();
  full = false;
  getItem(k: string) { return this.data.get(k) ?? null; }
  setItem(k: string, v: string) { if (this.full) throw new DOMException("full", "QuotaExceededError"); this.data.set(k, v); }
  removeItem(k: string) { this.data.delete(k); }
}

const mem = new MemStorage();
(globalThis as { localStorage?: unknown }).localStorage = mem;

const rec = (id: string) => ({
  id, createdAt: 1, sensorProfile: "p", source: "upload", analysis: "on-device-uncalibrated", rgb: [1, 2, 3],
  quality: {}, reactionSeconds: null, dataCategory: "user_experimental",
  prediction: { status: "ok", modelId: "m", lab: [50, 0, 0] },
});

describe("store", () => {
  beforeEach(() => { mem.data.clear(); mem.full = false; });

  it("survives damaged saved data", () => {
    mem.setItem("bst.history.v1", '{"bad":1}');
    mem.setItem("bst.settings.v1", "[]");
    expect(store.history()).toEqual([]);
    expect(store.settings()).toEqual(DEFAULT_SETTINGS);
    mem.setItem("bst.history.v1", "not json");
    expect(store.history()).toEqual([]);
  });

  it("drops records the screens cannot show", () => {
    mem.setItem("bst.history.v1", JSON.stringify([rec("a"), { id: "b" }, null, 5, { ...rec("c"), prediction: { lab: [1, 2] } }]));
    expect(store.history().map((m) => m.id)).toEqual(["a"]);
    expect(isMeasurement(rec("x"))).toBe(true);
  });

  it("keeps valid settings and replaces invalid ones", () => {
    const s = cleanSettings({ unit: "mmol/L", theme: "neon", intervalLevel: 7, textSize: "large", apiBase: 3 });
    expect(s.unit).toBe("mmol/L");
    expect(s.theme).toBe(DEFAULT_SETTINGS.theme);
    expect(s.intervalLevel).toBe(DEFAULT_SETTINGS.intervalLevel);
    expect(s.textSize).toBe("large");
    expect(s.apiBase).toBe("");
  });

  it("reports a full storage instead of throwing", () => {
    mem.full = true;
    expect(store.add(rec("a") as never)).toBe(false);
    mem.full = false;
    expect(store.add(rec("a") as never)).toBe(true);
    expect(store.history()).toHaveLength(1);
  });
});
