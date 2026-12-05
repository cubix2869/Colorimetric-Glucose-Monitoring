// Local-first persistence (localStorage). Photos are never stored; only derived colour values.
import type { Prediction } from "./model";
import type { GlucoseUnit, Vec3 } from "./colour";

export interface Measurement {
  id: string;
  createdAt: number;
  sensorProfile: string;
  source: "camera" | "upload" | "colour-picker";
  analysis: "on-device-uncalibrated" | "server-calibrated";
  prediction: Prediction;
  rgb: Vec3;
  quality: Record<string, number | boolean | string>;
  reactionSeconds: number | null;
  dataCategory: "user_experimental";
  note?: string;
}

export interface Settings {
  unit: GlucoseUnit;
  theme: "system" | "light" | "dark";
  modelId: string;
  intervalLevel: number;
  serverAnalysisConsent: boolean;
  apiBase: string;
  textSize: "normal" | "large";
}

const ENV_API = (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/$/, "") ?? "";
/** The API to call: the user's override if set, else the deployment's VITE_API_BASE, else same origin. */
export function apiBaseOf(s: Settings): string {
  return validApiBase(s.apiBase) ? s.apiBase.replace(/\/$/, "") : ENV_API;
}
/** Only https servers, or a server on this computer, may receive photos. */
export function validApiBase(v: string): boolean {
  try {
    const u = new URL(v);
    return u.protocol === "https:" || (u.protocol === "http:" && ["localhost", "127.0.0.1"].includes(u.hostname));
  } catch { return false; }
}

export const DEFAULT_SETTINGS: Settings = {
  unit: "mg/dL",
  theme: "system",
  modelId: "gox-v1-gp-trend",
  intervalLevel: 0.9,
  serverAnalysisConsent: false,
  apiBase: "",
  textSize: "normal",
};

const K_HIST = "bst.history.v1";
const K_SET = "bst.settings.v1";

function safeParse(s: string | null): unknown {
  if (!s) return undefined;
  try { return JSON.parse(s); } catch { return undefined; }
}

function read(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}

/** Storage can be full or blocked (private browsing). Report failure instead of crashing the page. */
function write(key: string, value: string): boolean {
  try { localStorage.setItem(key, value); return true; } catch { return false; }
}

const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const isVec3 = (v: unknown) => Array.isArray(v) && v.length === 3 && v.every(isNum);

/** Keep only records with the fields the screens read; a hand-edited or old record must not break the app. */
export function isMeasurement(v: unknown): v is Measurement {
  if (!v || typeof v !== "object") return false;
  const m = v as Partial<Measurement>;
  const p = m.prediction as Partial<Prediction> | undefined;
  return typeof m.id === "string" && isNum(m.createdAt) && !!p && typeof p === "object"
    && isVec3(m.rgb) && isVec3(p.lab) && typeof p.status === "string" && typeof p.modelId === "string";
}

export function cleanSettings(raw: unknown): Settings {
  const s: Settings = { ...DEFAULT_SETTINGS };
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return s;
  const r = raw as Record<string, unknown>;
  if (r.unit === "mg/dL" || r.unit === "mmol/L") s.unit = r.unit;
  if (r.theme === "system" || r.theme === "light" || r.theme === "dark") s.theme = r.theme;
  if (typeof r.modelId === "string" && r.modelId) s.modelId = r.modelId;
  if (isNum(r.intervalLevel) && r.intervalLevel > 0 && r.intervalLevel < 1) s.intervalLevel = r.intervalLevel;
  if (typeof r.serverAnalysisConsent === "boolean") s.serverAnalysisConsent = r.serverAnalysisConsent;
  if (typeof r.apiBase === "string") s.apiBase = r.apiBase;
  if (r.textSize === "normal" || r.textSize === "large") s.textSize = r.textSize;
  return s;
}

export const store = {
  history(): Measurement[] {
    const h = safeParse(read(K_HIST));
    return Array.isArray(h) ? h.filter(isMeasurement) : [];
  },
  /** Returns false when the browser refused to store the result. */
  add(m: Measurement): boolean {
    const h = store.history();
    h.unshift(m);
    return write(K_HIST, JSON.stringify(h.slice(0, 2000)));
  },
  remove(id: string) {
    write(K_HIST, JSON.stringify(store.history().filter((m) => m.id !== id)));
  },
  clear() { try { localStorage.removeItem(K_HIST); } catch { /* storage blocked */ } },
  settings(): Settings {
    return cleanSettings(safeParse(read(K_SET)));
  },
  saveSettings(s: Settings) { write(K_SET, JSON.stringify(s)); },
  exportJson(): string {
    return JSON.stringify({ exportedAt: new Date().toISOString(), notice: "Research data. Not blood glucose.", history: store.history() }, null, 2);
  },
  exportCsv(): string {
    const rows = store.history().map((m) => [
      new Date(m.createdAt).toISOString(), m.sensorProfile, m.source, m.analysis, m.prediction.modelId, m.prediction.modelVersion,
      m.prediction.status, m.prediction.estimateMgdl?.toFixed(1) ?? "", m.prediction.intervalMgdl?.[0]?.toFixed(1) ?? "",
      m.prediction.intervalMgdl?.[1]?.toFixed(1) ?? "", ...m.prediction.lab.map((v) => v.toFixed(3)), m.reactionSeconds ?? "",
    ].join(","));
    return ["time,sensor_profile,source,analysis,model,model_version,status,estimate_mgdl,lo_mgdl,hi_mgdl,L,a,b,reaction_s", ...rows].join("\n");
  },
};

export function uid(): string {
  return (crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`);
}

export function download(name: string, text: string, type = "application/json") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
