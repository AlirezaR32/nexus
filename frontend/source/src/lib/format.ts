export function bytes(n?: number | null, digits = 1): string {
  if (n === undefined || n === null || Number.isNaN(n)) return "—";
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB", "TB", "PB"];
  let v = n / 1024;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(v >= 100 ? 0 : digits)} ${units[i]}`;
}

export function rate(n?: number | null): string {
  if (n === undefined || n === null) return "—";
  return `${bytes(n, 1)}/s`;
}

export function pct(n?: number | null, digits = 0): string {
  if (n === undefined || n === null) return "—";
  return `${n.toFixed(digits)}%`;
}

export function num(n?: number | null): string {
  if (n === undefined || n === null) return "—";
  return n.toLocaleString();
}

export function uptime(sec?: number | null): string {
  if (!sec && sec !== 0) return "—";
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (d > 0) return `${d}d ${h}h`;
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

export function ago(iso?: string | null): string {
  if (!iso) return "—";
  const t = Date.parse(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
  if (Number.isNaN(t)) return "—";
  const diff = (Date.now() - t) / 1000;
  if (diff < 45) return "just now";
  if (diff < 3600) return `${Math.round(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.round(diff / 3600)}h ago`;
  return `${Math.round(diff / 86400)}d ago`;
}

export function clock(iso?: string | null): string {
  if (!iso) return "—";
  const t = Date.parse(iso.includes("T") ? iso : `${iso}T00:00:00Z`);
  if (Number.isNaN(t)) return iso;
  return new Date(t).toLocaleTimeString();
}

export function epoch(sec?: number | null): string {
  if (!sec) return "—";
  return new Date(sec * 1000).toLocaleString();
}

export function titleCase(s: string): string {
  return s.replace(/[-_]/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}
