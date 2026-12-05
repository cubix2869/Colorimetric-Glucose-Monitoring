import { useApp } from "../App";
import { formatGlucose } from "../engine/colour";
import { download, store } from "../engine/store";
import { StatusTag, Swatch, Tag } from "../ui/components";

export default function History() {
  const { history, refreshHistory, settings, setPending, setPendingCrop, go } = useApp();
  return (
    <div className="page fade-in">
      <div className="page-head">
        <div><h1>History</h1><p>Experimental measurements stored only on this device. Photos are never stored.</p></div>
        <div className="row">
          <button className="btn btn-sm" disabled={!history.length} onClick={() => download("bst-history.csv", store.exportCsv(), "text/csv")}>Export CSV</button>
          <button className="btn btn-sm" disabled={!history.length} onClick={() => download("bst-history.json", store.exportJson())}>Export JSON</button>
        </div>
      </div>
      <section className="panel">
        {history.length === 0 ? <div className="empty">No saved measurements.</div> : (
          <div className="table-wrap" tabIndex={0}>
            <table className="data">
              <thead><tr><th>Time</th><th></th><th className="num">Sample ({settings.unit})</th><th>Interval</th><th>Status</th><th>Sensor</th><th>Model</th><th>Calibration</th><th>Quality</th><th></th></tr></thead>
              <tbody>
                {history.map((m) => {
                  const p = m.prediction;
                  return (
                    <tr key={m.id}>
                      <td>{new Date(m.createdAt).toLocaleString()}</td>
                      <td><Swatch rgb={m.rgb} /></td>
                      <td className="num">{p.estimateMgdl !== null ? formatGlucose(p.estimateMgdl, settings.unit) : "—"}</td>
                      <td className="muted">{p.intervalMgdl?.[0] != null && p.intervalMgdl?.[1] != null ? `${formatGlucose(p.intervalMgdl[0], settings.unit)}–${formatGlucose(p.intervalMgdl[1], settings.unit)}` : "—"}</td>
                      <td><StatusTag p={p} /></td>
                      <td className="muted">GOx dipstick v1</td>
                      <td className="mono tiny">{p.modelId}@{p.modelVersion}</td>
                      <td>{m.analysis === "server-calibrated" ? <Tag kind="ok">card</Tag> : <Tag kind="warn">none</Tag>}</td>
                      <td className="tiny muted">{typeof m.quality.uniformity_dE00_p90 === "number" ? `uniformity ΔE ${m.quality.uniformity_dE00_p90}` : ""}</td>
                      <td>
                        <button className="btn btn-sm btn-quiet" onClick={() => { setPending(m); setPendingCrop(null); go("results"); }}>Open</button>
                        <button className="btn btn-sm btn-quiet btn-danger" aria-label="Delete measurement" onClick={() => { store.remove(m.id); refreshHistory(); }}>Delete</button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
