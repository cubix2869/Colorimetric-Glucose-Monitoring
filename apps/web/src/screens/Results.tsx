import { Fragment, useState } from "react";
import { useApp } from "../App";
import { formatGlucose, rgbToHex } from "../engine/colour";
import { store } from "../engine/store";
import { IntervalBar, StatusTag, Swatch, Tag } from "../ui/components";

export default function Results() {
  const { pending, pendingCrop, settings, data, go, refreshHistory, setPending } = useApp();
  const [saved, setSaved] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);
  if (!pending) {
    return (
      <div className="page"><div className="panel empty">No result yet. <button className="btn" onClick={() => go("scan")}>Scan a strip</button></div></div>
    );
  }
  const p = pending.prediction;
  const card = data?.models[p.modelId]?.card;
  const range = (card?.validated_range_mgdl ?? [62.5, 3500]) as [number, number];
  const u = settings.unit;
  const nearest = (p.domain?.nearest ?? []).slice(0, 5).map((n) => ({ ...n, row: data?.dataset.rows[n.index] }));
  const iv = p.intervalMgdl && p.intervalMgdl[0] !== null && p.intervalMgdl[1] !== null ? p.intervalMgdl as [number, number] : null;
  const calibrated = pending.analysis === "server-calibrated";
  return (
    <div className="page narrow fade-in">
      <div className="page-head">
        <div><h1>Your result</h1><p>{new Date(pending.createdAt).toLocaleString()}</p></div>
      </div>
      <section className="panel panel-pad stack result-card" aria-labelledby="h-est">
        <div className="spread"><h2 id="h-est">Glucose in the test liquid</h2><StatusTag p={p} /></div>
        {p.estimateMgdl !== null ? (
          <div data-testid="estimate"><span className="readout">{formatGlucose(p.estimateMgdl, u)}</span><span className="readout-unit">{u}</span></div>
        ) : (
          <div className="readout" style={{ fontSize: 34 }} data-testid="estimate">No number</div>
        )}
        {iv && <p className="lead">Most likely between <strong>{formatGlucose(iv[0], u)}</strong> and <strong>{formatGlucose(iv[1], u)} {u}</strong>.</p>}
        {p.reason && <p className="lead" style={{ color: "var(--red)" }}>{p.reason}</p>}
        <IntervalBar p={p} range={range} unit={u} />
        <div className="notice"><strong>This is not your blood sugar.</strong><span>It is the glucose in the liquid you put on the strip.</span></div>
        {!calibrated && p.estimateMgdl !== null && <p className="small muted">For a more exact reading, photograph the strip next to the printed colour card and use "Read with colour card".</p>}
        <div className="row">
          <button className="btn btn-primary" disabled={saved} onClick={() => { const ok = store.add(pending); setSaveFailed(!ok); if (ok) { refreshHistory(); setSaved(true); } }}>{saved ? "Saved" : "Save result"}</button>
          <button className="btn" onClick={() => { setPending(null); go("scan"); }}>Scan another strip</button>
          {saved && <button className="btn btn-quiet" onClick={() => go("history")}>See my results</button>}
        </div>
        {saveFailed && <p className="notice notice-warn" role="alert">This browser would not save the result. Private browsing or a full storage can cause this.</p>}
      </section>
      <details className="details panel panel-pad" style={{ marginTop: 16 }}>
        <summary>Technical details</summary>
        <div className="grid g2" style={{ marginTop: 14 }}>
          <div className="stack">
            {(p.warnings ?? []).map((w) => <div key={w} className="notice notice-warn small">{w}</div>)}
            {(p.domain?.reasons ?? []).map((w) => <div key={w} className="notice small">{w}</div>)}
            <dl className="kv small">
              <dt>Sensor profile</dt><dd>{pending.sensorProfile}</dd>
              <dt>Model</dt><dd className="mono">{p.modelId} v{p.modelVersion}</dd>
              <dt>Tested range</dt><dd>{formatGlucose(range[0], u)}–{formatGlucose(range[1], u)} {u}</dd>
              <dt>Interval</dt><dd>{Number.isFinite(p.level) ? `${Math.round(p.level * 100)}% prediction interval` : "not recorded"}</dd>
              <dt>Calibration</dt><dd>{calibrated ? <Tag kind="ok">Reference card</Tag> : <Tag kind="warn">None (camera sRGB)</Tag>}</dd>
              <dt>Reaction time</dt><dd>{pending.reactionSeconds !== null ? `${pending.reactionSeconds} s` : "not recorded"}</dd>
              <dt>Applicability</dt><dd>{p.domain ? `${p.domain.status.replace(/_/g, " ")} (nearest strip ΔE00 ${p.domain.nearestDE.toFixed(2)})` : "not recorded"}</dd>
              <dt>Source</dt><dd>{pending.source}</dd>
            </dl>
          </div>
          <div className="stack">
            <div className="row" style={{ alignItems: "flex-start", gap: 16 }}>
              {pendingCrop ? <img src={pendingCrop} alt="Analysed pad region; dashed box marks the area used for colour" style={{ width: 150, borderRadius: 6, border: "1px solid var(--line)", imageRendering: "pixelated" }} /> : <Swatch rgb={pending.rgb} size="lg" />}
              <dl className="kv small">
                <dt>RGB</dt><dd>{pending.rgb.map((v) => Math.round(v)).join(", ")}</dd>
                <dt>HEX</dt><dd className="mono">{rgbToHex(pending.rgb)}</dd>
                <dt>L*a*b*</dt><dd>{p.lab.map((v) => v.toFixed(2)).join(", ")}</dd>
                <dt>Chroma / hue</dt><dd>{p.lch ? `${p.lch[1].toFixed(2)} / ${p.lch[2].toFixed(1)}°` : "not recorded"}</dd>
              </dl>
            </div>
            <dl className="kv small">
              {Object.entries(pending.quality ?? {}).map(([k, v]) => <Fragment key={k}><dt>{k.replace(/_/g, " ")}</dt><dd>{Array.isArray(v) ? (v as unknown[]).join(", ") || "none" : String(v)}</dd></Fragment>)}
            </dl>
            <div className="table-wrap" tabIndex={0}>
              <table className="data">
                <caption className="sr-only">Most similar calibration strips</caption>
                <thead><tr><th>Similar strip</th><th className="num">mg/dL</th><th className="num">ΔE00</th><th>Row</th></tr></thead>
                <tbody>
                  {nearest.map((n) => n.row && (
                    <tr key={n.index}><td><Swatch rgb={n.row.rgb} /></td><td className="num">{n.row.conc}</td><td className="num">{n.dE.toFixed(2)}</td><td className="muted">{n.row.id}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </details>
    </div>
  );
}
