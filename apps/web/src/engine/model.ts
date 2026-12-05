// On-device inference for registered models (portable JSON exported by ml/training/register.py).
// Implements the same Gaussian-process / forest maths as Python; parity is tested against
// fixtures generated from the Python models (scripts/build_web_data.py).

import { deltaE2000, labToLch, type Vec3 } from "./colour";

export interface GpExport {
  type: "gp-rbf";
  scaler_mean: number[];
  scaler_scale: number[];
  X_train: number[][];
  alpha: number[];
  L: number[][];
  constant: number;
  length_scale: number[];
  white_noise: number;
  y_mean: number;
  y_std: number;
  target: "log10_mgdl";
  trend?: { coef: number[]; intercept: number } | null;
}

export interface ForestExport {
  type: "forest";
  target: "log10_mgdl" | "mgdl";
  trees: { left: number[]; right: number[]; feature: number[]; threshold: number[]; value: number[] }[];
}

export interface ModelCard {
  model_id: string;
  version: string;
  description: string;
  sensor_profile: string;
  kind: "gp" | "gp-trend" | "extratrees" | "rf-original";
  validated_range_mgdl: [number, number];
  conformal_quantiles: Record<string, number>;
  domain: { nn_warn: number; nn_reject: number; hue_range: [number, number]; L_range: [number, number] };
  validation: Record<string, unknown> & {
    mard_pct: number;
    mae: number;
    interval_coverage: Record<string, number>;
    interval_coverage_by_band?: Record<string, Record<string, number>>;
    bands: Record<string, { mae: number; mard_pct: number }>;
  };
  limitations: string[];
  [k: string]: unknown;
}

export interface LoadedModel {
  card: ModelCard;
  portable: GpExport | ForestExport;
}

export interface CalibrationPoint {
  lab: Vec3;
  conc: number;
}

export type PredictionStatus =
  | "quantified"
  | "quantified_low_confidence"
  | "quantified_uncalibrated"
  | "below_range"
  | "above_range"
  | "not_quantifiable";

export interface Prediction {
  status: PredictionStatus;
  modelId: string;
  modelVersion: string;
  estimateMgdl: number | null;
  intervalMgdl: [number | null, number | null] | null;
  level: number;
  lab: Vec3;
  lch: Vec3;
  domain: DomainAssessment;
  reason?: string;
  warnings: string[];
  isBloodGlucose: false;
}

export interface DomainAssessment {
  status: "in_domain" | "sparse" | "out_of_domain";
  nearestDE: number;
  nearest: { index: number; dE: number }[];
  reasons: string[];
}

function rbf(a: number[], b: number[], ls: number[]): number {
  let s = 0;
  for (let i = 0; i < a.length; i++) {
    const d = (a[i] - b[i]) / ls[i];
    s += d * d;
  }
  return Math.exp(-0.5 * s);
}

/** Forward substitution L v = k (L lower-triangular). */
function solveLower(L: number[][], k: number[]): number[] {
  const n = k.length;
  const v = new Array<number>(n);
  for (let i = 0; i < n; i++) {
    let s = k[i];
    const row = L[i];
    for (let j = 0; j < i; j++) s -= row[j] * v[j];
    v[i] = s / row[i];
  }
  return v;
}

export function gpPredictLog(m: GpExport, x: number[]): { mu: number; sd: number } {
  const xs = x.map((v, i) => (v - m.scaler_mean[i]) / m.scaler_scale[i]);
  const k = m.X_train.map((xt) => m.constant * rbf(xs, xt, m.length_scale));
  let mean = 0;
  for (let i = 0; i < k.length; i++) mean += k[i] * m.alpha[i];
  const v = solveLower(m.L, k);
  let vv = 0;
  for (const e of v) vv += e * e;
  // sklearn's predictive std includes the fitted WhiteKernel noise term (k(x,x) = constant + noise).
  const variance = Math.max(0, m.constant + m.white_noise - vv);
  const trend = m.trend ? m.trend.intercept + m.trend.coef.reduce((acc, c, i) => acc + c * xs[i], 0) : 0;
  return { mu: mean * m.y_std + m.y_mean + trend, sd: Math.sqrt(variance) * m.y_std };
}

function treePredict(t: ForestExport["trees"][number], x: number[]): number {
  let node = 0;
  while (t.left[node] !== -1) {
    node = x[t.feature[node]] <= t.threshold[node] ? t.left[node] : t.right[node];
  }
  return t.value[node];
}

export function forestPredict(m: ForestExport, x: number[]): { mu: number; sd: number | null } {
  const preds = m.trees.map((t) => treePredict(t, x));
  const mean = preds.reduce((a, b) => a + b, 0) / preds.length;
  if (m.target === "mgdl") return { mu: Math.log10(Math.max(1, mean)), sd: null };
  const sd = Math.sqrt(preds.reduce((a, b) => a + (b - mean) ** 2, 0) / preds.length) + 0.02;
  return { mu: mean, sd };
}

export function predictLog(model: LoadedModel, lab: Vec3): { mu: number; sd: number | null } {
  return model.portable.type === "gp-rbf"
    ? gpPredictLog(model.portable, lab)
    : forestPredict(model.portable, lab);
}

export function assessDomain(card: ModelCard, train: CalibrationPoint[], lab: Vec3, k = 5): DomainAssessment {
  const d = train.map((p, index) => ({ index, dE: deltaE2000(p.lab, lab) })).sort((a, b) => a.dE - b.dE);
  const nn = d[0]?.dE ?? Infinity;
  const h = labToLch(lab)[2];
  const reasons: string[] = [];
  let status: DomainAssessment["status"] = "in_domain";
  const dom = card.domain;
  if (nn > dom.nn_reject) {
    status = "out_of_domain";
    reasons.push(`Colour is ΔE00 ${nn.toFixed(1)} from the nearest calibration strip (limit ${dom.nn_reject.toFixed(1)})`);
  } else if (nn > dom.nn_warn) {
    status = "sparse";
    reasons.push(`Sparsely sampled colour region (nearest strip ΔE00 ${nn.toFixed(1)})`);
  }
  if (h < dom.hue_range[0] || h > dom.hue_range[1]) {
    status = "out_of_domain";
    reasons.push(`Hue ${h.toFixed(0)}° is outside the strip reaction path (${dom.hue_range[0].toFixed(0)}–${dom.hue_range[1].toFixed(0)}°)`);
  }
  if (lab[0] < dom.L_range[0] || lab[0] > dom.L_range[1]) {
    status = "out_of_domain";
    reasons.push(`Lightness L* ${lab[0].toFixed(0)} outside the calibrated range`);
  }
  return { status, nearestDE: nn, nearest: d.slice(0, k), reasons };
}

/** Warn when held-out coverage in the estimate's band fell short of the nominal level (mirrors Python). */
export function conditionalCoverageWarning(card: ModelCard, estMgdl: number, level: number): string | null {
  const byBand = card.validation.interval_coverage_by_band?.[String(level)];
  if (!byBand) return null;
  for (const [name, cov] of Object.entries(byBand)) {
    const [a, b] = name.split("-");
    const hi = b === "inf" ? Infinity : Number(b);
    if (estMgdl >= Number(a) && estMgdl < hi && cov < level - 0.05) {
      return `In the ${name.replace("-inf", "+")} mg/dL band, ${Math.round(level * 100)}% intervals covered only ${Math.round(cov * 100)}% of held-out strips during validation (few strips there): treat the interval as optimistic`;
    }
  }
  return null;
}

export function predict(
  model: LoadedModel,
  train: CalibrationPoint[],
  lab: Vec3,
  opts: { level?: number; calibrated?: boolean } = {},
): Prediction {
  const level = opts.level ?? 0.9;
  const card = model.card;
  for (const v of lab) if (!Number.isFinite(v)) throw new Error("L*a*b* must be finite");
  const domain = assessDomain(card, train, lab);
  const base = {
    modelId: card.model_id,
    modelVersion: card.version,
    level,
    lab,
    lch: labToLch(lab),
    domain,
    warnings: [] as string[],
    isBloodGlucose: false as const,
  };
  if (domain.status === "out_of_domain") {
    return { ...base, status: "not_quantifiable", estimateMgdl: null, intervalMgdl: null, reason: "This colour doesn't match any test strip we know, so we can't give a number. Check the box is on the coloured square and the light is even." };
  }
  const q = card.conformal_quantiles[String(level)];
  if (q === undefined) throw new Error(`Unsupported interval level ${level}`);
  const { mu, sd } = predictLog(model, lab);
  const half = sd === null ? q : q * sd;
  const est = 10 ** mu;
  const lo = 10 ** (mu - half);
  const hi = 10 ** (mu + half);
  const [vlo, vhi] = card.validated_range_mgdl;
  if (est < vlo) {
    return { ...base, status: "below_range", estimateMgdl: null, intervalMgdl: [null, vlo], reason: `The glucose is lower than this strip can measure (below ${vlo} mg/dL).` };
  }
  if (est > vhi) {
    return { ...base, status: "above_range", estimateMgdl: null, intervalMgdl: [vhi, null], reason: `The glucose is higher than this strip can measure (above ${vhi} mg/dL).` };
  }
  let status: PredictionStatus = domain.status === "in_domain" ? "quantified" : "quantified_low_confidence";
  if (domain.status === "sparse") base.warnings.push("Sparse calibration region: the interval may be optimistic");
  if (opts.calibrated === false) {
    status = "quantified_uncalibrated";
    base.warnings.push("No reference-card calibration: lighting and camera processing are not corrected");
  }
  if (lo < vlo || hi > vhi) base.warnings.push("Interval truncated to the calibrated range");
  const bandWarn = conditionalCoverageWarning(card, est, level);
  if (bandWarn) base.warnings.push(bandWarn);
  return { ...base, status, estimateMgdl: est, intervalMgdl: [Math.max(lo, vlo), Math.min(hi, vhi)] };
}

export const STATUS_LABEL: Record<PredictionStatus, string> = {
  quantified: "Reliable reading",
  quantified_low_confidence: "Rough reading",
  quantified_uncalibrated: "Rough reading (no colour card)",
  below_range: "Too low to measure",
  above_range: "Too high to measure",
  not_quantifiable: "Can't read this colour",
};
