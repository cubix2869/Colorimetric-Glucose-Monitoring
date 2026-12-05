import { useMemo, type ReactNode } from "react";
import { formatGlucose, rgbToHex, type GlucoseUnit, type Vec3 } from "../engine/colour";
import { STATUS_LABEL, type Prediction } from "../engine/model";

// ---------------------------------------------------------------- icons (stroke, 24 grid)
const P = { fill: "none", stroke: "currentColor", strokeWidth: 1.7, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
export const Icon = {
  home: () => <svg viewBox="0 0 24 24" {...P}><path d="M4 11l8-6 8 6v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z" /></svg>,
  scan: () => <svg viewBox="0 0 24 24" {...P}><path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3" /><rect x="9" y="9" width="6" height="6" rx="1" /></svg>,
  history: () => <svg viewBox="0 0 24 24" {...P}><path d="M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4" /><path d="M12 8v4l3 2" /></svg>,
  trends: () => <svg viewBox="0 0 24 24" {...P}><path d="M4 19h16M5 15l4-5 4 3 6-7" /></svg>,
  devices: () => <svg viewBox="0 0 24 24" {...P}><ellipse cx="12" cy="12" rx="8" ry="5" /><circle cx="12" cy="12" r="2.2" /></svg>,
  lab: () => <svg viewBox="0 0 24 24" {...P}><path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4A2 2 0 0 0 19 18l-5-9V3" /><path d="M7.5 14h9" /></svg>,
  settings: () => <svg viewBox="0 0 24 24" {...P}><circle cx="12" cy="12" r="3" /><path d="M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21M5.6 5.6l1.8 1.8M16.6 16.6l1.8 1.8M5.6 18.4l1.8-1.8M16.6 7.4l1.8-1.8" /></svg>,
};

export function Tag({ kind = "", children }: { kind?: "ok" | "warn" | "bad" | "sim" | "info" | ""; children: ReactNode }) {
  return <span className={`tag ${kind ? "tag-" + kind : ""}`}>{children}</span>;
}

export function SimTag() {
  return <Tag kind="sim"><span className="dot" />Simulated</Tag>;
}

export function Swatch({ rgb, size = "" }: { rgb: Vec3; size?: "" | "lg" }) {
  return <span className={`swatch ${size ? "swatch-" + size : ""}`} style={{ background: rgbToHex(rgb) }} aria-label={`colour ${rgbToHex(rgb)}`} role="img" />;
}

export function statusKind(s: Prediction["status"]): "ok" | "warn" | "bad" {
  if (s === "quantified") return "ok";
  if (s === "quantified_low_confidence" || s === "quantified_uncalibrated") return "warn";
  return "bad";
}

export function StatusTag({ p }: { p: Prediction }) {
  return <Tag kind={statusKind(p.status)}>{STATUS_LABEL[p.status]}</Tag>;
}

/** Log-scale interval bar across the validated range. */
export function IntervalBar({ p, range, unit }: { p: Prediction; range: [number, number]; unit: GlucoseUnit }) {
  const [lo, hi] = range;
  const x = (v: number) => `${(100 * (Math.log10(v) - Math.log10(lo))) / (Math.log10(hi) - Math.log10(lo))}%`;
  const ticks = [62.5, 125, 250, 500, 1000, 2000, 3500].filter((t) => t >= lo && t <= hi);
  const iv = p.intervalMgdl;
  return (
    <div className="ibar" aria-label="Prediction interval on the calibrated range">
      <div className="track" />
      {iv && iv[0] !== null && iv[1] !== null && (
        <div className="band" style={{ left: x(iv[0]), width: `calc(${x(iv[1])} - ${x(iv[0])})` }} />
      )}
      {p.estimateMgdl !== null && <div className="point" style={{ left: x(p.estimateMgdl) }} />}
      {ticks.map((t) => <span key={t} className="tick" style={{ left: x(t) }}>{formatGlucose(t, unit)}</span>)}
    </div>
  );
}

// ---------------------------------------------------------------- SVG charts
export interface Series {
  name: string;
  color: string;
  points: [number, number][];
  kind?: "line" | "scatter" | "step";
  dash?: string;
  band?: [number, number, number][]; // x, lo, hi
  pointColors?: string[];
  radius?: number;
}

function niceTicks(min: number, max: number, n = 5): number[] {
  if (!(max > min)) return [min];
  const step0 = (max - min) / n;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0) ?? step0;
  const out = [];
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) out.push(+v.toFixed(10));
  return out;
}

export function Chart({
  series, width = 640, height = 260, xLabel, yLabel, logX = false, logY = false, xFormat, yFormat, xDomain, yDomain, diagonal = false, onPointClick,
}: {
  series: Series[]; width?: number; height?: number; xLabel?: string; yLabel?: string; logX?: boolean; logY?: boolean;
  xFormat?: (v: number) => string; yFormat?: (v: number) => string; xDomain?: [number, number]; yDomain?: [number, number];
  diagonal?: boolean; onPointClick?: (series: number, index: number) => void;
}) {
  const m = { l: 52, r: 14, t: 10, b: 38 };
  const tx = (v: number) => (logX ? Math.log10(v) : v);
  const ty = (v: number) => (logY ? Math.log10(v) : v);
  const { xd, yd } = useMemo(() => {
    const xs: number[] = [], ys: number[] = [];
    for (const s of series) {
      for (const [x, y] of s.points) if (Number.isFinite(x) && Number.isFinite(y)) { xs.push(tx(x)); ys.push(ty(y)); }
      for (const [x, lo, hi] of s.band ?? []) { xs.push(tx(x)); ys.push(ty(lo), ty(hi)); }
    }
    const pad = (a: number, b: number): [number, number] => (a === b ? [a - 1, b + 1] : [a - 0.04 * (b - a), b + 0.04 * (b - a)]);
    return {
      xd: xDomain ? [tx(xDomain[0]), tx(xDomain[1])] as [number, number] : pad(Math.min(...xs), Math.max(...xs)),
      yd: yDomain ? [ty(yDomain[0]), ty(yDomain[1])] as [number, number] : pad(Math.min(...ys), Math.max(...ys)),
    };
  }, [series, xDomain, yDomain, logX, logY]); // eslint-disable-line react-hooks/exhaustive-deps
  const W = width - m.l - m.r, H = height - m.t - m.b;
  const sx = (v: number) => m.l + ((tx(v) - xd[0]) / (xd[1] - xd[0])) * W;
  const sy = (v: number) => m.t + H - ((ty(v) - yd[0]) / (yd[1] - yd[0])) * H;
  const ticksFor = (d: [number, number], log: boolean) =>
    log ? niceTicks(d[0], d[1], 4).map((t) => 10 ** t).filter((t) => t > 0) : niceTicks(d[0], d[1], 5);
  const logTicks = (d: [number, number]) => {
    const out: number[] = [];
    for (let e = Math.floor(d[0]); e <= Math.ceil(d[1]); e++) for (const k of [1, 2, 5]) { const v = k * 10 ** e; if (Math.log10(v) >= d[0] && Math.log10(v) <= d[1]) out.push(v); }
    return out;
  };
  const xt = logX ? logTicks(xd) : ticksFor(xd, false);
  const yt = logY ? logTicks(yd) : ticksFor(yd, false);
  const num = (v: number) => (Math.abs(v) >= 1000 ? `${+(v / 1000).toFixed(1)}k` : `${+v.toFixed(2)}`);
  const fx = xFormat ?? num;
  const fy = yFormat ?? num; // a custom x format (e.g. clock time) must not leak onto the y axis
  return (
    <figure className="chart-figure">
    <svg className="chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${yLabel ?? "y"} versus ${xLabel ?? "x"}`}>
      <g className="grid">
        {yt.map((t) => <line key={"y" + t} x1={m.l} x2={m.l + W} y1={sy(t)} y2={sy(t)} />)}
      </g>
      <line className="axis" x1={m.l} x2={m.l + W} y1={m.t + H} y2={m.t + H} />
      {xt.map((t) => <text key={"xt" + t} x={sx(t)} y={m.t + H + 15} textAnchor="middle">{fx(t)}</text>)}
      {yt.map((t) => <text key={"yt" + t} x={m.l - 6} y={sy(t) + 3.5} textAnchor="end">{fy(t)}</text>)}
      {xLabel && <text x={m.l + W / 2} y={height - 4} textAnchor="middle">{xLabel}</text>}
      {yLabel && <text x={12} y={m.t + H / 2} textAnchor="middle" transform={`rotate(-90 12 ${m.t + H / 2})`}>{yLabel}</text>}
      {diagonal && (() => {
        const a = Math.max(logX ? 10 ** xd[0] : xd[0], logY ? 10 ** yd[0] : yd[0]);
        const b = Math.min(logX ? 10 ** xd[1] : xd[1], logY ? 10 ** yd[1] : yd[1]);
        return <line x1={sx(a)} y1={sy(a)} x2={sx(b)} y2={sy(b)} stroke="var(--ink-3)" strokeDasharray="4 4" />;
      })()}
      {series.map((s, si) => (
        <g key={s.name}>
          {s.band && s.band.length > 1 && (
            <path d={"M" + s.band.map(([x, lo]) => `${sx(x)},${sy(lo)}`).join("L") + "L" + [...s.band].reverse().map(([x, , hi]) => `${sx(x)},${sy(hi)}`).join("L") + "Z"} fill={s.color} opacity={0.14} />
          )}
          {(s.kind ?? "line") !== "scatter" && s.points.length > 1 && (
            <path className="series" stroke={s.color} strokeDasharray={s.dash}
              d={s.points.filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y)).map(([x, y], i) => `${i ? "L" : "M"}${sx(x)},${sy(y)}`).join("")} />
          )}
          {s.kind === "scatter" && s.points.map(([x, y], i) => Number.isFinite(y) && (
            <circle key={i} cx={sx(x)} cy={sy(y)} r={s.radius ?? 3.2} fill={s.pointColors?.[i] ?? s.color} fillOpacity={0.85}
              stroke={s.pointColors ? "rgba(0,0,0,0.25)" : "none"} strokeWidth={0.6}
              onClick={onPointClick ? () => onPointClick(si, i) : undefined} style={onPointClick ? { cursor: "pointer" } : undefined}>
              <title>{`${s.name}: ${fx(x)}, ${fy(y)}`}</title>
            </circle>
          ))}
        </g>
      ))}
    </svg>
    <ChartData series={series} xLabel={xLabel} yLabel={yLabel} fx={fx} fy={fy} />
    </figure>
  );
}

/** Collapsible data table behind every chart: the same numbers for screen readers and for checking. */
function ChartData({ series, xLabel, yLabel, fx, fy }: { series: Series[]; xLabel?: string; yLabel?: string; fx: (v: number) => string; fy: (v: number) => string }) {
  const MAX = 400;
  return (
    <details className="chart-data">
      <summary>Data table</summary>
      <div className="table-wrap" tabIndex={0} style={{ maxHeight: 260 }}>
        <table className="data">
          <thead><tr><th>Series</th><th className="num">{xLabel ?? "x"}</th><th className="num">{yLabel ?? "y"}</th>{series.some((s) => s.band) && <th className="num">Band low–high</th>}</tr></thead>
          <tbody>
            {series.flatMap((s) => {
              const rows = s.points.slice(0, MAX).map(([x, y], i) => (
                <tr key={`${s.name}-${i}`}><td>{s.name}</td><td className="num">{fx(x)}</td><td className="num">{Number.isFinite(y) ? fy(y) : "—"}</td>
                  {series.some((t) => t.band) && <td className="num">{s.band?.[i] ? `${fy(s.band[i][1])}–${fy(s.band[i][2])}` : ""}</td>}</tr>
              ));
              if (s.points.length > MAX) rows.push(<tr key={`${s.name}-more`}><td colSpan={4} className="muted">… {s.points.length - MAX} more points</td></tr>);
              return rows;
            })}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export function Legend({ items }: { items: { name: string; color: string }[] }) {
  return <div className="legend">{items.map((i) => <span key={i.name}><i style={{ background: i.color }} />{i.name}</span>)}</div>;
}

export function Metric({ label, value, unit }: { label: string; value: ReactNode; unit?: string }) {
  return <div className="metric"><span className="label">{label}</span><span className="value">{value}{unit && <small>{unit}</small>}</span></div>;
}

export function ResearchOnly({ children }: { children?: ReactNode }) {
  return <div className="notice notice-warn" role="note"><strong>Research only.</strong><span>{children ?? "Not a blood glucose measurement. Not for diagnosis or treatment decisions."}</span></div>;
}

export function Loading({ what = "research data" }: { what?: string }) {
  return <div className="empty" aria-busy="true">Loading {what}…</div>;
}

export function ErrorState({ error }: { error: unknown }) {
  return <div className="notice notice-bad" role="alert"><strong>Unavailable.</strong><span>{String((error as Error)?.message ?? error)}</span></div>;
}
