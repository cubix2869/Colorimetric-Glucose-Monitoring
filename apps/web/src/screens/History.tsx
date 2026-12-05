import { useApp } from "../App";
import { formatGlucose } from "../engine/colour";
import { download, store } from "../engine/store";
import { StatusTag, Swatch } from "../ui/components";

export default function History() {
  const { history, refreshHistory, settings, setPending, setPendingCrop, go } = useApp();
  return (
    <div className="page fade-in">
      <div className="page-head">
        <div><h1>My results</h1><p>Saved on this device only. Photos are never kept.</p></div>
        <div className="row">
          <button className="btn btn-sm" disabled={!history.length} onClick={() => download("bst-history.csv", store.exportCsv(), "text/csv")}>Download as spreadsheet</button>
        </div>
      </div>
      <section className="panel">
        {history.length === 0 ? <div className="empty">No saved results yet.</div> : (
          <div className="table-wrap" tabIndex={0}>
            <table className="data">
              <thead><tr><th>Date</th><th>Colour</th><th className="num">Result ({settings.unit})</th><th>Likely range</th><th>Reading</th><th><span className="sr-only">Actions</span></th></tr></thead>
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
                      <td>
                        <button className="btn btn-sm btn-quiet" onClick={() => { setPending(m); setPendingCrop(null); go("results"); }}>View</button>
                        <button className="btn btn-sm btn-quiet btn-danger" aria-label="Delete measurement" onClick={() => { if (window.confirm("Delete this result?")) { store.remove(m.id); refreshHistory(); } }}>Delete</button>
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
