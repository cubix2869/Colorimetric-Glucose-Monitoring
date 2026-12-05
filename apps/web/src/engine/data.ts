// Loads generated research data (apps/web/public/generated, produced by `make train`).
import type { CalibrationPoint, LoadedModel, ModelCard } from "./model";
import type { Vec3 } from "./colour";

export interface StripRow {
  id: string; row: number; conc: number; rgb: Vec3; hex: string; lab: Vec3; labStored: Vec3;
  chroma: number; hue: number; category: string; device: string; matrix: string;
}

export interface ExternalLevel { glucose_mgdl: number; R: number; G: number; B: number; L: number; a: number; b: number; de_blank: number; de_blank_sd: number; pixel_spread_de: number; de_step_from_previous: number | null }
export interface ExternalLoco { feature: string; glucose_mgdl: number; extrapolation: boolean; pred_mean: number; abs_err: number }
export interface ExternalSummary {
  source: string; data_category: string; sensor_profile: string; note: string; n_pads: number;
  levels: ExternalLevel[];
  spearman: Record<string, number>;
  loco: Record<string, { mae_interior_mgdl: number; mae_all_mgdl: number; by_level: ExternalLoco[] }>;
  lod: { feature: string; lod_mgdl: number | null; slope_per_mgdl: number; sd_blank: number }[];
  zero_shot_gox_model: { available: boolean; n?: number; refused_all?: boolean; status_counts?: Record<string, number> };
  authors_results: { run: string; n: number; mae_mgdl: number; rmse_mgdl: number }[];
}

export interface ResearchData {
  dataset: { data_category: string; provenance: string; rows: StripRow[] };
  registry: { default: string; models: { model_id: string; description: string; mard_pct: number; mae: number; coverage_90: number }[] };
  models: Record<string, LoadedModel>;
  comparison: { seed: number; n_repeats: number; results: Record<string, ComparisonEntry> } | null;
  baseline: Record<string, unknown> | null;
  audit: { code: string; severity: string; message: string; rows: number[] }[] | null;
  lighting: { results: Record<string, Record<string, { strip_dE00_mean: number; strip_dE00_p95: number; patch_loo_dE00_mean: number | null }>>; [k: string]: unknown } | null;
  oof: { y: number[]; models: Record<string, number[]> } | null;
  biofluid: Record<string, any> | null; // eslint-disable-line @typescript-eslint/no-explicit-any
  external: ExternalSummary | null;
  calibration: CalibrationPoint[];
}

export interface ComparisonEntry {
  feature_set: string; features: string[]; target: string; nested_cv: boolean;
  random_kfold: Metrics; grouped_conc: Metrics; extrap_high: Metrics; extrap_low: Metrics; seconds: number;
}
export interface Metrics {
  r2: number; mae: number; rmse: number; median_ae: number; bias: number; mard_pct: number; within_15pct_pct: number;
  r2_sd?: number; mae_sd?: number; mard_pct_sd?: number; bands?: Record<string, { n: number; mae: number; mard_pct: number }>;
}

const BASE = "/generated/";

async function j<T>(p: string, optional = false): Promise<T | null> {
  const r = await fetch(BASE + p);
  if (!r.ok) {
    if (optional) return null;
    throw new Error(`Missing ${p}. Run \`make train\` to generate research data.`);
  }
  return r.json() as Promise<T>;
}

let cache: Promise<ResearchData> | null = null;

export function loadResearchData(): Promise<ResearchData> {
  cache ??= (async () => {
    const [dataset, registry] = await Promise.all([j<ResearchData["dataset"]>("dataset_original.json"), j<ResearchData["registry"]>("registry.json")]);
    const models: Record<string, LoadedModel> = {};
    await Promise.all(registry!.models.map(async (m) => {
      const [card, portable] = await Promise.all([j<ModelCard>(`models/${m.model_id}/card.json`), j<LoadedModel["portable"]>(`models/${m.model_id}/portable.json`)]);
      models[m.model_id] = { card: card!, portable: portable! };
    }));
    const [comparison, baseline, audit, lighting, oof, biofluid, external] = await Promise.all([
      j<ResearchData["comparison"]>("model_comparison.json", true),
      j<Record<string, unknown>>("baseline_reproduction.json", true),
      j<ResearchData["audit"]>("audit_original.json", true),
      j<ResearchData["lighting"]>("lighting_simulation.json", true),
      j<ResearchData["oof"]>("oof_predictions.json", true),
      j<Record<string, unknown>>("biofluid.json", true),
      j<ExternalSummary>("external_castelblanco.json", true),
    ]);
    return {
      dataset: dataset!, registry: registry!, models, comparison, baseline, audit, lighting, oof, biofluid, external,
      calibration: dataset!.rows.map((r) => ({ lab: r.lab, conc: r.conc })),
    };
  })();
  cache.catch(() => { cache = null; });
  return cache;
}
