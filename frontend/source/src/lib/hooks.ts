import { useCallback, useEffect, useRef, useState } from "react";
import { api, wsUrl } from "./api";

/** Poll an endpoint with an interval; returns {data, error, loading, reload}. */
export function usePoll<T>(path: string | null, intervalMs = 5000) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const pathRef = useRef(path);
  pathRef.current = path;

  const reload = useCallback(async () => {
    if (!pathRef.current) return;
    try {
      const res = await api.get<T>(pathRef.current);
      setData(res);
      setError(null);
    } catch (e: any) {
      setError(e?.message || "request failed");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setLoading(true);
    reload();
    if (!path || intervalMs <= 0) return;
    const id = setInterval(reload, intervalMs);
    return () => clearInterval(id);
  }, [path, intervalMs, reload]);

  return { data, error, loading, reload };
}

export type MetricsFrame = {
  cpu: { percent: number; cores: number; load: number[]; model: string };
  mem: {
    total: number;
    used: number;
    available: number;
    percent: number;
    swap_total: number;
    swap_used: number;
  };
  net: { rx_rate: number; tx_rate: number; interfaces: string[] };
  temps: { available: boolean; reading: number | null; label: string | null };
  uptime_s: number;
  ts: string;
};

type RealtimeState = {
  frame: MetricsFrame | null;
  disks: any[] | null;
  live: boolean;
  history: { ts: number; cpu: number; mem: number; net_rx: number; net_tx: number }[];
};

/** Live metrics over WebSocket with an honest polling fallback. */
export function useRealtime(): RealtimeState {
  const [state, setState] = useState<RealtimeState>({
    frame: null,
    disks: null,
    live: false,
    history: [],
  });
  const wsRef = useRef<WebSocket | null>(null);
  const pollRef = useRef<number | null>(null);
  const closedRef = useRef(false);

  useEffect(() => {
    closedRef.current = false;

    const push = (f: MetricsFrame) => {
      setState((s) => ({
        ...s,
        frame: f,
        history: [
          ...s.history.slice(-179),
          { ts: Date.now(), cpu: f.cpu.percent, mem: f.mem.percent, net_rx: f.net.rx_rate, net_tx: f.net.tx_rate },
        ],
      }));
    };

    const startPolling = () => {
      if (pollRef.current) return;
      const tick = async () => {
        try {
          const o: any = await api.get("/api/overview");
          push({
            cpu: o.cpu, mem: o.mem, net: o.net, temps: o.temps,
            uptime_s: o.uptime_s, ts: new Date().toISOString(),
          });
          setState((s) => ({ ...s, disks: o.disks, live: false }));
        } catch {
          /* keep last frame; UI shows stale badge */
        }
      };
      tick();
      pollRef.current = window.setInterval(tick, 5000);
    };

    const connect = () => {
      if (closedRef.current) return;
      let ws: WebSocket;
      try {
        ws = new WebSocket(wsUrl("/api/metrics/live"));
      } catch {
        startPolling();
        return;
      }
      wsRef.current = ws;
      ws.onopen = () => {
        setState((s) => ({ ...s, live: true }));
        if (pollRef.current) {
          clearInterval(pollRef.current);
          pollRef.current = null;
        }
      };
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === "metrics") push(msg.data as MetricsFrame);
          if (msg.type === "disks") setState((s) => ({ ...s, disks: msg.data }));
        } catch {
          /* ignore malformed frame */
        }
      };
      ws.onclose = () => {
        setState((s) => ({ ...s, live: false }));
        if (closedRef.current) return;
        startPolling();
        setTimeout(connect, 8000);
      };
      ws.onerror = () => ws.close();
    };

    connect();
    const ping = window.setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) wsRef.current.send("ping");
    }, 20000);

    return () => {
      closedRef.current = true;
      clearInterval(ping);
      if (pollRef.current) clearInterval(pollRef.current);
      wsRef.current?.close();
    };
  }, []);

  return state;
}
