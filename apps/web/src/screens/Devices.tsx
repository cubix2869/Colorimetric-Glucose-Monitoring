import { useState, useSyncExternalStore } from "react";
import { useApp } from "../App";
import { MGDL_PER_MMOL } from "../engine/colour";
import type { SimConfig } from "../engine/simulator";
import LensTwin, { LENS_COMPONENTS, type LensComponentId } from "../ui/LensTwin";
import { Chart, Legend, ResearchOnly, SimTag, Tag } from "../ui/components";

const PARAMS: { key: keyof SimConfig; label: string; min: number; max: number; step: number; fmt?: (v: number) => string }[] = [
  { key: "lagMin", label: "Physiological lag (min)", min: 0, max: 30, step: 1 },
  { key: "partitionRatio", label: "Tear/blood ratio", min: 0.005, max: 0.06, step: 0.001, fmt: (v) => `1/${Math.round(1 / v)}` },
  { key: "sensitivityNaPerMm", label: "Sensitivity (nA/mM)", min: 5, max: 60, step: 1 },
  { key: "sensorNoiseNa", label: "Sensor noise (nA)", min: 0, max: 2, step: 0.05 },
  { key: "driftPerHour", label: "Drift (%/h)", min: 0, max: 0.05, step: 0.001, fmt: (v) => (v * 100).toFixed(1) },
  { key: "tempCoeffPerC", label: "Temperature coeff. (%/°C)", min: 0, max: 0.08, step: 0.005, fmt: (v) => (v * 100).toFixed(1) },
  { key: "dropoutProb", label: "Packet loss", min: 0, max: 0.5, step: 0.01, fmt: (v) => `${Math.round(v * 100)}%` },
  { key: "outageEveryMin", label: "Link outage every (min, 0 = off)", min: 0, max: 120, step: 5 },
  { key: "calibrationError", label: "Calibration error", min: -0.3, max: 0.3, step: 0.01, fmt: (v) => `${Math.round(v * 100)}%` },
  { key: "sampleIntervalS", label: "Sampling interval (s)", min: 10, max: 600, step: 10 },
  { key: "seed", label: "Random seed", min: 1, max: 999, step: 1 },
];

export default function Devices() {
  const { hub, settings } = useApp();
  useSyncExternalStore((cb) => hub.subscribe(cb), () => hub.version);
  const [sel, setSel] = useState("lens-sim-001");
  const [exploded, setExploded] = useState(0);
  const [isolate, setIsolate] = useState<LensComponentId | null>(null);
  const [speed, setSpeed] = useState(60);
  const slot = hub.slots.get(sel)!;
  const sim = hub.sim(sel);
  const pk = slot.buffer.packets;
  const last = pk[pk.length - 1];
  const stale = slot.buffer.isStale();
  const k = settings.unit === "mg/dL" ? 1 : 1 / MGDL_PER_MMOL;
  const fmtG = (mgdl: number) => (settings.unit === "mg/dL" ? mgdl.toFixed(mgdl < 10 ? 2 : 0) : (mgdl / MGDL_PER_MMOL).toFixed(mgdl < 10 * MGDL_PER_MMOL ? 3 : 1));
  const recent = pk.slice(-240);

  return (
    <div className="page fade-in">
      <div className="page-head">
        <div><h1>Devices</h1><p>Wearable sensor adapters. Only simulated devices exist today; no hardware connection is claimed.</p></div>
      </div>
      <div className="grid" style={{ gridTemplateColumns: "minmax(0, 300px) minmax(0, 1fr)", alignItems: "start" }}>
        <section className="panel" aria-label="Device list">
          {[...hub.slots.values()].map((s) => (
            <button key={s.adapter.info.id} className="list-row" style={{ width: "100%", background: sel === s.adapter.info.id ? "var(--surface-2)" : "transparent", border: 0, textAlign: "left", cursor: "pointer" }} onClick={() => setSel(s.adapter.info.id)}>
              <span className="dot" style={{ color: s.state === "connected" ? "var(--teal)" : s.state === "disconnected" ? "var(--ink-3)" : "var(--amber)" }} />
              <span><span style={{ display: "block", fontWeight: 550 }}>{s.adapter.info.name}</span><span className="tiny muted">{s.adapter.info.transport} · {s.state}{s.detail ? ` (${s.detail})` : ""}</span></span>
              {s.adapter.info.simulated && <SimTag />}
            </button>
          ))}
          <div className="list-row">
            <span className="dot" style={{ color: "var(--ink-3)" }} />
            <span><span style={{ display: "block", fontWeight: 550 }}>NFC / BLE hardware reader</span><span className="tiny muted">Interface defined; requires physical hardware. Web NFC is Android-Chrome only; iOS needs a native Core NFC build.</span></span>
            <Tag>not available</Tag>
          </div>
        </section>
        <div className="stack">
          <section className="panel panel-pad stack">
            <div className="spread">
              <div className="row"><h2>{slot.adapter.info.name}</h2><SimTag />{stale && <Tag kind="warn">stale telemetry</Tag>}</div>
              <div className="row">
                {slot.state === "disconnected" ? (
                  <button className="btn btn-primary btn-sm" onClick={() => slot.adapter.connect()}>Connect</button>
                ) : (
                  <>
                    {sim && (slot.state === "paused" ? <button className="btn btn-sm" onClick={() => sim.resume()}>Resume</button> : <button className="btn btn-sm" onClick={() => sim.pause()}>Pause</button>)}
                    <button className="btn btn-sm" onClick={() => slot.adapter.disconnect()}>Disconnect</button>
                  </>
                )}
                {sim && <button className="btn btn-sm btn-quiet" onClick={() => hub.resetSim(sel, {})}>Reset</button>}
              </div>
            </div>
            {sim && (
              <div className="row small">
                <span className="muted">Speed</span>
                <div className="seg" role="group" aria-label="Simulation speed">
                  {[1, 60, 300, 1200].map((s) => <button key={s} aria-pressed={speed === s} onClick={() => { setSpeed(s); sim.setSpeed(s); }}>{s === 1 ? "real time" : `${s}×`}</button>)}
                </div>
                <button className="btn btn-sm btn-quiet" onClick={() => hub.fastForward(sel, Math.round(43200 / sim.cfg.sampleIntervalS))}>Fast-forward 12 h</button>
              </div>
            )}
            <div className="pathway" aria-label="Signal pathway">
              <div className="step sim">Blood glucose<span className="tiny muted"> (simulated truth)</span><b>{last ? fmtG(last.truth.bloodMgdl) : "—"}</b></div>
              <div className="step sim">{slot.adapter.info.sensorType === "sweat_patch_glucose" ? "Sweat" : "Tear"} glucose<span className="tiny muted"> after lag</span><b>{last ? fmtG(last.truth.sampleMmol * MGDL_PER_MMOL) : "—"}</b></div>
              <div className="step sim">Sensor current<b>{last ? `${last.rawSignalNa.toFixed(2)} nA` : "—"}</b></div>
              <div className="step sim">ADC / quality<b>{last ? `${last.adcCounts} · ${(last.signalQuality * 100).toFixed(0)}%` : "—"}</b></div>
              <div className="step sim">Inferred sample<b>{last ? fmtG(last.sampleGlucoseMmol * MGDL_PER_MMOL) : "—"}</b></div>
              <div className="step sim" style={{ borderColor: "var(--amber)" }}>Research blood est.<b>{last ? fmtG(last.researchBloodEstimateMgdl) : "—"}</b></div>
            </div>
            <div className="row tiny muted">
              <span>{pk.length} packets</span><span>· gaps {slot.buffer.gaps}</span><span>· duplicates rejected {slot.buffer.duplicates}</span><span>· invalid {slot.buffer.invalid}</span>{slot.buffer.resets > 0 && <span>· device restarts {slot.buffer.resets}</span>}
              {last && <span>· temp {last.temperatureC.toFixed(1)} °C · cal {last.calibrationVersion}</span>}
            </div>
            {recent.length > 1 && (
              <>
                <Chart height={220} series={[
                  { name: "Inferred sample glucose", color: "var(--sim)", points: recent.map((p) => [p.timestampS / 3600, p.sampleGlucoseMmol * MGDL_PER_MMOL * k]),
                    band: recent.map((p) => [p.timestampS / 3600, (p.sampleGlucoseMmol - 1.96 * p.sampleGlucoseUncertaintyMmol) * MGDL_PER_MMOL * k, (p.sampleGlucoseMmol + 1.96 * p.sampleGlucoseUncertaintyMmol) * MGDL_PER_MMOL * k]) },
                  { name: "True sample (ground truth)", color: "var(--ink-3)", dash: "3 3", points: recent.map((p) => [p.timestampS / 3600, p.truth.sampleMmol * MGDL_PER_MMOL * k]) },
                ]} xLabel="Simulated time (h)" yLabel={`Biofluid glucose (${settings.unit})`} />
                <Legend items={[{ name: "Inferred sample glucose ± 95% (simulated)", color: "var(--sim)" }, { name: "Simulator ground truth", color: "var(--ink-3)" }]} />
              </>
            )}
            <ResearchOnly>All values on this screen are simulated. The research blood estimate uses an assumed individual calibration factor and exists to study error propagation.</ResearchOnly>
          </section>
          {sim && (
            <section className="panel panel-pad stack">
              <h2>Simulation parameters</h2>
              <div className="grid g3">
                {PARAMS.map((p) => {
                  const v = sim.cfg[p.key] as number;
                  return (
                    <label key={p.key} className="field">{p.label}: <span className="mono">{p.fmt ? p.fmt(v) : v}</span>
                      <input type="range" min={p.min} max={p.max} step={p.step} value={v} onChange={(e) => hub.resetSim(sel, { [p.key]: Number(e.target.value) } as Partial<SimConfig>)} />
                    </label>
                  );
                })}
              </div>
              <p className="tiny muted">Changing a parameter restarts the stream from the same seed so runs are reproducible.</p>
            </section>
          )}
          {slot.adapter.info.sensorType === "contact_lens_tear_glucose" && (
            <section className="panel panel-pad stack">
              <div className="spread"><h2>Contact lens digital twin</h2><Tag kind="info">Concept</Tag></div>
              <LensTwin exploded={exploded} isolate={isolate} signal={last ? Math.min(1, last.rawSignalNa / 3) : 0} />
              <label className="field">Exploded view
                <input type="range" min={0} max={1} step={0.01} value={exploded} onChange={(e) => setExploded(Number(e.target.value))} />
              </label>
              <div className="row">
                <button className="btn btn-sm" aria-pressed={isolate === null} onClick={() => setIsolate(null)}>All components</button>
                {LENS_COMPONENTS.map((c) => (
                  <button key={c.id} className="btn btn-sm" aria-pressed={isolate === c.id} style={isolate === c.id ? { borderColor: "var(--teal)" } : undefined} onClick={() => setIsolate(c.id)} title={c.note}>
                    <span className="swatch" style={{ background: `#${c.color.toString(16).padStart(6, "0")}`, width: 10, height: 10 }} />{c.name}
                  </button>
                ))}
              </div>
              {isolate && <p className="small">{LENS_COMPONENTS.find((c) => c.id === isolate)?.note}</p>}
              <p className="tiny muted">The sensing electrode glows with the simulated sensor current. Physical lens development requires ophthalmic and biosensor specialists, laboratory facilities, ethics approval and safety validation. Never place experimental chemicals, electronics or modified lenses on an eye.</p>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
