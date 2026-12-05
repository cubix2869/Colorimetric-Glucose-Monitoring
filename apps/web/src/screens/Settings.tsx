import { useApp } from "../App";
import { download, store } from "../engine/store";
import { apiBaseOf, validApiBase } from "../engine/store";

export default function Settings() {
  const { settings, setSettings, data, refreshHistory, history } = useApp();
  const set = <K extends keyof typeof settings>(k: K, v: (typeof settings)[K]) => setSettings({ ...settings, [k]: v });
  const card = data?.models[settings.modelId]?.card;
  return (
    <div className="page fade-in">
      <div className="page-head"><div><h1>Settings</h1><p>Text size, units and privacy.</p></div></div>
      <div className="grid g2">
        <section className="panel panel-pad stack">
          <h2>Display</h2>
          <div className="field"><span id="lbl-text">Text size</span>
            <div className="seg" role="group" aria-labelledby="lbl-text">
              {([["normal", "Normal"], ["large", "Large"]] as const).map(([k, l]) => <button key={k} aria-pressed={(settings.textSize ?? "normal") === k} onClick={() => set("textSize", k)}>{l}</button>)}
            </div>
          </div>
          <div className="field"><span id="lbl-unit">Glucose unit</span>
            <div className="seg" role="group" aria-labelledby="lbl-unit">
              {(["mg/dL", "mmol/L"] as const).map((u) => <button key={u} aria-pressed={settings.unit === u} onClick={() => set("unit", u)}>{u}</button>)}
            </div>
          </div>
          <div className="field"><span id="lbl-theme">Colours</span>
            <div className="seg" role="group" aria-labelledby="lbl-theme">
              {([["system", "Match my device"], ["light", "Light"], ["dark", "Dark"]] as const).map(([t, l]) => <button key={t} aria-pressed={settings.theme === t} onClick={() => set("theme", t)}>{l}</button>)}
            </div>
          </div>
        </section>
        <section className="panel panel-pad stack">
          <h2>Privacy</h2>
          <label className="row" style={{ alignItems: "flex-start", flexWrap: "nowrap" }}>
            <input type="checkbox" style={{ width: 22, height: 22, marginTop: 3, flex: "none" }} checked={settings.serverAnalysisConsent} onChange={(e) => set("serverAnalysisConsent", e.target.checked)} />
            <span>Allow sending strip photos to the research server for a more exact reading with the colour card. Photos are read and then thrown away; nothing is kept unless you save the result here.</span>
          </label>
          <p className="small muted">{history.length} result(s) saved in this browser. They never leave this device.</p>
          <div className="row">
            <button className="btn btn-sm" onClick={() => download("bst-history.json", store.exportJson())} disabled={!history.length}>Download my data</button>
            <button className="btn btn-sm btn-danger" disabled={!history.length} onClick={() => { if (window.confirm("Delete all saved results? This cannot be undone.")) { store.clear(); refreshHistory(); } }}>Delete all my data</button>
          </div>
        </section>
      </div>
      <details className="details panel panel-pad" style={{ marginTop: 16 }}>
        <summary>For researchers</summary>
        <div className="grid g2" style={{ marginTop: 14 }}>
          <div className="stack">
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
            <label className="field">Research server address (leave blank for the default)
              <input value={settings.apiBase} placeholder={apiBaseOf({ ...settings, apiBase: "" }) || "same as this website"} inputMode="url" onChange={(e) => set("apiBase", e.target.value.trim())} />
            </label>
            {settings.apiBase && !validApiBase(settings.apiBase) && <p className="small" style={{ color: "var(--red)" }}>Ignored: use an https:// address, or http://localhost for a server on this computer.</p>}
            <a className="btn btn-sm" href="/bst-calibration-card.svg" download="bst-calibration-card.svg">Download printable colour card</a>
            <p className="small muted">Printed colours are not certified references; measure the patches before research use.</p>
          </div>
          <div className="stack">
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
          </div>
        </div>
      </details>
    </div>
  );
}
