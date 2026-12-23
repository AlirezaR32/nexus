import { useMemo } from "react";

export type Series = { key: string; label: string; color: string };

/** Dependency-free SVG area/line chart — intentionally tiny for the P4 host. */
export function AreaChart({
  data,
  series,
  height = 120,
  max,
  min = 0,
  grid = true,
  format = (v: number) => String(Math.round(v)),
}: {
  data: Record<string, any>[];
  series: Series[];
  height?: number;
  max?: number;
  min?: number;
  grid?: boolean;
  format?: (v: number) => string;
}) {
  const W = 600;
  const H = height;
  const pad = { t: 8, r: 6, b: 14, l: 30 };

  const { paths, areaPath, hi } = useMemo(() => {
    const vals = data.flatMap((d) => series.map((s) => Number(d[s.key]) || 0));
    const hiV = max ?? Math.max(1, ...vals);
    const innerW = W - pad.l - pad.r;
    const innerH = H - pad.t - pad.b;
    const x = (i: number) => pad.l + (data.length <= 1 ? innerW : (i / (data.length - 1)) * innerW);
    const y = (v: number) => pad.t + innerH - ((Math.max(min, Math.min(hiV, v)) - min) / (hiV - min || 1)) * innerH;
    const paths = series.map((s) => {
      const pts = data.map((d, i) => `${x(i).toFixed(1)},${y(Number(d[s.key]) || 0).toFixed(1)}`);
      return { ...s, d: pts.length ? `M${pts.join("L")}` : "" };
    });
    const first = series[0];
    const area = first && data.length
      ? `M${x(0)},${pad.t + innerH} L${data
          .map((d, i) => `${x(i).toFixed(1)},${y(Number(d[first.key]) || 0).toFixed(1)}`)
          .join(" L")} L${x(data.length - 1)},${pad.t + innerH} Z`
      : "";
    return { paths, areaPath: area, hi: hiV };
  }, [data, series, max, min, H]);

  if (!data.length) {
    return (
      <div className="flex items-center justify-center text-2xs text-slate-600" style={{ height }}>
        waiting for samples…
      </div>
    );
  }

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-full w-full" preserveAspectRatio="none" role="img">
      <defs>
        <linearGradient id={`g-${series[0]?.key}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={series[0]?.color} stopOpacity="0.28" />
          <stop offset="100%" stopColor={series[0]?.color} stopOpacity="0.01" />
        </linearGradient>
      </defs>
      {grid &&
        [0.25, 0.5, 0.75].map((f) => (
          <line
            key={f}
            x1={pad.l}
            x2={W - pad.r}
            y1={pad.t + (H - pad.t - pad.b) * f}
            y2={pad.t + (H - pad.t - pad.b) * f}
            stroke="rgba(255,255,255,0.045)"
            strokeDasharray="3 4"
          />
        ))}
      <text x={2} y={pad.t + 4} className="fill-slate-600" fontSize="9">
        {format(hi)}
      </text>
      <text x={2} y={H - pad.b} className="fill-slate-600" fontSize="9">
        {format(min)}
      </text>
      {areaPath && <path d={areaPath} fill={`url(#g-${series[0]?.key})`} />}
      {paths.map((p) => (
        <path key={p.key} d={p.d} fill="none" stroke={p.color} strokeWidth="1.6" strokeLinejoin="round" />
      ))}
    </svg>
  );
}

export function Legend({ series }: { series: Series[] }) {
  return (
    <div className="flex flex-wrap items-center gap-3">
      {series.map((s) => (
        <span key={s.key} className="flex items-center gap-1.5 text-2xs text-slate-500">
          <i className="h-1.5 w-3 rounded-sm" style={{ background: s.color }} />
          {s.label}
        </span>
      ))}
    </div>
  );
}

export function Bars({
  data,
  height = 90,
  color = "#3ddbd9",
  format = (v: number) => String(v),
}: {
  data: { label: string; value: number }[];
  height?: number;
  color?: string;
  format?: (v: number) => string;
}) {
  const max = Math.max(1, ...data.map((d) => d.value));
  return (
    <div className="flex items-end gap-1" style={{ height }}>
      {data.map((d, i) => (
        <div key={`${d.label}-${i}`} className="group relative flex-1">
          <div
            className="w-full rounded-sm transition-all hover:opacity-100"
            style={{
              height: Math.max(2, (d.value / max) * (height - 16)),
              background: color,
              opacity: 0.45,
            }}
            title={`${d.label}: ${format(d.value)}`}
          />
        </div>
      ))}
    </div>
  );
}
