import { useApp } from "../App";
import { formatGlucose } from "../engine/colour";
import { ErrorState, StatusTag, Swatch } from "../ui/components";

export default function Home() {
  const { go, history, data, dataError, settings } = useApp();
  const recent = history.slice(0, 4);
  const model = data?.models[settings.modelId] ?? (data ? Object.values(data.models)[0] : undefined);
  const v = model?.card.validation;
  return (
    <div className="page narrow fade-in">
      <div className="page-head">
        <div>
          <h1>Check a glucose test strip</h1>
          <p>Take a photo of a used strip and the app reads its colour.</p>
        </div>
      </div>
      <div className="notice notice-warn" role="note"><strong>For research only.</strong><span>This is not a medical device and does not measure blood sugar.</span></div>
      {dataError ? <ErrorState error={dataError} /> : null}
      <section className="panel panel-pad stack start-card" aria-labelledby="h-start">
        <h2 id="h-start">How it works</h2>
        <ol className="plain-steps">
          <li>Put a drop of the liquid on the strip.</li>
          <li>Wait 3 minutes. The app has a timer.</li>
          <li>Take a photo. The result appears straight away.</li>
        </ol>
        <div><button className="btn btn-primary btn-lg" onClick={() => go("scan")}>Scan a strip</button></div>
        {v && <p className="small muted">In lab tests the reading was off by about {v.mard_pct.toFixed(0)}% on average.</p>}
      </section>
      <section className="panel" style={{ marginTop: 16 }} aria-labelledby="h-recent">
        <div className="panel-head"><h2 id="h-recent">Recent results</h2>{recent.length > 0 && <button className="btn btn-sm btn-quiet" onClick={() => go("history")}>See all</button>}</div>
        {recent.length === 0 ? (
          <div className="empty">No results yet. Your saved results will show here.</div>
        ) : recent.map((m) => (
          <div key={m.id} className="list-row">
            <Swatch rgb={m.rgb} />
            <div>
              <div className="row"><strong>{m.prediction.estimateMgdl !== null ? `${formatGlucose(m.prediction.estimateMgdl, settings.unit)} ${settings.unit}` : "No number"}</strong><StatusTag p={m.prediction} /></div>
              <div className="small muted">{new Date(m.createdAt).toLocaleString()}</div>
            </div>
            <span />
          </div>
        ))}
      </section>
    </div>
  );
}
