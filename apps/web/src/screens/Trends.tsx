import { useMemo, useState, useSyncExternalStore } from "react";
import { useApp } from "../App";
import { MGDL_PER_MMOL } from "../engine/colour";
import { download } from "../engine/store";
import { Chart, Legend, ResearchOnly, SimTag, type Series } from "../ui/components";

const SCALES = { "6h": 6 * 3600, "24h": 86400, "7d": 7 * 86400, all: Infinity } as const;

export default function Trends() {
  const { history, hub, settings } = useApp();
  useSyncExternalStore((cb) => hub.subscribe(cb), () => hub.version);
  const [scale, setScale] = useState<keyof typeof SCALES>("24h");
  const [showResearchBlood, setShowResearchBlood] = useState(false);
  const [showTruth, setShowTruth] = useState(true);
  const lens = hub.slots.get("lens-sim-001")!;
  const patch = hub.slots.get("patch-sim-001")!;
  const unitK = settings.unit === "mg/dL" ? 1 : 1 / MGDL_PER_MMOL;

  const exp = useMemo(() => {
    const now = Date.now() / 1000;
    return history
      .filter((m) => m.prediction.estimateMgdl !== null && now - m.createdAt / 1000 <= SCALES[scale])
      .map((m) => [m.createdAt / 3.6e6, m.prediction.estimateMgdl! * unitK] as [number, number])
      .sort((a, b) => a[0] - b[0]);
  }, [history, scale, unitK]);

  const simSeries = (slot: typeof lens, name: string, color: string): Series[] => {
    const pk = slot.buffer.packets;
    if (!pk.length) return [];
    const tEnd = pk[pk.length - 1].timestampS;
    const sel = pk.filter((p) => tEnd - p.timestampS <= SCALES[scale]);
    const k = MGDL_PER_MMOL * unitK;
    const s: Series[] = [{
      name: `${name} sample glucose (simulated)`, color, points: sel.map((p) => [p.timestampS / 3600, p.sampleGlucoseMmol * k]),
      band: sel.map((p) => [p.timestampS / 3600, (p.sampleGlucoseMmol - 1.96 * p.sampleGlucoseUncertaintyMmol) * k, (p.sampleGlucoseMmol + 1.96 * p.sampleGlucoseUncertaintyMmol) * k]),
    }];
    if (showTruth) s.push({ name: `${name} true sample (simulator ground truth)`, color, dash: "3 3", points: sel.map((p) => [p.timestampS / 3600, p.truth.sampleMmol * k]) });
    return s;
  };
  const sim = [...simSeries(lens, "Lens", "var(--sim)"), ...simSeries(patch, "Patch", "var(--blue)")];
  const research: Series[] = showResearchBlood && lens.buffer.packets.length ? [
    { name: "Research-only blood estimate (simulated)", color: "var(--amber)", points: lens.buffer.packets.map((p) => [p.timestampS / 3600, p.researchBloodEstimateMgdl * unitK]) },
    { name: "Simulated true blood glucose", color: "var(--ink-3)", dash: "2 4", points: lens.buffer.packets.map((p) => [p.timestampS / 3600, p.truth.bloodMgdl * unitK]) },
  ] : [];

  const exportCsv = () => {
    const rows = ["source,device,t_s,sample_mmol,uncertainty_mmol,truth_sample_mmol,simulated"];
    for (const slot of [lens, patch]) for (const p of slot.buffer.packets) rows.push(["simulator", p.deviceId, p.timestampS, p.sampleGlucoseMmol.toFixed(4), p.sampleGlucoseUncertaintyMmol.toFixed(4), p.truth.sampleMmol.toFixed(4), "true"].join(","));
    download("bst-simulated-telemetry.csv", rows.join("\n"), "text/csv");
  };

  return (
    <div className="page fade-in">
      <div className="page-head">
        <div><h1>Trends</h1><p>Experimental strip measurements and simulated wearable telemetry, kept on separate axes and visibly labelled.</p></div>
        <div className="seg" role="group" aria-label="Timescale">
          {(Object.keys(SCALES) as (keyof typeof SCALES)[]).map((s) => <button key={s} aria-pressed={scale === s} onClick={() => setScale(s)}>{s}</button>)}
        </div>
      </div>
      <div className="stack">
        <section className="panel">
          <div className="panel-head"><h2>Experimental strip measurements</h2><span className="tiny muted">sample concentration, {settings.unit}</span></div>
          <div className="panel-pad">
            {exp.length < 1 ? <div className="empty">No saved measurements in this timescale.</div> : (
              <Chart series={[{ name: "Strip sample glucose", color: "var(--teal)", points: exp, kind: exp.length > 1 ? "line" : "scatter" }, { name: "points", color: "var(--teal)", points: exp, kind: "scatter" }]}
                xLabel="Time (hours, local)" yLabel={`Sample glucose (${settings.unit})`} xFormat={(v) => new Date(v * 3.6e6).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} />
            )}
          </div>
        </section>
        <section className="panel">
          <div className="panel-head"><div className="row"><h2>Simulated wearable telemetry</h2><SimTag /></div>
            <div className="row">
              <label className="row small"><input type="checkbox" checked={showTruth} onChange={(e) => setShowTruth(e.target.checked)} />Ground truth</label>
              <button className="btn btn-sm" onClick={exportCsv} disabled={!lens.buffer.packets.length && !patch.buffer.packets.length}>Export CSV</button>
            </div>
          </div>
          <div className="panel-pad stack">
            {sim.length === 0 ? <div className="empty">No simulated telemetry yet. Connect a simulated lens or patch on the Devices screen.</div> : (
              <>
                <Chart series={sim} xLabel="Simulated time (h)" yLabel={`Biofluid glucose (${settings.unit})`} />
                <Legend items={sim.map((s) => ({ name: s.name, color: s.color }))} />
              </>
            )}
          </div>
        </section>
        <section className="panel">
          <div className="panel-head"><h2>Research-only blood estimate</h2><label className="row small"><input type="checkbox" checked={showResearchBlood} onChange={(e) => setShowResearchBlood(e.target.checked)} />Show (simulation)</label></div>
          <div className="panel-pad stack">
            <ResearchOnly>Simulated demonstration of Stage B (biofluid → blood) with an assumed individual calibration factor. Never computed from real scans.</ResearchOnly>
            {research.length > 0 && <><Chart series={research} xLabel="Simulated time (h)" yLabel={`Blood glucose (${settings.unit}, simulated)`} /><Legend items={research} /></>}
          </div>
        </section>
      </div>
    </div>
  );
}
