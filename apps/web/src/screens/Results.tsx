import { useState } from "react";
import { useApp } from "../App";
import { formatGlucose, rgbToHex } from "../engine/colour";
import { store } from "../engine/store";
import { IntervalBar, StatusTag, Swatch, Tag } from "../ui/components";

export default function Results() {
  const { pending, pendingCrop, settings, data, go, refreshHistory, setPending } = useApp();
  const [saved, setSaved] = useState(false);
  if (!pending) {
    return (
      <div className="page"><div className="panel empty">No result to show. <button className="btn btn-sm" onClick={() => go("scan")}>Start a scan</button></div></div>
    );
  }
  const p = pending.prediction;
  const card = data?.models[p.modelId]?.card;
  const range = (card?.validated_range_mgdl ?? [62.5, 3500]) as [number, number];
  const u = settings.unit;
  const nearest = p.domain.nearest.slice(0, 5).map((n) => ({ ...n, row: data?.dataset.rows[n.index] }));
  return (
    <div className="page fade-in">
      <div className="page-head">
        <div><h1>Result</h1><p>{new Date(pending.createdAt).toLocaleString()} · {pending.source} · {pending.analysis === "server-calibrated" ? "reference-card calibrated" : "on-device, uncalibrated"}</p></div>
        <div className="row">
          <button className="btn" onClick={() => { setPending(null); go("scan"); }}>Discard</button>
          <button className="btn btn-primary" disabled={saved} onClick={() => { store.add(pending); refreshHistory(); setSaved(true); }}>{saved ? "Saved" : "Save to history"}</button>
        </div>
      </div>
      <div className="grid g2">
        <section className="panel panel-pad stack" aria-labelledby="h-est">
          <div className="spread"><h3 id="h-est">Sample glucose concentration</h3><StatusTag p={p} /></div>
          {p.estimateMgdl !== null ? (
            <div data-testid="estimate"><span className="readout">{formatGlucose(p.estimateMgdl, u)}</span><span className="readout-unit">{u}</span></div>
          ) : (
            <div className="readout" style={{ fontSize: 30 }} data-testid="estimate">Not quantified</div>
          )}
          {p.intervalMgdl && p.intervalMgdl[0] !== null && p.intervalMgdl[1] !== null && (
            <p className="small">{Math.round(p.level * 100)}% prediction interval: <strong>{formatGlucose(p.intervalMgdl[0], u)}–{formatGlucose(p.intervalMgdl[1], u)} {u}</strong></p>
          )}
          {p.reason && <p className="small" style={{ color: "var(--red)" }}>{p.reason}</p>}
          <IntervalBar p={p} range={range} unit={u} />
          <div className="notice small">This is the glucose concentration of the liquid applied to the strip, under the original calibration conditions. It is not a blood glucose value.</div>
          {p.warnings.map((w) => <div key={w} className="notice notice-warn small">{w}</div>)}
          {p.domain.reasons.map((w) => <div key={w} className="notice small">{w}</div>)}
          <dl className="kv small">
            <dt>Sensor profile</dt><dd>{pending.sensorProfile}</dd>
            <dt>Model</dt><dd className="mono">{p.modelId} v{p.modelVersion}</dd>
            <dt>Validated range</dt><dd>{formatGlucose(range[0], u)}–{formatGlucose(range[1], u)} {u}</dd>
            <dt>Calibration</dt><dd>{pending.analysis === "server-calibrated" ? <Tag kind="ok">Reference card</Tag> : <Tag kind="warn">None (camera sRGB)</Tag>}</dd>
            <dt>Reaction time</dt><dd>{pending.reactionSeconds !== null ? `${pending.reactionSeconds} s` : "not recorded"}</dd>
            <dt>Applicability</dt><dd>{p.domain.status.replace(/_/g, " ")} (nearest strip ΔE00 {p.domain.nearestDE.toFixed(2)})</dd>
          </dl>
        </section>
        <section className="panel panel-pad stack" aria-labelledby="h-region">
          <h3 id="h-region">Analysed region</h3>
          <div className="row" style={{ alignItems: "flex-start", gap: 16 }}>
            {pendingCrop ? <img src={pendingCrop} alt="Analysed pad region; dashed box marks the eroded area used for colour" style={{ width: 180, borderRadius: 8, border: "1px solid var(--line)", imageRendering: "pixelated" }} /> : <Swatch rgb={pending.rgb} size="lg" />}
            <dl className="kv small">
              <dt>RGB</dt><dd>{pending.rgb.map((v) => Math.round(v)).join(", ")}</dd>
              <dt>HEX</dt><dd className="mono">{rgbToHex(pending.rgb)}</dd>
              <dt>L*a*b*</dt><dd>{p.lab.map((v) => v.toFixed(2)).join(", ")}</dd>
              <dt>Chroma</dt><dd>{p.lch[1].toFixed(2)}</dd>
              <dt>Hue angle</dt><dd>{p.lch[2].toFixed(1)}°</dd>
            </dl>
          </div>
          <h3>Capture quality</h3>
          <dl className="kv small">
            {Object.entries(pending.quality).map(([k, v]) => <><dt key={k + "k"}>{k.replace(/_/g, " ")}</dt><dd key={k + "v"}>{Array.isArray(v) ? (v as unknown[]).join(", ") || "none" : String(v)}</dd></>)}
          </dl>
          <h3>Nearest calibration strips</h3>
          <div className="table-wrap" tabIndex={0}>
            <table className="data">
              <thead><tr><th></th><th className="num">mg/dL</th><th className="num">ΔE00</th><th>Row</th></tr></thead>
              <tbody>
                {nearest.map((n) => n.row && (
                  <tr key={n.index}><td><Swatch rgb={n.row.rgb} /></td><td className="num">{n.row.conc}</td><td className="num">{n.dE.toFixed(2)}</td><td className="muted">{n.row.id}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
