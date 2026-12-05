import { readFileSync, existsSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { predictLog, predict, type LoadedModel } from "./model";

const GEN = new URL("../../public/generated/", import.meta.url);
const have = existsSync(new URL("parity.json", GEN));
const load = (p: string) => JSON.parse(readFileSync(new URL(p, GEN), "utf8"));

describe.skipIf(!have)("model parity with Python", () => {
  const parity = have ? load("parity.json") : null;
  for (const id of ["gox-v1-gp", "gox-v1-gp-trend", "gox-v1-extratrees", "gox-v1-rf-original"]) {
    it(`${id} matches Python predictions`, () => {
      const m: LoadedModel = { card: load(`models/${id}/card.json`), portable: load(`models/${id}/portable.json`) };
      const ref = parity.models[id];
      parity.probes.forEach((lab: [number, number, number], i: number) => {
        const r = predictLog(m, lab);
        expect(r.mu).toBeCloseTo(ref.mu[i], 6);
        if (ref.sd) expect(r.sd!).toBeCloseTo(ref.sd[i], 6);
      });
    });
  }
  it("refuses an off-path colour", () => {
    const m: LoadedModel = { card: load("models/gox-v1-gp/card.json"), portable: load("models/gox-v1-gp/portable.json") };
    const ds = load("dataset_original.json").rows.map((r: { lab: number[]; conc: number }) => ({ lab: r.lab, conc: r.conc }));
    expect(predict(m, ds, [70, 40, 20]).status).toBe("not_quantifiable");
    const ok = predict(m, ds, [57.29, -19.99, 28.82]);
    expect(ok.status).toBe("quantified");
    expect(ok.isBloodGlucose).toBe(false);
  });
  it("warns about under-covered low band like Python", () => {
    const m: LoadedModel = { card: load("models/gox-v1-gp/card.json"), portable: load("models/gox-v1-gp/portable.json") };
    const ds = load("dataset_original.json").rows.map((r: { lab: number[]; conc: number }) => ({ lab: r.lab, conc: r.conc }));
    const p = predict(m, ds, [64.6, -7.7, 36.1]);
    const cov = m.card.validation.interval_coverage_by_band?.["0.9"]?.["0-250"];
    if (cov !== undefined && cov < 0.85) expect(p.warnings.some((w) => w.includes("0-250 mg/dL band"))).toBe(true);
  });
});
