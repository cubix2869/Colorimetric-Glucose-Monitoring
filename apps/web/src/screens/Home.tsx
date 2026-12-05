import { useSyncExternalStore } from "react";
import { useApp } from "../App";
import { formatGlucose } from "../engine/colour";
import { ErrorState, Metric, SimTag, StatusTag, Swatch, Tag } from "../ui/components";

export default function Home() {
  const { go, history, data, dataError, settings, hub } = useApp();
  useSyncExternalStore((cb) => hub.subscribe(cb), () => hub.version);
  const recent = history.slice(0, 4);
  const model = data?.models[settings.modelId] ?? (data ? Object.values(data.models)[0] : undefined);
  const v = model?.card.validation;
  return (
    <div className="page fade-in">
      <div className="page-head">
        <div>
          <h1>Overview</h1>
          <p>Colorimetric glucose research instrument — test-solution concentration, research models and simulated wearables.</p>
        </div>
        <button className="btn btn-primary" onClick={() => go("scan")}>New scan</button>
      </div>
      <div className="notice notice-warn" role="note"><strong>Research prototype.</strong><span>Not a medical device. Measures glucose in test solutions, not blood glucose. No diagnosis or treatment guidance.</span></div>
      {dataError ? <ErrorState error={dataError} /> : null}
      <div className="grid g3">
        <section className="panel panel-pad stack" aria-labelledby="h-model">
          <div className="spread"><h3 id="h-model">Active calibration model</h3>{model && <Tag kind="info">v{model.card.version}</Tag>}</div>
          {model && v ? (
            <>
              <div className="mono small">{model.card.model_id}</div>
              <div className="grid g2">
                <Metric label="Mean abs. relative error" value={v.mard_pct.toFixed(1)} unit="%" />
                <Metric label="90% interval coverage" value={(100 * v.interval_coverage["0.9"]).toFixed(0)} unit="%" />
              </div>
              <p className="small muted">
                Grouped cross-validation on {String((model.card.training_data as { n: number }).n)} strips,
                {" "}{model.card.validated_range_mgdl[0]}–{model.card.validated_range_mgdl[1]} mg/dL aqueous dextrose. One strip lot, one camera.
              </p>
            </>
          ) : <p className="muted small">Model not loaded.</p>}
        </section>
        <section className="panel panel-pad stack" aria-labelledby="h-sens">
          <h3 id="h-sens">Sensors</h3>
          {[...hub.slots.values()].map((s) => (
            <div key={s.adapter.info.id} className="spread small" style={{ flexWrap: "nowrap", gap: 8 }}>
              <span style={{ minWidth: 0 }}>{s.adapter.info.name}</span>
              <span className="row" style={{ flexWrap: "nowrap", flexShrink: 0, gap: 4 }}>
                {s.adapter.info.simulated && <SimTag />}
                <Tag kind={s.state === "connected" ? "ok" : s.state === "disconnected" ? "" : "warn"}>{s.state}</Tag>
              </span>
            </div>
          ))}
          <p className="small muted">No physical wearable hardware is connected. NFC and BLE adapters are specified but not implemented.</p>
          <button className="btn btn-sm" onClick={() => go("devices")}>Open devices</button>
        </section>
        <section className="panel panel-pad stack" aria-labelledby="h-scope">
          <h3 id="h-scope">Scope of this prototype</h3>
          <ul className="small" style={{ margin: 0, paddingLeft: 18, color: "var(--ink-2)" }}>
            <li>Measures glucose in a prepared test solution on the original GOx strip type.</li>
            <li>Validated 62.5–3,500 mg/dL. Tear and sweat glucose (~1–10 mg/dL) are below this range.</li>
            <li>Blood-glucose conversion is available only as research analysis and simulation.</li>
            <li>No diagnosis, alerts, or treatment guidance.</li>
          </ul>
        </section>
      </div>
      <section className="panel" style={{ marginTop: 16 }} aria-labelledby="h-recent">
        <div className="panel-head"><h2 id="h-recent">Recent experimental scans</h2><button className="btn btn-sm btn-quiet" onClick={() => go("history")}>All history</button></div>
        {recent.length === 0 ? (
          <div className="empty">No scans yet. Photograph a reacted strip or try the colour laboratory in the Research Lab.</div>
        ) : recent.map((m) => (
          <div key={m.id} className="list-row">
            <Swatch rgb={m.rgb} />
            <div>
              <div className="row"><strong>{m.prediction.estimateMgdl !== null ? `${formatGlucose(m.prediction.estimateMgdl, settings.unit)} ${settings.unit}` : "—"}</strong><StatusTag p={m.prediction} /></div>
              <div className="tiny muted">{new Date(m.createdAt).toLocaleString()} · {m.prediction.modelId} · {m.analysis === "server-calibrated" ? "card-calibrated" : "uncalibrated"}</div>
            </div>
            <span className="tiny muted">sample</span>
          </div>
        ))}
      </section>
    </div>
  );
}
