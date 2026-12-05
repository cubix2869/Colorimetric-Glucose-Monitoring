import { useApp } from "../App";
import { download, store } from "../engine/store";

export default function Settings() {
  const { settings, setSettings, data, refreshHistory, history } = useApp();
  const set = <K extends keyof typeof settings>(k: K, v: (typeof settings)[K]) => setSettings({ ...settings, [k]: v });
  const card = data?.models[settings.modelId]?.card;
  return (
    <div className="page fade-in">
      <div className="page-head"><div><h1>Settings</h1><p>Units, calibration, privacy and model information.</p></div></div>
      <div className="grid g2">
        <section className="panel panel-pad stack">
          <h2>Display</h2>
          <label className="field">Glucose unit
            <div className="seg" role="group" aria-label="Glucose unit">
              {(["mg/dL", "mmol/L"] as const).map((u) => <button key={u} aria-pressed={settings.unit === u} onClick={() => set("unit", u)}>{u}</button>)}
            </div>
          </label>
          <label className="field">Appearance
            <div className="seg" role="group" aria-label="Theme">
              {(["system", "light", "dark"] as const).map((t) => <button key={t} aria-pressed={settings.theme === t} onClick={() => set("theme", t)}>{t}</button>)}
            </div>
          </label>
        </section>
        <section className="panel panel-pad stack">
          <h2>Calibration profile</h2>
          <label className="field">Model
            <select value={settings.modelId} onChange={(e) => set("modelId", e.target.value)}>
              {data?.registry.models.map((m) => <option key={m.model_id} value={m.model_id}>{m.model_id} — MARD {m.mard_pct.toFixed(1)}%</option>)}
            </select>
          </label>
          <label className="field">Prediction interval
            <select value={settings.intervalLevel} onChange={(e) => set("intervalLevel", Number(e.target.value))}>
              {[0.8, 0.9, 0.95].map((l) => <option key={l} value={l}>{l * 100}%</option>)}
            </select>
          </label>
          <a className="btn btn-sm" href="/bst-calibration-card.svg" download="bst-calibration-card.svg">Download printable calibration card (SVG)</a>
          <p className="small muted">Requires the research API. Printed colours are not certified references; measure the patches before research use.</p>
        </section>
        <section className="panel panel-pad stack">
          <h2>Privacy and data</h2>
          <label className="row small" style={{ alignItems: "flex-start" }}>
            <input type="checkbox" checked={settings.serverAnalysisConsent} onChange={(e) => set("serverAnalysisConsent", e.target.checked)} />
            <span>I consent to sending strip photos to my research API for calibrated analysis. Photos are processed in memory, metadata is discarded and nothing is stored unless I save the result. No third-party services are used.</span>
          </label>
          <label className="field">Research API base URL (blank = same origin)
            <input value={settings.apiBase} placeholder="http://localhost:8000" onChange={(e) => set("apiBase", e.target.value.trim())} />
          </label>
          <div className="row">
            <button className="btn btn-sm" onClick={() => download("bst-history.json", store.exportJson())} disabled={!history.length}>Export my data</button>
            <button className="btn btn-sm btn-danger" disabled={!history.length} onClick={() => { if (window.confirm("Delete all locally stored measurements? This cannot be undone.")) { store.clear(); refreshHistory(); } }}>Delete all local data</button>
          </div>
          <p className="small muted">{history.length} measurement(s) stored in this browser.</p>
        </section>
        <section className="panel panel-pad stack">
          <h2>Model information</h2>
          {card ? (
            <dl className="kv small">
              <dt>Model</dt><dd className="mono">{card.model_id} v{card.version}</dd>
              <dt>Description</dt><dd style={{ whiteSpace: "normal" }}>{card.description}</dd>
              <dt>Sensor profile</dt><dd>{card.sensor_profile}</dd>
              <dt>Validated range</dt><dd>{card.validated_range_mgdl.join("–")} mg/dL</dd>
              <dt>MARD (grouped CV)</dt><dd>{card.validation.mard_pct.toFixed(1)} %</dd>
              <dt>MAE</dt><dd>{card.validation.mae.toFixed(0)} mg/dL</dd>
              <dt>90% coverage</dt><dd>{(card.validation.interval_coverage["0.9"] * 100).toFixed(0)} %</dd>
            </dl>
          ) : <p className="muted small">Model not loaded.</p>}
          <div className="notice small">Regulatory status: research prototype. Not cleared or licensed by Health Canada or the FDA, and no ISO 15197 / ISO 14971 / IEC 62304 compliance is claimed.</div>
        </section>
      </div>
    </div>
  );
}
