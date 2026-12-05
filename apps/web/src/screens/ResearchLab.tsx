// Research Lab: reproduction, model comparison, dataset explorer, colour lab,
// calibration simulation, biofluid research engine and literature database.
import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { useApp } from "../App";
import type { ResearchData, StripRow } from "../engine/data";
import { deltaE2000, labToLch, labToRgb8, parseHex, rgb8ToLab, rgbToHex, type Vec3 } from "../engine/colour";
import { predict, STATUS_LABEL, type Prediction } from "../engine/model";
import { download } from "../engine/store";
import { Chart, ErrorState, Legend, Loading, Metric, ResearchOnly, SimTag, StatusTag, Swatch, Tag, type Series } from "../ui/components";

const LabScatter3D = lazy(() => import("../ui/LabScatter3D"));

const TABS = [
  ["overview", "Overview"], ["models", "Models"], ["cielab", "CIELAB 3D"], ["dataset", "Dataset"],
  ["colour", "Colour lab"], ["calibration", "Calibration"], ["biofluid", "Biofluid"], ["external", "External data"], ["literature", "Literature"],
] as const;
type Tab = (typeof TABS)[number][0];

const PALETTE = ["#2a7fff", "#e0642b", "#14a37f", "#9b5de5", "#d1495b", "#6c757d"];
const f1 = (v: number | undefined | null) => (v === undefined || v === null || !Number.isFinite(v) ? "—" : v.toFixed(1));
const f3 = (v: number | undefined | null) => (v === undefined || v === null || !Number.isFinite(v) ? "—" : v.toFixed(3));
const rgbCss = (rgb: Vec3) => `rgb(${rgb[0]},${rgb[1]},${rgb[2]})`;

export default function ResearchLab() {
  const { data, dataError, sub, go } = useApp();
  const tab: Tab = (TABS.some(([id]) => id === sub) ? sub : "overview") as Tab;
  return (
    <div className="page fade-in">
      <div className="page-head">
        <div>
          <h1>Research Lab</h1>
          <p>Every number here is computed from the original 132-strip dataset, an openly licensed external dataset, a labelled simulation, or a cited publication. Category tags tell you which.</p>
        </div>
      </div>
      <div className="seg" role="tablist" aria-label="Research sections" style={{ flexWrap: "wrap", marginBottom: 16 }}>
        {TABS.map(([id, label]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => go("lab", id)}>{label}</button>
        ))}
      </div>
      {dataError ? <ErrorState error={dataError} /> : !data ? <Loading /> : (
        <>
          {tab === "overview" && <Overview d={data} />}
          {tab === "models" && <Models d={data} />}
          {tab === "cielab" && <Cielab d={data} />}
          {tab === "dataset" && <Dataset d={data} />}
          {tab === "colour" && <ColourLab d={data} />}
          {tab === "calibration" && <Calibration d={data} />}
          {tab === "biofluid" && <Biofluid d={data} />}
          {tab === "external" && <External d={data} />}
          {tab === "literature" && <Literature />}
        </>
      )}
    </div>
  );
}

function CategoryTag({ cat }: { cat: string }) {
  const kind = cat === "original_experimental" ? "ok" : cat === "synthetic_simulation" ? "sim" : cat === "external" ? "info" : "warn";
  return <Tag kind={kind}>{cat.replace(/_/g, " ")}</Tag>;
}

// ------------------------------------------------------------------ Overview
function Overview({ d }: { d: ResearchData }) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const b = d.baseline as any;
  const nb = b?.reproduced_notebook, avg = b?.reproduced_report_average;
  const def = d.registry.models.find((m) => m.model_id === d.registry.default);
  return (
    <div className="stack">
      <section className="panel panel-pad stack">
        <div className="row"><h2>Original baseline, reproduced</h2><CategoryTag cat="original_experimental" /></div>
        <p className="small muted">Random forest (50 trees, depth 5, seed 41) on stored L*a*b*, with the notebook's 80/20 split (seed 42).</p>
        {nb ? (
          <div className="grid g4">
            <Metric label="R² (notebook 0.985)" value={f3(nb.r2)} />
            <Metric label="MSE (notebook 14419.42)" value={nb.mse.toFixed(2)} />
            <Metric label="MAE" value={f1(nb.mae)} unit="mg/dL" />
            <Metric label="Train / test strips" value={`${nb.n_train} / ${nb.n_test}`} />
          </div>
        ) : <p className="muted">Baseline reproduction not generated.</p>}
        {avg && (
          <p className="small">Report protocol ({avg.protocol}): mean R² <strong>{f3(avg.r2_mean)}</strong> ± {f3(avg.r2_std)} (report states {b.report_reported_avg_r2}); range {f3(avg.r2_min)}–{f3(avg.r2_max)}.</p>
        )}
        <div className="notice notice-warn"><strong>Why R² overstates accuracy.</strong><span>A random split puts repeated strips of the same concentration in both train and test. Grouped-by-concentration cross-validation is the honest estimate: the default model ({def?.model_id}) has MARD {f1(def?.mard_pct)}% and 90% interval coverage {f3(def?.coverage_90)}.</span></div>
      </section>
      <section className="panel panel-pad stack">
        <h2>Data audit findings</h2>
        {!d.audit?.length ? <p className="muted">No audit file.</p> : (
          <div className="table-wrap" tabIndex={0}><table className="data">
            <thead><tr><th>Severity</th><th>Finding</th><th>Sheet rows</th></tr></thead>
            <tbody>{d.audit.map((a) => (
              <tr key={a.code}><td><Tag kind={a.severity === "error" ? "bad" : a.severity === "warning" ? "warn" : "info"}>{a.severity}</Tag></td>
                <td style={{ whiteSpace: "normal" }}>{a.message}</td><td className="mono tiny">{a.rows.slice(0, 8).join(", ")}{a.rows.length > 8 ? "…" : ""}</td></tr>
            ))}</tbody>
          </table></div>
        )}
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ Models
function Models({ d }: { d: ResearchData }) {
  const comp = d.comparison;
  const [cv, setCv] = useState<"grouped_conc" | "random_kfold" | "extrap_high" | "extrap_low">("grouped_conc");
  const rows = useMemo(() => comp ? Object.entries(comp.results).sort((a, b) => a[1][cv].mard_pct - b[1][cv].mard_pct) : [], [comp, cv]);
  const oofNames = useMemo(() => d.oof ? ["Extra Trees (tuned)", "Gaussian Process", "RF original (raw target)"].filter((n) => d.oof!.models[n]) : [], [d.oof]);
  const [shown, setShown] = useState<string[]>(["Gaussian Process", "RF original (raw target)"]);
  const oofSeries: Series[] = d.oof ? shown.filter((n) => d.oof!.models[n]).map((n, i) => ({
    name: n, color: PALETTE[i], kind: "scatter", points: d.oof!.y.map((y, j) => [y, Math.max(d.oof!.models[n][j], 10)] as [number, number]),
  })) : [];
  return (
    <div className="stack">
      <section className="panel panel-pad stack">
        <div className="spread">
          <div className="row"><h2>Model comparison</h2><CategoryTag cat="original_experimental" /></div>
          <div className="seg" role="group" aria-label="Validation scheme">
            {([["grouped_conc", "Grouped CV"], ["random_kfold", "Random K-fold"], ["extrap_high", "Extrapolate high"], ["extrap_low", "Extrapolate low"]] as const).map(([k, l]) => (
              <button key={k} aria-pressed={cv === k} onClick={() => setCv(k)}>{l}</button>
            ))}
          </div>
        </div>
        <p className="small muted">{comp ? `${comp.n_repeats} repeats, seed ${comp.seed}. Grouped CV holds out whole concentrations, so the model never sees the test concentration.` : ""}</p>
        {!comp ? <p className="muted">Run <span className="mono">make train</span>.</p> : (
          <div className="table-wrap" tabIndex={0}><table className="data">
            <thead><tr><th>Model</th><th>Features</th><th>Target</th><th className="num">MARD %</th><th className="num">MAE</th><th className="num">RMSE</th><th className="num">R²</th><th className="num">Within 15 %</th></tr></thead>
            <tbody>{rows.map(([name, e]) => { const m = e[cv]; return (
              <tr key={name}><td>{name}</td><td className="tiny">{e.feature_set}</td><td className="tiny">{e.target}</td>
                <td className="num">{f1(m.mard_pct)}{m.mard_pct_sd !== undefined && <span className="muted tiny"> ±{f1(m.mard_pct_sd)}</span>}</td>
                <td className="num">{f1(m.mae)}</td><td className="num">{f1(m.rmse)}</td><td className="num">{f3(m.r2)}</td><td className="num">{f1(m.within_15pct_pct)}</td></tr>
            ); })}</tbody>
          </table></div>
        )}
      </section>
      {d.oof && (
        <section className="panel panel-pad stack">
          <h2>Out-of-fold predictions vs actual</h2>
          <div className="row">
            {oofNames.map((n) => (
              <label key={n} className="small" style={{ display: "flex", gap: 6, alignItems: "center" }}><input type="checkbox" checked={shown.includes(n)} onChange={(e) => setShown(e.target.checked ? [...shown, n] : shown.filter((x) => x !== n))} />{n}</label>
            ))}
          </div>
          <Chart series={oofSeries} logX logY diagonal xLabel="Actual (mg/dL)" yLabel="Predicted (mg/dL)" height={320} />
          <Legend items={oofSeries.map((s) => ({ name: s.name, color: s.color }))} />
        </section>
      )}
      <section className="grid g3">
        {Object.values(d.models).map(({ card }) => (
          <div key={card.model_id} className="panel panel-pad stack">
            <div className="spread"><h3 className="mono">{card.model_id}</h3>{card.model_id === d.registry.default && <Tag kind="ok">default</Tag>}</div>
            <p className="small">{card.description}</p>
            <div className="grid g2">
              <Metric label="MARD (outer CV)" value={f1(card.validation.mard_pct)} unit="%" />
              <Metric label="90 % coverage" value={f3(card.validation.interval_coverage?.["0.9"])} />
            </div>
            <div className="small">
              {Object.entries(card.validation.bands ?? {}).map(([band, v]) => {
                const cov = card.validation.interval_coverage_by_band?.["0.9"]?.[band];
                return <div key={band} className="spread"><span className="muted">{band.replace("-inf", "+")} mg/dL</span><span>MARD {f1(v.mard_pct)}%{cov !== undefined && <> · cov <span style={{ color: cov < 0.85 ? "var(--amber)" : undefined, fontWeight: cov < 0.85 ? 600 : undefined }}>{Math.round(cov * 100)}%</span></>}</span></div>;
              })}
              <div className="tiny muted" style={{ marginTop: 4 }}>"cov": share of held-out strips inside the 90% interval, per band. Few strips lie below 250 mg/dL, so that band's figure is uncertain.</div>
            </div>
            <details className="small"><summary>Limitations</summary><ul>{card.limitations.map((l) => <li key={l}>{l}</li>)}</ul></details>
          </div>
        ))}
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ CIELAB 3D
function Cielab({ d }: { d: ResearchData }) {
  const points = useMemo(() => d.dataset.rows.map((r) => ({ lab: r.lab, rgb: r.rgb, label: `${r.conc} mg/dL` })), [d]);
  const path = useMemo(() => {
    // Mean L*a*b* per concentration, in concentration order: the reaction colour path.
    const by = new Map<number, Vec3[]>();
    for (const r of d.dataset.rows) by.set(r.conc, [...(by.get(r.conc) ?? []), r.lab]);
    return [...by.entries()].sort((a, b) => a[0] - b[0]).map(([, labs]) => [0, 1, 2].map((k) => labs.reduce((s, l) => s + l[k], 0) / labs.length) as Vec3);
  }, [d]);
  const lSeries: Series[] = [
    { name: "L*", color: "#6c757d", kind: "scatter", points: d.dataset.rows.map((r) => [r.conc, r.lab[0]]) },
    { name: "a*", color: "#d1495b", kind: "scatter", points: d.dataset.rows.map((r) => [r.conc, r.lab[1]]) },
    { name: "b*", color: "#e0a100", kind: "scatter", points: d.dataset.rows.map((r) => [r.conc, r.lab[2]]) },
  ];
  return (
    <div className="stack">
      <section className="panel panel-pad stack">
        <div className="row"><h2>Strips in CIELAB space</h2><CategoryTag cat="original_experimental" /></div>
        <p className="small muted">Drag to rotate, scroll to zoom. Red axis a*, grey L*, yellow b*. The grey line joins the mean colour of each concentration.</p>
        <Suspense fallback={<Loading what="3D view" />}><LabScatter3D points={points} path={path} /></Suspense>
      </section>
      <section className="panel panel-pad stack">
        <h2>L*, a*, b* against concentration</h2>
        <Chart series={lSeries} logX xLabel="Glucose (mg/dL, log)" yLabel="CIELAB value" height={300} />
        <Legend items={lSeries.map((s) => ({ name: s.name, color: s.color }))} />
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ Dataset
function toCsv(rows: StripRow[]): string {
  const head = "id,sheet_row,glucose_mgdl,R,G,B,hex,L,a,b,L_stored,a_stored,b_stored,chroma,hue_deg,data_category";
  return [head, ...rows.map((r) => [r.id, r.row, r.conc, ...r.rgb, r.hex, ...r.lab.map((v) => v.toFixed(3)), ...r.labStored.map((v) => v.toFixed(3)), r.chroma.toFixed(3), r.hue.toFixed(2), r.category].join(","))].join("\n");
}

function Dataset({ d }: { d: ResearchData }) {
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<"conc" | "row" | "dE">("conc");
  const rows = useMemo(() => {
    const t = q.trim().toLowerCase();
    const out = d.dataset.rows.filter((r) => !t || r.id.toLowerCase().includes(t) || String(r.conc).includes(t) || r.hex.toLowerCase().includes(t));
    const dE = (r: StripRow) => deltaE2000(r.lab, r.labStored);
    return [...out].sort((a, b) => sort === "conc" ? a.conc - b.conc : sort === "row" ? a.row - b.row : dE(b) - dE(a));
  }, [d, q, sort]);
  return (
    <div className="stack">
      <section className="panel panel-pad stack">
        <div className="spread">
          <div className="row"><h2>Original strip dataset</h2><CategoryTag cat={d.dataset.data_category} /></div>
          <div className="row">
            <button className="btn btn-sm" onClick={() => download("original_strips.csv", toCsv(rows), "text/csv")}>Download CSV</button>
            <button className="btn btn-sm" onClick={() => download("original_strips.json", JSON.stringify(rows, null, 2), "application/json")}>Download JSON</button>
          </div>
        </div>
        <p className="small muted">{d.dataset.provenance}</p>
        <div className="row">
          <label className="field" style={{ flex: 1 }}>Search<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Concentration, id or hex" /></label>
          <label className="field">Sort<select value={sort} onChange={(e) => setSort(e.target.value as typeof sort)}><option value="conc">Concentration</option><option value="row">Sheet row</option><option value="dE">Stored vs recomputed ΔE</option></select></label>
        </div>
        <div className="table-wrap" tabIndex={0} style={{ maxHeight: 520 }}><table className="data">
          <thead><tr><th>Colour</th><th>ID</th><th className="num">Row</th><th className="num">mg/dL</th><th>Hex</th><th className="num">L*</th><th className="num">a*</th><th className="num">b*</th><th className="num">Hue °</th><th className="num">ΔE stored</th></tr></thead>
          <tbody>{rows.map((r) => { const dE = deltaE2000(r.lab, r.labStored); return (
            <tr key={r.id}><td><Swatch rgb={r.rgb} /></td><td className="mono tiny">{r.id}</td><td className="num">{r.row}</td><td className="num">{r.conc}</td><td className="mono tiny">{r.hex}</td>
              <td className="num">{r.lab[0].toFixed(2)}</td><td className="num">{r.lab[1].toFixed(2)}</td><td className="num">{r.lab[2].toFixed(2)}</td><td className="num">{r.hue.toFixed(1)}</td>
              <td className="num">{dE > 0.5 ? <Tag kind="warn">{dE.toFixed(2)}</Tag> : dE.toFixed(2)}</td></tr>
          ); })}</tbody>
        </table></div>
        <p className="tiny muted">{rows.length} of {d.dataset.rows.length} strips. "ΔE stored" compares the spreadsheet's stored L*a*b* with values recomputed from its RGB; large values flag transcription errors.</p>
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ Colour lab
function ColourLab({ d }: { d: ResearchData }) {
  const { settings } = useApp();
  const first = d.dataset.rows.find((r) => r.conc >= 500) ?? d.dataset.rows[0];
  const [hex, setHex] = useState(first.hex);
  const [labIn, setLabIn] = useState(first.lab.map((v) => v.toFixed(2)).join(", "));
  const [err, setErr] = useState<string | null>(null);
  const [lab, setLab] = useState<Vec3>(first.lab);
  const [level, setLevel] = useState(0.9);

  const fromHex = (h: string) => {
    setHex(h);
    try { const l = rgb8ToLab(parseHex(h)); setLab(l); setLabIn(l.map((v) => v.toFixed(2)).join(", ")); setErr(null); }
    catch (e) { setErr((e as Error).message); }
  };
  const fromLab = (s: string) => {
    setLabIn(s);
    const v = s.split(/[\s,]+/).filter(Boolean).map(Number);
    if (v.length !== 3 || v.some((x) => !Number.isFinite(x))) { setErr("Enter three numbers: L*, a*, b*"); return; }
    if (v[0] < 0 || v[0] > 100) { setErr("L* must be 0–100"); return; }
    setErr(null); setLab(v as Vec3); setHex(rgbToHex(labToRgb8(v as Vec3)));
  };

  const preds: [string, Prediction | Error][] = useMemo(() => Object.entries(d.models).map(([id, m]) => {
    try { return [id, predict(m, d.calibration, lab, { level })]; } catch (e) { return [id, e as Error]; }
  }), [d, lab, level]);
  const defPred = preds.find(([id]) => id === d.registry.default)?.[1];
  const nearest = defPred && !(defPred instanceof Error) ? defPred.domain.nearest.map((n) => ({ ...n, row: d.dataset.rows[n.index] })) : [];

  return (
    <div className="stack">
      <ResearchOnly>Colour lab predicts the glucose concentration of a GOx test solution from a strip colour. It does not measure blood glucose.</ResearchOnly>
      <div className="grid g2" style={{ alignItems: "start" }}>
        <section className="panel panel-pad stack">
          <h2>Input colour</h2>
          <div className="row">
            <input type="color" aria-label="Colour picker" value={/^#[0-9a-f]{6}$/i.test(hex) ? hex : "#000000"} onChange={(e) => fromHex(e.target.value)} />
            <label className="field" style={{ flex: 1 }}>HEX<input value={hex} onChange={(e) => fromHex(e.target.value)} /></label>
          </div>
          <label className="field">L*, a*, b*<input value={labIn} onChange={(e) => fromLab(e.target.value)} /></label>
          {err && <div className="notice notice-bad" role="alert"><span>{err}</span></div>}
          <div className="row small"><Swatch rgb={labToRgb8(lab)} size="lg" /><span className="mono">L* {lab[0].toFixed(1)} · C* {labToLch(lab)[1].toFixed(1)} · h {labToLch(lab)[2].toFixed(0)}°</span></div>
          <div className="row"><span className="small muted">Interval</span>
            <div className="seg" role="group" aria-label="Interval level">{[0.8, 0.9, 0.95].map((l) => <button key={l} aria-pressed={level === l} onClick={() => setLevel(l)}>{l * 100}%</button>)}</div>
          </div>
          <div className="small muted">Pick a strip colour:</div>
          <div className="row" style={{ flexWrap: "wrap", gap: 4 }}>
            {[...new Map(d.dataset.rows.map((r) => [r.conc, r])).values()].sort((a, b) => a.conc - b.conc).map((r) => (
              <button key={r.id} title={`${r.conc} mg/dL`} aria-label={`Use strip colour for ${r.conc} mg/dL`} onClick={() => fromHex(r.hex)} style={{ width: 22, height: 22, borderRadius: 5, border: "1px solid var(--line)", background: r.hex, cursor: "pointer" }} />
            ))}
          </div>
        </section>
        <section className="panel panel-pad stack">
          <h2>Inference across models</h2>
          {preds.map(([id, p]) => (
            <div key={id} className="list-row" style={{ display: "block" }}>
              <div className="spread"><span className="mono small">{id}</span>{p instanceof Error ? <Tag kind="bad">error</Tag> : <StatusTag p={p} />}</div>
              {p instanceof Error ? <div className="small">{p.message}</div> : (
                <div className="small">
                  {p.estimateMgdl !== null
                    ? <><strong style={{ fontSize: 18 }}>{Math.round(p.estimateMgdl)}</strong> mg/dL <span className="muted">({level * 100}% interval {Math.round(p.intervalMgdl![0]!)}–{Math.round(p.intervalMgdl![1]!)})</span></>
                    : <span>{STATUS_LABEL[p.status]}{p.reason ? `: ${p.reason}` : ""}</span>}
                  {[...p.domain.reasons, ...p.warnings].map((w) => <div key={w} className="tiny muted">• {w}</div>)}
                </div>
              )}
            </div>
          ))}
          {settings.unit === "mmol/L" && <p className="tiny muted">Values shown in mg/dL here to match the calibration data.</p>}
          <h3>Nearest calibration strips</h3>
          {nearest.map((n) => (
            <div key={n.index} className="row small"><Swatch rgb={n.row.rgb} /><span>{n.row.conc} mg/dL</span><span className="muted">ΔE00 {n.dE.toFixed(2)}</span></div>
          ))}
        </section>
      </div>
      <Surface d={d} L={lab[0]} marker={lab} />
    </div>
  );
}

function Surface({ d, L, marker }: { d: ResearchData; L: number; marker: Vec3 }) {
  const model = d.models[d.registry.default];
  const N = 36;
  const [aR, bR] = useMemo(() => {
    const as = d.dataset.rows.map((r) => r.lab[1]), bs = d.dataset.rows.map((r) => r.lab[2]);
    return [[Math.min(...as) - 6, Math.max(...as) + 6], [Math.min(...bs) - 6, Math.max(...bs) + 6]] as [number, number][];
  }, [d]);
  const Lq = Math.round(L);
  const cells = useMemo(() => {
    const out: { a: number; b: number; p: Prediction }[] = [];
    for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) {
      const a = aR[0] + ((i + 0.5) / N) * (aR[1] - aR[0]);
      const b = bR[0] + ((j + 0.5) / N) * (bR[1] - bR[0]);
      out.push({ a, b, p: predict(model, d.calibration, [Lq, a, b]) });
    }
    return out;
  }, [model, d, Lq, aR, bR]);
  const W = 420, H = 300, m = { l: 44, b: 30, t: 8, r: 8 };
  const sx = (a: number) => m.l + ((a - aR[0]) / (aR[1] - aR[0])) * (W - m.l - m.r);
  const sy = (b: number) => H - m.b - ((b - bR[0]) / (bR[1] - bR[0])) * (H - m.t - m.b);
  const cw = (W - m.l - m.r) / N, ch = (H - m.t - m.b) / N;
  const colour = (p: Prediction) => {
    if (p.estimateMgdl === null) return p.status === "not_quantifiable" ? "transparent" : p.status === "below_range" ? "#cfd8e3" : "#3b1f5c";
    const t = Math.min(1, Math.max(0, (Math.log10(p.estimateMgdl) - Math.log10(60)) / (Math.log10(3500) - Math.log10(60))));
    // perceptually ordered light-to-dark ramp
    const lab: Vec3 = [92 - 70 * t, 10 * t, 30 - 70 * t];
    return rgbCss(labToRgb8(lab));
  };
  const near = d.dataset.rows.filter((r) => Math.abs(r.lab[0] - Lq) < 6);
  return (
    <section className="panel panel-pad stack">
      <div className="row"><h2>Prediction surface over a*/b*</h2><Tag kind="info">model: {d.registry.default}</Tag></div>
      <p className="small muted">Slice at L* = {Lq}. Shading shows the predicted concentration (light = low, dark = high); blank cells are outside the applicability domain. Dots are strips with L* within ±6.</p>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Heatmap of predicted glucose over a* and b*" style={{ maxWidth: 560 }}>
        {cells.map((c, k) => <rect key={k} x={sx(c.a) - cw / 2} y={sy(c.b) - ch / 2} width={cw + 0.5} height={ch + 0.5} fill={colour(c.p)}><title>{`a* ${c.a.toFixed(1)}, b* ${c.b.toFixed(1)}: ${c.p.estimateMgdl ? Math.round(c.p.estimateMgdl) + " mg/dL" : STATUS_LABEL[c.p.status]}`}</title></rect>)}
        {near.map((r) => <circle key={r.id} cx={sx(r.lab[1])} cy={sy(r.lab[2])} r={3} fill={r.hex} stroke="#000" strokeOpacity={0.5} strokeWidth={0.7} />)}
        <circle cx={sx(marker[1])} cy={sy(marker[2])} r={6} fill="none" stroke="var(--ink)" strokeWidth={2} />
        <line className="axis" x1={m.l} x2={W - m.r} y1={H - m.b} y2={H - m.b} />
        <text x={(W + m.l) / 2} y={H - 6} textAnchor="middle">a*  ({aR[0].toFixed(0)} to {aR[1].toFixed(0)})</text>
        <text x={12} y={H / 2} textAnchor="middle" transform={`rotate(-90 12 ${H / 2})`}>b*  ({bR[0].toFixed(0)} to {bR[1].toFixed(0)})</text>
      </svg>
    </section>
  );
}

// ------------------------------------------------------------------ Calibration
const METHOD_LABEL: Record<string, string> = {
  none: "No correction", white_balance: "White balance", neutral_ramp: "Neutral ramp", ccm_linear: "3×3 CCM",
  ccm_affine: "3×4 affine CCM", polynomial: "Polynomial", root_polynomial: "Root-polynomial",
};
function Calibration({ d }: { d: ResearchData }) {
  const L = d.lighting;
  const ills = L ? Object.keys(L.results) : [];
  const methods = ills.length ? Object.keys(L!.results[ills[0]]) : [];
  return (
    <div className="stack">
      <section className="panel panel-pad stack">
        <div className="row"><h2>Lighting simulation</h2><SimTag /><CategoryTag cat="synthetic_simulation" /></div>
        {!L ? <p className="muted">Not generated.</p> : (
          <>
            <p className="small muted">{String(L.assumptions)} Camera: {String(L.camera)}. Reference: {String(L.reference_card)}. Spectral upsampling check ΔE00 {f3(L.upsampling_check_dE00_mean as number)}.</p>
            <p className="small">Mean ΔE00 between the corrected strip colour and its D65 reference (lower is better; ≈1 is a just-noticeable difference).</p>
            <div className="table-wrap" tabIndex={0}><table className="data">
              <thead><tr><th>Method</th>{ills.map((i) => <th key={i} className="num">{i}</th>)}</tr></thead>
              <tbody>{methods.map((mth) => (
                <tr key={mth}><td>{METHOD_LABEL[mth] ?? mth}</td>{ills.map((i) => { const v = L.results[i][mth]?.strip_dE00_mean; return <td key={i} className="num" style={{ color: v > 2 ? "var(--red, #c0392b)" : v < 1.2 ? "var(--teal)" : undefined }}>{f1(v)}</td>; })}</tr>
              ))}</tbody>
            </table></div>
          </>
        )}
      </section>
      <section className="panel panel-pad stack">
        <h2>Printable calibration card</h2>
        <p className="small">The card has four ArUco markers, six neutral and six chromatic patches, and a window for the strip. The scanner uses it to undo perspective, lighting colour and camera processing.</p>
        <div className="notice notice-warn"><strong>Uncertified.</strong><span>Home-printed patches are not colorimetrically certified. Measure the printed card with a reference instrument, or calibrate against a commercial ColorChecker, before relying on absolute colour.</span></div>
        <div className="row">
          <a className="btn btn-primary btn-sm" href="/bst-calibration-card.svg" download="bst-calibration-card.svg">Download card (SVG)</a>
          <span className="tiny muted">Print at 100 % scale (90 × 55 mm).</span>
        </div>
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ External data
function External({ d }: { d: ResearchData }) {
  const e = d.external;
  if (!e) return (
    <section className="panel panel-pad stack">
      <h2>External low-concentration data</h2>
      <p className="small muted">Not generated. Download the Castelblanco et al. glucose data (Zenodo 18660325, CC BY 4.0) into data/external/raw/castelblanco2026/, then run make external and the web data build.</p>
    </section>
  );
  const lv = e.levels;
  const de: Series = { name: "ΔE00 from blank (mean of 3 pads)", color: "#d1495b", points: lv.map((l) => [l.glucose_mgdl, l.de_blank]), band: lv.map((l) => [l.glucose_mgdl, l.de_blank - (l.de_blank_sd || 0), l.de_blank + (l.de_blank_sd || 0)]) };
  const spread: Series = { name: "Within-pad pixel spread (ΔE00)", color: "#6c757d", dash: "6 4", points: lv.map((l) => [l.glucose_mgdl, l.pixel_spread_de]) };
  const features: [string, string][] = [["de_blank", "ΔE00 from blank"], ["L", "L*"], ["G", "Green channel"], ["a", "a*"]];
  const zs = e.zero_shot_gox_model;
  const lod = e.lod.find((x) => x.feature === "de_blank");
  return (
    <div className="stack">
      <section className="panel panel-pad stack">
        <div className="row"><h2>A more sensitive chemistry, 0–62.5 mg/dL</h2><CategoryTag cat="external" /></div>
        <p className="small">{e.source}. A silk-ink paper patch, not the original GOx dipsticks. {e.note}</p>
        <div className="grid g3">
          <Metric label="ΔE00 from blank at 3.9 mg/dL" value={f1(lv[1]?.de_blank)} />
          <Metric label="Held-out level error, 3.9–31 mg/dL" value={f1(e.loco.de_blank?.mae_interior_mgdl)} unit="mg/dL" />
          <Metric label="Our GOx model on this patch (must refuse)" value={zs.available ? (zs.refused_all ? `${zs.n}/${zs.n} refused` : "accepted: bug") : "—"} />
        </div>
      </section>
      <section className="panel panel-pad stack">
        <h2>Colour per concentration</h2>
        <div className="table-wrap" tabIndex={0}>
          <table className="data">
            <thead><tr><th>Glucose (mg/dL)</th><th>Pad colour</th><th>L*</th><th>a*</th><th>b*</th><th>ΔE00 from blank</th><th>ΔE00 from previous level</th></tr></thead>
            <tbody>{lv.map((l) => (
              <tr key={l.glucose_mgdl}><td>{l.glucose_mgdl}</td><td><Swatch rgb={[l.R, l.G, l.B]} /></td><td>{f1(l.L)}</td><td>{f1(l.a)}</td><td>{f1(l.b)}</td><td>{f1(l.de_blank)}</td><td>{f1(l.de_step_from_previous)}</td></tr>
            ))}</tbody>
          </table>
        </div>
        <Chart series={[de, spread]} xLabel="Glucose (mg/dL)" yLabel="ΔE00" height={280} />
        <Legend items={[de, spread].map((s) => ({ name: s.name, color: s.color }))} />
        <p className="small">Each doubling adds 7–14 ΔE00 here, against about 3.6 for the original strips near 62.5 mg/dL. Rough detection limit from 3 blank pads: {f1(lod?.lod_mgdl)} mg/dL. That figure is optimistic, because all three blank pads come from one photo.</p>
      </section>
      <section className="panel panel-pad stack">
        <h2>Leave one concentration out</h2>
        <p className="small muted">Fit feature = α + β·log10(c + 1) on five levels, predict the sixth. 0 and 62.5 mg/dL are extrapolations.</p>
        <div className="table-wrap" tabIndex={0}>
          <table className="data">
            <thead><tr><th>Feature</th><th>Spearman</th>{lv.map((l) => <th key={l.glucose_mgdl}>{l.glucose_mgdl}</th>)}<th>MAE 3.9–31</th></tr></thead>
            <tbody>{features.filter(([f]) => e.loco[f]).map(([f, name]) => (
              <tr key={f}><td>{name}</td><td>{f3(e.spearman[f])}</td>{e.loco[f].by_level.map((r) => <td key={r.glucose_mgdl}>{f1(r.pred_mean)}</td>)}<td>{f1(e.loco[f].mae_interior_mgdl)}</td></tr>
            ))}</tbody>
          </table>
        </div>
        {e.authors_results.length > 0 && <p className="small">The authors' own models, recomputed from their published predictions: {e.authors_results.map((r) => `${r.run.replace(/^2025_results_/, "")} ${r.mae_mgdl} mg/dL`).join(", ")} MAE. Their test rows appear to come from the same six photos as training.</p>}
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ Biofluid
function Biofluid({ d }: { d: ResearchData }) {
  const [ack, setAck] = useState(false);
  const b = d.biofluid;
  if (!b) return <p className="muted">Biofluid research data not generated.</p>;
  const curve = (b.aihara_curve as { tear_mgdl: number; estimate_mgdl: number | null; interval_mgdl: [number, number] }[]).filter((c): c is { tear_mgdl: number; estimate_mgdl: number; interval_mgdl: [number, number] } => c.estimate_mgdl !== null);
  const chao = b.chao_ratios as { t_h: number; tear: number; blood: number; blood_over_tear: number }[];
  const sim = b.strategy_simulation;
  const series: Series[] = [
    { name: "Aihara 2021 population model (95% band)", color: "#2a7fff", points: curve.map((c) => [c.tear_mgdl, c.estimate_mgdl]), band: curve.map((c) => [c.tear_mgdl, c.interval_mgdl[0], c.interval_mgdl[1]]) },
    { name: "Historical 2026 equation (BG ≈ 26.67·TG + 43.33)", color: "#e0642b", dash: "6 4", points: curve.map((c) => [c.tear_mgdl, 26.67 * c.tear_mgdl + 43.33]) },
    { name: "Chao 2022 OGTT means", color: "#14a37f", kind: "scatter", radius: 5, points: chao.map((c) => [c.tear, c.blood]) },
  ];
  const strategies: [string, string][] = [["population_ratio", "Population ratio"], ["historical_tear_eq", "Historical tear equation"], ["individual_2pt", "Individual 2-point calibration"], ["individual_2pt_lag", "Individual 2-point + lag model"]];
  return (
    <div className="stack">
      <ResearchOnly>{b.flags?.notice ?? "Experimental research estimate. Not for diagnosis or treatment decisions."} Biofluid-to-blood estimation is disabled in the scanner.</ResearchOnly>
      {!ack ? (
        <section className="panel panel-pad stack">
          <h2>Stage B: biofluid to blood (research engine)</h2>
          <p className="small">This section compares published tear and sweat glucose relationships with the project's historical equations. It shows why a single conversion equation cannot estimate blood glucose. No result here is a measurement of anyone's blood glucose.</p>
          <label className="small" style={{ display: "flex", gap: 8, alignItems: "flex-start" }}><input type="checkbox" onChange={(e) => setAck(e.target.checked)} /><span>I understand this is research material, not a glucose reading.</span></label>
        </section>
      ) : (
        <>
          <section className="panel panel-pad stack">
            <div className="row"><h2>Tear glucose to blood glucose</h2><Tag kind="info">published summary statistics</Tag></div>
            <Chart series={series} xLabel="Tear glucose (mg/dL)" yLabel="Blood glucose (mg/dL)" height={320} />
            <Legend items={series.map((s) => ({ name: s.name, color: s.color }))} />
            <p className="small">The population band is wide: at a tear glucose of 1.3 mg/dL it spans roughly 0 to 280 mg/dL. Chao 2022 reported blood/tear ratios between {Math.min(...chao.map((c) => c.blood_over_tear)).toFixed(0)} and {Math.max(...chao.map((c) => c.blood_over_tear)).toFixed(0)} within one oral glucose test. The historical equation was fitted to a handful of points and is kept for reference only.</p>
          </section>
          <section className="panel panel-pad stack">
            <div className="row"><h2>Conversion strategy simulation</h2><SimTag /><CategoryTag cat="synthetic_simulation" /></div>
            <p className="small muted">{sim.params.n_people} simulated people over {sim.params.days} days, between-person log-ratio SD {sim.params.log_ratio_sd_between}, lag {sim.params.lag_min_range.join("–")} min, sensor CV {sim.params.sensor_cv}. Results depend entirely on these assumptions.</p>
            <div className="table-wrap" tabIndex={0}><table className="data">
              <thead><tr><th>Strategy</th><th className="num">Median MARD %</th><th className="num">90th percentile MARD %</th></tr></thead>
              <tbody>{strategies.map(([k, l]) => <tr key={k}><td>{l}</td><td className="num">{f1(sim.mard_pct_median[k])}</td><td className="num">{f1(sim.mard_pct_p90[k])}</td></tr>)}</tbody>
            </table></div>
            {b.sensitivity && (
              <>
                <h3>Which error source dominates?</h3>
                <p className="small muted">The same simulation with error sources switched off (median MARD %).</p>
                <div className="table-wrap" tabIndex={0}><table className="data">
                  <thead><tr><th>Scenario</th>{strategies.map(([k, l]) => <th key={k} className="num">{l}</th>)}</tr></thead>
                  <tbody>{(b.sensitivity.scenarios as { scenario: string; mard_pct_median: Record<string, number> }[]).map((r) => (
                    <tr key={r.scenario}><td>{r.scenario}</td>{strategies.map(([k]) => <td key={k} className="num">{f1(r.mard_pct_median[k])}</td>)}</tr>
                  ))}</tbody>
                </table></div>
                <p className="small">Day-to-day drift in a person's tear/blood ratio is the main error once each person is calibrated. Lag correction only helps when that drift is small, which is an assumption no published raw data can yet confirm.</p>
              </>
            )}
          </section>
          <section className="panel panel-pad stack">
            <h2>Why the original strips cannot read tears or sweat</h2>
            <div className="grid g3">
              <Metric label="Lowest calibrated strip" value="62.5" unit="mg/dL" />
              <Metric label="Typical tear glucose" value="1–3" unit="mg/dL" />
              <Metric label="Typical sweat glucose" value="0.4–2" unit="mg/dL" />
            </div>
            <p className="small">Biofluid glucose is 30 to 150 times below the strips' lowest calibrated level. Reading it needs a more sensitive chemistry (for example an HRP/TMB colorimetric assay or an electrochemical sensor), plus individual calibration against paired blood measurements.</p>
          </section>
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ Literature
interface LitEntry {
  id: string; title: string; authors: string; year: number; journal: string; doi: string; url: string; methodology: string; sample_size: string;
  sensor_chemistry: string; concentration_range: string; limit_of_detection: string; reported_errors: string; data_availability: string;
  limitations: string; relevance: string; verification: string;
}
function Literature() {
  const [lit, setLit] = useState<{ updated: string; verification_levels: Record<string, string>; entries: LitEntry[] } | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [q, setQ] = useState("");
  useEffect(() => { fetch("/generated/literature.json").then((r) => (r.ok ? r.json() : Promise.reject(new Error("literature.json missing")))).then(setLit, setErr); }, []);
  if (err) return <ErrorState error={err} />;
  if (!lit) return <Loading what="literature" />;
  const t = q.toLowerCase();
  const items = lit.entries.filter((e) => !t || `${e.title} ${e.authors} ${e.sensor_chemistry} ${e.journal}`.toLowerCase().includes(t));
  return (
    <div className="stack">
      <section className="panel panel-pad stack">
        <div className="spread"><h2>Literature database</h2><span className="tiny muted">Updated {lit.updated}</span></div>
        <div className="small">{Object.entries(lit.verification_levels).map(([k, v]) => <div key={k}><Tag kind={k === "read_full_text" ? "ok" : k === "cited_unreviewed" ? "warn" : "info"}>{k.replace(/_/g, " ")}</Tag> <span className="muted">{v}</span></div>)}</div>
        <label className="field">Search<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Title, author, chemistry" /></label>
      </section>
      {items.map((e) => (
        <article key={e.id} className="panel panel-pad stack">
          <div className="spread"><h3 style={{ margin: 0 }}>{e.title}</h3><Tag kind={e.verification === "read_full_text" ? "ok" : e.verification === "cited_unreviewed" ? "warn" : "info"}>{e.verification.replace(/_/g, " ")}</Tag></div>
          <div className="small muted">{e.authors} ({e.year}). {e.journal}. {e.doi && <a href={`https://doi.org/${e.doi}`} target="_blank" rel="noreferrer noopener">doi:{e.doi}</a>}{!e.doi && e.url && <a href={e.url} target="_blank" rel="noreferrer noopener">link</a>}</div>
          <dl className="kv small">
            {([["Method", e.methodology], ["Sample size", e.sample_size], ["Chemistry", e.sensor_chemistry], ["Range", e.concentration_range], ["LOD", e.limit_of_detection], ["Reported error", e.reported_errors], ["Data availability", e.data_availability], ["Limitations", e.limitations], ["Relevance", e.relevance]] as const)
              .filter(([, v]) => v).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
          </dl>
        </article>
      ))}
    </div>
  );
}
