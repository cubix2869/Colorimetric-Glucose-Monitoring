// Browser port of backend/telemetry/simulator.py (same signal model; separate PRNG, so streams
// are reproducible per seed within each implementation, not bit-identical across them).
// SIMULATED DATA ONLY: every packet has simulated=true.

export const TELEMETRY_SCHEMA = "bst-telemetry-1.0";

export interface SimConfig {
  deviceId: string;
  sensorType: "contact_lens_tear_glucose" | "sweat_patch_glucose";
  seed: number;
  sampleIntervalS: number;
  baselineBloodMgdl: number;
  mealAmplitudeMgdl: number;
  partitionRatio: number;
  lagMin: number;
  sensitivityNaPerMm: number;
  sensorNoiseNa: number;
  driftPerHour: number;
  temperatureC: number;
  tempCoeffPerC: number;
  dropoutProb: number;
  outageEveryMin: number;
  outageDurationMin: number;
  calibrationError: number;
  calibrationVersion: string;
}

export const DEFAULT_LENS: SimConfig = {
  deviceId: "lens-sim-001",
  sensorType: "contact_lens_tear_glucose",
  seed: 42,
  sampleIntervalS: 60,
  baselineBloodMgdl: 95,
  mealAmplitudeMgdl: 45,
  partitionRatio: 1 / 50,
  lagMin: 10,
  sensitivityNaPerMm: 25,
  sensorNoiseNa: 0.25,
  driftPerHour: 0.004,
  temperatureC: 34.5,
  tempCoeffPerC: 0.03,
  dropoutProb: 0.03,
  outageEveryMin: 0,
  outageDurationMin: 3,
  calibrationError: 0,
  calibrationVersion: "cal-sim-1",
};

export interface Packet {
  schema: string;
  deviceId: string;
  sensorType: string;
  seq: number;
  timestampS: number;
  unit: "mmol/L";
  rawSignalNa: number;
  adcCounts: number;
  calibrationVersion: string;
  signalQuality: number;
  temperatureC: number;
  sampleGlucoseMmol: number;
  sampleGlucoseUncertaintyMmol: number;
  simulated: true;
  provenance: "simulator";
  truth: { bloodMgdl: number; sampleMmol: number; tearRawMmol: number };
  researchBloodEstimateMgdl: number;
}

/** mulberry32 PRNG */
export function rng(seed: number) {
  let a = seed >>> 0;
  const next = () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const gauss = () => {
    const u = Math.max(1e-12, next()), v = next();
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
  };
  return { next, gauss };
}

export class LensSimulator {
  t = 0;
  seq = 0;
  private r;
  private meals: [number, number][] = [];
  private smoothed: number | null = null;
  constructor(public cfg: SimConfig) {
    if (cfg.sampleIntervalS < 1 || cfg.sampleIntervalS > 3600) throw new Error("sampleIntervalS must be 1..3600");
    if (cfg.dropoutProb < 0 || cfg.dropoutProb >= 1) throw new Error("dropoutProb must be in [0,1)");
    this.r = rng(cfg.seed);
    const m = rng(cfg.seed + 1);
    for (let day = 0; day < 30; day++) for (const h of [7.5, 12.5, 18.5]) {
      this.meals.push([day * 86400 + h * 3600 + m.gauss() * 900, cfg.mealAmplitudeMgdl * (0.7 + 0.6 * m.next())]);
    }
    // Start the simulated clock at 06:00 so a morning meal response appears quickly.
    this.t = 6 * 3600;
  }
  bloodAt(t: number): number {
    let bg = this.cfg.baselineBloodMgdl + 6 * Math.sin((2 * Math.PI * t) / 86400);
    for (const [t0, a] of this.meals) {
      const dt = (t - t0) / 60;
      if (dt > 0 && dt < 400) bg += a * (dt / 45) * Math.exp(1 - dt / 45);
    }
    return bg;
  }
  private inOutage(t: number) {
    const c = this.cfg;
    if (c.outageEveryMin <= 0) return false;
    return t % (c.outageEveryMin * 60) < c.outageDurationMin * 60;
  }
  step(): Packet | null {
    const c = this.cfg;
    this.t += c.sampleIntervalS;
    const t = this.t;
    const blood = this.bloodAt(t);
    const bloodLag = this.bloodAt(Math.max(0, t - c.lagMin * 60));
    const sampleMmol = (bloodLag * c.partitionRatio) / 18.0156;
    const elapsedH = (t - 6 * 3600) / 3600;
    const temp = c.temperatureC + 0.6 * Math.sin((2 * Math.PI * t) / 5400) + this.r.gauss() * 0.05;
    const sens = c.sensitivityNaPerMm * (1 + c.tempCoeffPerC * (temp - 35)) * Math.max(0, 1 - c.driftPerHour * elapsedH);
    const current = sens * sampleMmol + this.r.gauss() * c.sensorNoiseNa;
    const adc = Math.max(0, Math.min(4095, Math.round((current / 20) * 4095)));
    this.seq++;
    if (this.inOutage(t) || this.r.next() < c.dropoutProb) return null;
    const sensCal = c.sensitivityNaPerMm * (1 + c.calibrationError) * (1 + c.tempCoeffPerC * (temp - 35));
    const currentQ = (adc / 4095) * 20;
    const est = Math.max(0, currentQ / sensCal);
    this.smoothed = this.smoothed === null ? est : 0.7 * this.smoothed + 0.3 * est;
    const unc = Math.hypot(c.sensorNoiseNa / sensCal, Math.abs(c.calibrationError) * est + 0.02);
    const quality = Math.max(0, Math.min(1, 1 - c.sensorNoiseNa / Math.max(currentQ, 1e-3) - c.driftPerHour * elapsedH));
    return {
      schema: TELEMETRY_SCHEMA, deviceId: c.deviceId, sensorType: c.sensorType, seq: this.seq, timestampS: t,
      unit: "mmol/L", rawSignalNa: currentQ, adcCounts: adc, calibrationVersion: c.calibrationVersion,
      signalQuality: quality, temperatureC: temp, sampleGlucoseMmol: this.smoothed,
      sampleGlucoseUncertaintyMmol: unc, simulated: true, provenance: "simulator",
      truth: { bloodMgdl: blood, sampleMmol, tearRawMmol: est },
      researchBloodEstimateMgdl: this.smoothed * 18.0156 / c.partitionRatio,
    };
  }
}
