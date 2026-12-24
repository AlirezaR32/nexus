import { useEffect, useRef, useState } from "react";
import { Terminal as XTerm } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";
import { wsUrl } from "../lib/api";
import { Badge, Button, Card, Empty } from "../components/ui";
import Icon from "../components/Icon";

export default function Terminal({ role }: { role: string }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const termRef = useRef<XTerm | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const fitRef = useRef<FitAddon | null>(null);
  const [status, setStatus] = useState<"idle" | "connecting" | "open" | "closed">("idle");
  const [tabs, setTabs] = useState(0);

  useEffect(() => {
    if (!hostRef.current) return;
    const term = new XTerm({
      fontFamily: 'ui-monospace, "JetBrains Mono", Menlo, Consolas, monospace',
      fontSize: 12.5,
      lineHeight: 1.32,
      cursorBlink: true,
      theme: {
        background: "#07080b",
        foreground: "#c7d2e0",
        cursor: "#3ddbd9",
        selectionBackground: "rgba(61,219,217,0.22)",
        black: "#0b0d12",
        red: "#ff5d5d",
        green: "#4ade80",
        yellow: "#f5b544",
        blue: "#7aa2f7",
        magenta: "#c084fc",
        cyan: "#3ddbd9",
        white: "#c7d2e0",
      },
      scrollback: 3000,
      allowProposedApi: true,
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(hostRef.current);
    fit.fit();
    termRef.current = term;
    fitRef.current = fit;

    term.writeln("\x1b[38;5;45mNEXUS terminal\x1b[0m — shell runs as the service user (never root).");
    term.writeln("\x1b[38;5;244mEvery session is audited. Type 'exit' to close.\x1b[0m\r\n");

    const onResize = () => {
      try {
        fit.fit();
        if (wsRef.current?.readyState === WebSocket.OPEN && termRef.current) {
          wsRef.current.send(`\x01resize:${term.cols},${term.rows}`);
        }
      } catch {
        /* ignore */
      }
    };
    window.addEventListener("resize", onResize);
    const ro = new ResizeObserver(onResize);
    ro.observe(hostRef.current);
    return () => {
      window.removeEventListener("resize", onResize);
      ro.disconnect();
      wsRef.current?.close();
      term.dispose();
      termRef.current = null;
    };
  }, []);

  const connect = () => {
    const term = termRef.current;
    const fit = fitRef.current;
    if (!term || !fit) return;
    wsRef.current?.close();
    setStatus("connecting");
    const ws = new WebSocket(wsUrl("/api/terminal/pty"));
    wsRef.current = ws;
    ws.onopen = () => {
      setStatus("open");
      setTabs((t) => t + 1);
      fit.fit();
      ws.send(`\x01resize:${term.cols},${term.rows}`);
    };
    ws.onmessage = (ev) => term.write(ev.data);
    ws.onclose = () => {
      setStatus("closed");
      term.writeln("\r\n\x1b[38;5;244m[session closed]\x1b[0m");
    };
    ws.onerror = () => setStatus("closed");
    term.onData((d) => {
      if (ws.readyState === WebSocket.OPEN) ws.send(d);
    });
  };

  const disconnect = () => {
    wsRef.current?.close();
    setStatus("closed");
  };

  if (role !== "admin") {
    return (
      <Card title="Terminal" icon="terminal">
        <Empty icon="shield">The interactive terminal requires the <b>admin</b> role.</Empty>
      </Card>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={status === "open" ? "ok" : status === "connecting" ? "warn" : "muted"} dot>
          {status}
        </Badge>
        <Button variant="primary" onClick={connect} disabled={status === "open" || status === "connecting"}>
          <Icon name="terminal" size={12} /> {status === "closed" || status === "open" ? "New session" : "Start session"}
        </Button>
        <Button variant="ghost" onClick={disconnect} disabled={status !== "open"}>
          <Icon name="stop" size={12} /> End
        </Button>
        <Button
          variant="ghost"
          onClick={() => {
            termRef.current?.clear();
            termRef.current?.focus();
          }}
        >
          Clear
        </Button>
        <span className="ml-auto text-2xs text-slate-500">
          up to 3 concurrent sessions · PTY · audited on open/close
        </span>
      </div>

      <div className="panel overflow-hidden" onClick={() => termRef.current?.focus()}>
        <div className="flex items-center gap-1.5 border-b border-white/[0.06] px-3 py-1.5">
          <Icon name="terminal" size={12} className="text-accent/70" />
          <span className="font-mono text-[11px] text-slate-500">bash — nexus@local</span>
          <span className="ml-auto text-2xs text-slate-600">{tabs} session(s) opened</span>
        </div>
        <div ref={hostRef} className="h-[calc(100vh-232px)] min-h-[320px] w-full p-1" />
      </div>
    </div>
  );
}
