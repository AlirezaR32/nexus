import { Suspense, lazy, useCallback, useEffect, useState } from "react";
import { api } from "./lib/api";
import { usePoll, useRealtime } from "./lib/hooks";
import { CommandPalette, NAV, Route, Sidebar, Topbar } from "./components/Shell";
import { ToastHost, useToast } from "./components/ui";
import Login from "./pages/Login";
import Overview from "./pages/Overview";
import Agents from "./pages/Agents";
import Sessions from "./pages/Sessions";
import Providers from "./pages/Providers";
import Infrastructure from "./pages/Infrastructure";
import Files from "./pages/Files";
import Downloads from "./pages/Downloads";
import VPN from "./pages/VPN";
import Cinema from "./pages/Cinema";
import Telegram from "./pages/Telegram";
const Terminal = lazy(() => import("./pages/Terminal"));
import Approvals from "./pages/Approvals";
import Logs from "./pages/Logs";
import Settings from "./pages/Settings";

type Me = { username: string; role: string };

const VALID: Route[] = NAV.map((n) => n.id);

function routeFromHash(): Route {
  /* tolerate deep links like #/files?path=/srv/media — route id is before "?" */
  const h = location.hash.replace(/^#\/?/, "").split("?")[0] as Route;
  return VALID.includes(h) ? h : "overview";
}

function Inner({ me, onLogout }: { me: Me; onLogout: () => void }) {
  const [route, setRoute] = useState<Route>(routeFromHash);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("nexus:collapsed") === "1");
  const [menu, setMenu] = useState(false);
  const [palette, setPalette] = useState(false);
  const toast = useToast();
  const realtime = useRealtime();
  const overview = usePoll<any>("/api/overview", 10000);

  useEffect(() => {
    const h = () => setRoute(routeFromHash());
    window.addEventListener("hashchange", h);
    return () => window.removeEventListener("hashchange", h);
  }, []);

  const navigate = useCallback((r: Route) => {
    location.hash = `#/${r}`;
    setRoute(r);
  }, []);

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette((p) => !p);
      }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  useEffect(() => {
    localStorage.setItem("nexus:collapsed", collapsed ? "1" : "0");
  }, [collapsed]);

  const onAction = useCallback(
    async (id: string) => {
      try {
        if (id === "sync") {
          const r: any = await api.post("/api/sessions/sync");
          toast.push(`Crush sync: ${r.added} added, ${r.updated} updated`, "ok");
        } else if (id === "backup") {
          const r: any = await api.post("/api/admin/backups");
          toast.push(`Backup created: ${r.name}`, "ok");
        } else if (id === "check-providers") {
          await api.post("/api/providers/check-all");
          toast.push("Provider health check finished", "ok");
        }
      } catch (e: any) {
        toast.push(e.message || "action failed", "danger");
      }
    },
    [toast]
  );

  const meta = NAV.find((n) => n.id === route)!;
  const alerts = (overview.data?.warnings || []).map((w: any) => ({
    level: w.level,
    message: w.message,
  }));

  const page = () => {
    switch (route) {
      case "agents":
        return <Agents role={me.role} />;
      case "sessions":
        return <Sessions />;
      case "providers":
        return <Providers role={me.role} />;
      case "infrastructure":
        return <Infrastructure role={me.role} />;
      case "files":
        return <Files />;
      case "downloads":
        return <Downloads />;
      case "vpn":
        return <VPN />;
      case "cinema":
        return <Cinema role={me.role} />;
      case "telegram":
        return <Telegram />;
      case "terminal":
        return (
          <Suspense fallback={<div className="p-6 text-[12px] text-slate-500">Loading terminal…</div>}>
            <Terminal role={me.role} />
          </Suspense>
        );
      case "approvals":
        return <Approvals role={me.role} />;
      case "logs":
        return <Logs />;
      case "settings":
        return <Settings me={me} onLogout={onLogout} />;
      default:
        return <Overview overview={overview} realtime={realtime} onNavigate={navigate} />;
    }
  };

  return (
    <div className="flex h-full">
      {menu && (
        <div
          className="fixed inset-0 z-30 bg-black/60 backdrop-blur-sm lg:hidden"
          onClick={() => setMenu(false)}
          aria-hidden="true"
        />
      )}
      <Sidebar
        route={route}
        onNavigate={navigate}
        mobileOpen={menu}
        onCloseMobile={() => setMenu(false)}
        role={me.role}
        username={me.username}
        counts={{
          agents: overview.data?.agents?.registered,
          pending: overview.data?.agents?.pending_approvals,
        }}
        collapsed={collapsed}
        onToggle={() => setCollapsed((c) => !c)}
        onLogout={onLogout}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar
          title={meta.label}
          subtitle={meta.hint}
          live={realtime.live}
          onOpenPalette={() => setPalette(true)}
          alerts={alerts}
          onNavigate={navigate}
          onOpenMobile={() => setMenu(true)}
        />
        <main className="min-h-0 flex-1 overflow-y-auto p-4 lg:p-5">
          <div className="mx-auto max-w-[1500px] animate-fadeIn">{page()}</div>
        </main>
      </div>
      <CommandPalette open={palette} onClose={() => setPalette(false)} onNavigate={navigate} onAction={onAction} />
    </div>
  );
}

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    api
      .get<Me>("/api/auth/me")
      .then((r) => setMe(r))
      .catch(() => setMe(null))
      .finally(() => setChecked(true));
  }, []);

  if (!checked) {
    return (
      <div className="grid h-full place-items-center text-slate-500">
        <div className="flex items-center gap-2 text-[13px]">Loading NEXUS…</div>
      </div>
    );
  }

  return (
    <ToastHost>
      {me ? (
        <Inner
          me={me}
          onLogout={async () => {
            try {
              await api.post("/api/auth/logout");
            } catch {
              /* session already gone */
            }
            setMe(null);
          }}
        />
      ) : (
        <Login onSuccess={(m) => setMe(m)} />
      )}
    </ToastHost>
  );
}
