import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, qs } from "../lib/api";
import Icon from "../components/Icon";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorNote,
  KeyValue,
  Meter,
  Modal,
  Spinner,
  useToast,
} from "../components/ui";
import { bytes, epoch } from "../lib/format";
import { cn } from "../components/ui";

/* ================================================================== types == */

type Item = {
  name: string;
  type: string;
  size: number;
  mtime: number;
  mode: string;
  owner?: string;
  group?: string;
};

type Clip = { op: "copy" | "cut"; paths: string[] };

type Mode =
  | { kind: "browse" }
  | { kind: "search"; path: string; q: string }
  | { kind: "recent" }
  | { kind: "trash" }
  | { kind: "analyze" }
  | { kind: "favorites" }
  | { kind: "category"; cat: string };

/* =============================================================== helpers == */

function join(p: string, name: string) {
  return p.endsWith("/") ? p + name : p + "/" + name;
}
function parentOf(p: string) {
  if (p === "/") return "/";
  const i = p.lastIndexOf("/");
  return i <= 0 ? "/" : p.slice(0, i);
}
function baseName(p: string) {
  return p === "/" ? "/" : p.slice(p.lastIndexOf("/") + 1) || p;
}

const IMG_RE = /\.(jpg|jpeg|png|gif|webp|avif|bmp|ico|svg)$/i;
const VIDEO_RE = /\.(mp4|m4v|mkv|avi|mov|webm|mpg|mpeg|ts|flv|wmv|ogv|3gp)$/i;
const AUDIO_RE = /\.(mp3|m4a|aac|flac|ogg|oga|opus|wav|wma|mid)$/i;
const PDF_RE = /\.pdf$/i;
const ARCHIVE_RE = /\.(zip|tar|gz|bz2|xz|7z|rar|tgz|tbz2|zst|iso)$/i;
const DOC_RE = /\.(pdf|doc|docx|xls|xlsx|ppt|pptx|odt|ods|odp|txt|md|rtf|csv|log|epub|json|xml|ya?ml|html?)$/i;

export function extIcon(name: string, type: string): string {
  if (type === "dir") return "folder";
  if (type === "symlink") return "bolt";
  if (IMG_RE.test(name)) return "image";
  if (VIDEO_RE.test(name)) return "film";
  if (AUDIO_RE.test(name)) return "music";
  if (ARCHIVE_RE.test(name)) return "zip";
  if (PDF_RE.test(name) || DOC_RE.test(name)) return "doc";
  return "file";
}

const TYPE_COLOR: Record<string, string> = {
  folder: "text-accent/80",
  image: "text-emerald-400/90",
  film: "text-indigo-400/90",
  music: "text-fuchsia-400/90",
  zip: "text-warn/90",
  doc: "text-sky-400/90",
  file: "text-slate-500",
  bolt: "text-warn/80",
};

export const CATS: { id: string; label: string; icon: string }[] = [
  { id: "images", label: "Images", icon: "image" },
  { id: "videos", label: "Videos", icon: "film" },
  { id: "audio", label: "Audio", icon: "music" },
  { id: "documents", label: "Docs", icon: "doc" },
  { id: "archives", label: "Archives", icon: "zip" },
];

function lsGet<T>(key: string, def: T): T {
  try {
    const v = localStorage.getItem(key);
    return v == null ? def : (JSON.parse(v) as T);
  } catch {
    return def;
  }
}
function lsSet(key: string, v: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(v));
  } catch {
    /* private mode etc. */
  }
}

function useIsMobile() {
  const [m, setM] = useState(() => window.matchMedia("(max-width: 767px)").matches);
  useEffect(() => {
    const mq = window.matchMedia("(max-width: 767px)");
    const h = () => setM(mq.matches);
    mq.addEventListener("change", h);
    return () => mq.removeEventListener("change", h);
  }, []);
  return m;
}

function sortItems(items: Item[], sort: string, dir: 1 | -1, foldersFirst = true): Item[] {
  const arr = [...items];
  arr.sort((a, b) => {
    if (foldersFirst && (a.type === "dir") !== (b.type === "dir")) return a.type === "dir" ? -1 : 1;
    let r = 0;
    if (sort === "size") r = a.size - b.size;
    else if (sort === "date") r = a.mtime - b.mtime;
    else if (sort === "type") r = extIcon(a.name, a.type).localeCompare(extIcon(b.name, b.type)) || a.name.localeCompare(b.name);
    else r = a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" });
    return r * dir;
  });
  return arr;
}

/* ============================================================ small parts == */

function TBtn({
  icon,
  label,
  onClick,
  title,
  tone,
  active,
  className,
  hideLabelOnMobile = true,
}: {
  icon?: string;
  label?: string;
  onClick?: (e: React.MouseEvent) => void;
  title?: string;
  tone?: "primary" | "danger" | "accent";
  active?: boolean;
  className?: string;
  hideLabelOnMobile?: boolean;
}) {
  return (
    <button
      type="button"
      title={title ?? label}
      onClick={onClick}
      className={cn(
        "inline-flex h-9 shrink-0 select-none items-center justify-center gap-1.5 rounded-lg border px-2.5 text-[12px] font-medium transition-colors active:scale-[0.97]",
        tone === "primary"
          ? "border-accent/30 bg-accent/15 text-accent hover:bg-accent/25"
          : tone === "danger"
          ? "border-danger/30 bg-danger/10 text-danger hover:bg-danger/20"
          : active
          ? "border-accent/25 bg-accent/10 text-accent"
          : "border-white/[0.08] bg-ink-800 text-slate-300 hover:border-white/[0.16] hover:bg-ink-750",
        className
      )}
    >
      {icon && <Icon name={icon} size={14} />}
      {label && (
        <span className={hideLabelOnMobile ? "hidden md:inline" : ""}>{label}</span>
      )}
    </button>
  );
}

function Chip({
  icon,
  label,
  active,
  onClick,
  onRemove,
}: {
  icon: string;
  label: string;
  active?: boolean;
  onClick: () => void;
  onRemove?: () => void;
}) {
  return (
    <span
      className={cn(
        "inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full border px-3 text-[12px] font-medium transition-colors active:scale-[0.97]",
        active
          ? "border-accent/40 bg-accent/15 text-accent"
          : "border-white/[0.08] bg-ink-800/80 text-slate-300 hover:bg-ink-750"
      )}
      onClick={onClick}
    >
      <Icon name={icon} size={13} />
      {label}
      {onRemove && (
        <button
          className="ml-0.5 rounded-full p-0.5 text-slate-500 hover:bg-white/10 hover:text-danger"
          onClick={(e) => {
            e.stopPropagation();
            onRemove();
          }}
        >
          <Icon name="close" size={11} />
        </button>
      )}
    </span>
  );
}

function Breadcrumbs({ path, roots, onNavigate }: { path: string; roots: string[]; onNavigate: (p: string) => void }) {
  const root = roots.find((r) => path === r || path.startsWith(r.replace(/\/$/, "") + "/")) || roots[0] || "/";
  const rest = root === "/" ? path : path.slice(root.length) || "";
  const parts = rest.split("/").filter(Boolean);
  return (
    <div className="fm-scrollx flex min-w-0 flex-1 items-center gap-0.5 overflow-x-auto whitespace-nowrap">
      <button className="rounded-md px-1.5 py-1 font-mono text-[11.5px] text-accent/90 hover:bg-white/[0.06]" onClick={() => onNavigate(root)}>
        {root === "/" ? "/" : root}
      </button>
      {parts.map((seg, i) => {
        const p = join(root, parts.slice(0, i + 1).join("/"));
        const last = i === parts.length - 1;
        return (
          <span key={p} className="flex items-center">
            <Icon name="chevron" size={11} className="shrink-0 text-slate-600" />
            <button
              className={cn("rounded-md px-1.5 py-1 text-[12px]", last ? "font-medium text-slate-200" : "text-slate-400 hover:bg-white/[0.06]")}
              onClick={() => onNavigate(p)}
            >
              {seg}
            </button>
          </span>
        );
      })}
    </div>
  );
}

/* long-press → open action sheet; returns props to spread on the tile */
function useLongPress(cb: () => void, ms = 500) {
  const fired = useRef(false);
  const timer = useRef<number | null>(null);
  const clear = () => {
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = null;
  };
  const handlers = {
    onTouchStart: () => {
      fired.current = false;
      clear();
      timer.current = window.setTimeout(() => {
        fired.current = true;
        cb();
      }, ms);
    },
    onTouchMove: clear,
    onTouchEnd: clear,
    onTouchCancel: clear,
  };
  return { handlers, fired };
}

/* ---- grid tile (top-level: stable identity across renders) ---- */
function Tile({
  it,
  p,
  sel,
  isMobile,
  onOpen,
  onSelectOne,
  onToggle,
  onSheet,
  onMenu,
}: {
  it: Item;
  p: string;
  sel: boolean;
  isMobile: boolean;
  onOpen: () => void;
  onSelectOne: () => void;
  onToggle: () => void;
  onSheet: () => void;
  onMenu: (e: React.MouseEvent) => void;
}) {
  const [thumbErr, setThumbErr] = useState(false);
  const lp = useLongPress(() => {
    if (!isMobile) return;
    onSheet();
  });
  const thumbable = it.type === "file" && IMG_RE.test(it.name);
  const href = `/api/files/thumb${qs({ path: p, size: 320 })}`;
  return (
    <div
      className={cn(
        "fm-tile group relative flex select-none flex-col items-center gap-1.5 rounded-xl border p-2 transition-colors",
        sel ? "border-accent/50 bg-accent/[0.08]" : "border-white/[0.05] bg-ink-900/60 hover:border-white/[0.12] hover:bg-ink-800"
      )}
      {...(isMobile ? lp.handlers : {})}
      onClick={() => {
        if (lp.fired.current) return;
        if (isMobile) onOpen();
        else if (sel) onToggle();
        else onSelectOne();
      }}
      onDoubleClick={() => !isMobile && onOpen()}
      onContextMenu={onMenu}
    >
      <button
        className={cn(
          "absolute right-1 top-1 z-10 grid h-7 w-7 place-items-center rounded-lg transition-all",
          sel ? "bg-accent text-ink-950 opacity-100" : "bg-ink-700/80 opacity-0 group-hover:opacity-100"
        )}
        onClick={(e) => {
          e.stopPropagation();
          onToggle();
        }}
        aria-label="Select"
      >
        <Icon name="check" size={13} className={sel ? "text-ink-950" : "text-slate-400"} />
      </button>
      <div className="grid h-[64px] w-full place-items-center overflow-hidden rounded-lg bg-ink-950/40">
        {thumbable && !thumbErr ? (
          <img
            src={href}
            alt=""
            loading="lazy"
            onError={() => setThumbErr(true)}
            className="h-full w-full object-cover"
            draggable={false}
          />
        ) : (
          <Icon name={extIcon(it.name, it.type)} size={30} className={TYPE_COLOR[extIcon(it.name, it.type)]} />
        )}
      </div>
      <div className="w-full text-center">
        <div className="truncate text-[12px] font-medium text-slate-200" title={it.name}>{it.name}</div>
        <div className="text-2xs text-slate-600">{it.type === "dir" ? "Folder" : bytes(it.size)}</div>
      </div>
    </div>
  );
}

/* ---- list row (top-level) ---- */
function Row({
  it,
  p,
  sel,
  isMobile,
  flat,
  onOpen,
  onSelectOne,
  onToggle,
  onSheet,
  onMenu,
  onDownload,
}: {
  it: Item;
  p: string;
  sel: boolean;
  isMobile: boolean;
  flat: boolean;
  onOpen: () => void;
  onSelectOne: () => void;
  onToggle: () => void;
  onSheet: () => void;
  onMenu: (e: React.MouseEvent) => void;
  onDownload: () => void;
}) {
  const lp = useLongPress(() => {
    if (!isMobile) return;
    onSheet();
  });
  return (
    <div
      className={cn(
        "fm-row group flex select-none items-center gap-2.5 border-b border-white/[0.04] px-2 py-2 transition-colors md:px-3",
        sel ? "bg-accent/[0.08]" : "hover:bg-white/[0.03]"
      )}
      {...(isMobile ? lp.handlers : {})}
      onClick={() => {
        if (lp.fired.current) return;
        if (isMobile) onOpen();
        else if (sel) onToggle();
        else onSelectOne();
      }}
      onDoubleClick={() => !isMobile && onOpen()}
      onContextMenu={onMenu}
    >
      <button
        className={cn(
          "grid h-7 w-7 shrink-0 place-items-center rounded-lg border",
          sel ? "border-accent bg-accent text-ink-950" : "border-white/15 text-transparent hover:border-white/30"
        )}
        onClick={(e) => {
          e.stopPropagation();
          onToggle();
        }}
        aria-label="Select"
      >
        <Icon name="check" size={13} className={sel ? "text-ink-950" : "text-slate-400"} />
      </button>
      <Icon name={extIcon(it.name, it.type)} size={17} className={cn("shrink-0", TYPE_COLOR[extIcon(it.name, it.type)])} />
      <div className="min-w-0 flex-1">
        <div className="truncate text-[12.5px] text-slate-200">{it.name}</div>
        {flat && (
          <div className="truncate font-mono text-[10.5px] text-slate-600" title={parentOf(p)}>
            {parentOf(p)}
          </div>
        )}
      </div>
      {!isMobile && <span className="w-24 shrink-0 text-right text-2xs text-slate-600">{it.type === "dir" ? "—" : bytes(it.size)}</span>}
      <span className="hidden w-28 shrink-0 text-right text-2xs text-slate-600 sm:block">{epoch(it.mtime)}</span>
      {!isMobile && <span className="hidden w-20 shrink-0 font-mono text-2xs text-slate-600 lg:block">{it.mode}</span>}
      {!isMobile && <div className="hidden w-16 shrink-0 truncate text-right text-2xs text-slate-600 xl:block">{it.owner}</div>}
      {!isMobile && (
        <div className="flex shrink-0 items-center gap-0.5 opacity-0 transition-opacity group-hover:opacity-100">
          <button className="rounded-md p-1.5 text-slate-500 hover:bg-white/[0.06] hover:text-slate-200" title="Download" onClick={(e) => { e.stopPropagation(); onDownload(); }}>
            <Icon name="download" size={14} />
          </button>
          <button
            className="rounded-md p-1.5 text-slate-500 hover:bg-white/[0.06] hover:text-slate-200"
            title="More"
            onClick={(e) => {
              e.stopPropagation();
              onSheet();
            }}
          >
            <Icon name="more" size={14} />
          </button>
        </div>
      )}
      {isMobile && (
        <button className="shrink-0 rounded-lg p-2 text-slate-500 active:bg-white/[0.06]" onClick={(e) => { e.stopPropagation(); onSheet(); }}>
          <Icon name="more" size={16} />
        </button>
      )}
    </div>
  );
}

/* ================================================================== main == */

export default function Files() {
  const toast = useToast();
  const isMobile = useIsMobile();

  /* ---------- persisted preferences ---------- */
  const [view, setView] = useState<"grid" | "list">(() => lsGet("fm:view", "grid" as "grid" | "list"));
  const [sort, setSort] = useState(() => lsGet("fm:sort", "name" as string));
  const [sortDir, setSortDir] = useState<1 | -1>(() => lsGet("fm:sortdir", 1 as 1 | -1));
  const [showHidden, setShowHidden] = useState(() => lsGet("fm:hidden", false));
  useEffect(() => lsSet("fm:view", view), [view]);
  useEffect(() => lsSet("fm:sort", sort), [sort]);
  useEffect(() => lsSet("fm:sortdir", sortDir), [sortDir]);
  useEffect(() => lsSet("fm:hidden", showHidden), [showHidden]);

  const [favorites, setFavorites] = useState<string[]>(() => lsGet("fm:favorites", [] as string[]));
  useEffect(() => lsSet("fm:favorites", favorites), [favorites]);
  const toggleFav = (p: string) =>
    setFavorites((f) => (f.includes(p) ? f.filter((x) => x !== p) : [...f, p]));

  /* ---------- data ---------- */
  const [roots, setRoots] = useState<string[]>([]);
  const [trashPath, setTrashPath] = useState("");
  const [path, setPath] = useState("/home");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>({ kind: "browse" });

  const [searchInput, setSearchInput] = useState("");
  const [searchBusy, setSearchBusy] = useState(false);
  const [special, setSpecial] = useState<any>(null); // search/recent/category/trash/analyze results
  const [specialBusy, setSpecialBusy] = useState(false);
  const [catCounts, setCatCounts] = useState<Record<string, { count: number; size: number }> | null>(null);
  const [editingPath, setEditingPath] = useState(false);
  const [pathInput, setPathInput] = useState("");

  /* ---------- selection & clipboard ---------- */
  const [selection, setSelection] = useState<Set<string>>(new Set());
  const [clip, setClip] = useState<Clip | null>(null);
  const [dragOver, setDragOver] = useState(false);

  /* ---------- dialogs / menus ---------- */
  const [prompt, setPrompt] = useState<null | { title: string; label: string; value: string; onOk: (v: string) => void; numeric?: boolean }>(null);
  const [confirmBox, setConfirmBox] = useState<null | { title: string; body: string; danger?: boolean; onOk: () => void }>(null);
  const [destBox, setDestBox] = useState<null | { title: string; paths: string[]; onOk: (dest: string) => void }>(null);
  const [details, setDetails] = useState<null | { name: string; rows: [string, React.ReactNode][] }>(null);
  const [menu, setMenu] = useState<null | { x: number; y: number; item: Item }>(null);
  const [sheet, setSheet] = useState<Item | null>(null);
  const [moreMenu, setMoreMenu] = useState(false);
  const [sortMenu, setSortMenu] = useState(false);

  /* ---------- previews ---------- */
  const [preview, setPreview] = useState<null | { kind: "image" | "text"; item: Item; path: string; content?: string; truncated?: boolean }>(null);
  const [editing, setEditing] = useState(false);
  const [editText, setEditText] = useState("");
  const [saving, setSaving] = useState(false);
  const [playing, setPlaying] = useState<null | { item: Item; path: string; kind: "video" | "audio" }>(null);

  /* ---------- uploads ---------- */
  const [uploads, setUploads] = useState<{ id: number; name: string; pct: number; state: "run" | "ok" | "err"; msg?: string }[]>([]);
  const [uploadOpen, setUploadOpen] = useState(true);
  const uploadRef = useRef<HTMLInputElement>(null);
  const uploadSeq = useRef(0);

  /* ---------- copy/move transfers (server job + polling -> real percent) ---------- */
  const [transfers, setTransfers] = useState<{ id: number; label: string; op: "copy" | "move"; pct: number; state: "run" | "ok" | "err"; detail?: string; msg?: string }[]>([]);
  const [transferOpen, setTransferOpen] = useState(true);
  const transferSeq = useRef(0);
  const transferTimers = useRef<number[]>([]);
  const refreshRef = useRef<() => void>(() => {});
  useEffect(() => () => { transferTimers.current.forEach((t) => clearTimeout(t)); }, []);

  const load = useCallback(async (p: string) => {
    setLoading(true);
    setErr(null);
    try {
      const r = await api.get<any>(`/api/files/list${qs({ path: p })}`);
      setData(r);
      setPath(r.path || p);
      setSelection(new Set());
      setSheet(null);
      setMenu(null);
    } catch (e: any) {
      setErr(e?.message || "failed");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    /* boot: discover roots first, then land inside the first real root.
       A deep link (#/files?path=…) wins — used by Downloads history "open folder". */
    let initial = "/home";
    const m = location.hash.match(/[?&]path=([^&]+)/);
    if (m) {
      try { initial = decodeURIComponent(m[1]); } catch { /* keep default */ }
    }
    api
      .get<any>("/api/files/roots")
      .then((r) => {
        const rs = r.roots || ["/home"];
        setRoots(rs);
        setTrashPath(r.trash || "");
        if (!m) initial = rs[0] || "/home";
      })
      .catch(() => setRoots(["/home"]))
      .finally(() => {
        history.replaceState({ fmPath: initial }, "");
        load(initial);
        if (m) {
          /* strip the consumed deep-link param so remounts start fresh */
          history.replaceState({ fmPath: initial }, "", location.pathname + location.search + "#/files");
        }
      });
  }, [load]);

  /* browser back/forward support — mobile back gesture works like a real FM */
  useEffect(() => {
    const onPop = (e: PopStateEvent) => {
      const p = (e.state as any)?.fmPath;
      if (p) {
        setMode({ kind: "browse" });
        load(p);
      }
    };
    history.replaceState({ fmPath: "/home" }, "");
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, [load]);

  const navigate = useCallback(
    (p: string) => {
      setMode({ kind: "browse" });
      setSpecial(null);
      setSearchInput("");
      history.pushState({ fmPath: p }, "");
      load(p);
    },
    [load]
  );

  const refresh = useCallback(() => {
    if (mode.kind === "browse") load(path);
    else if (mode.kind === "trash") loadTrash();
    else if (mode.kind === "analyze") loadAnalyze(modeRoot());
    else if (mode.kind === "search") runSearch(mode.path, mode.q);
    else if (mode.kind === "category") loadCategory(mode.cat);
    else if (mode.kind === "recent") loadRecent();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, path]);

  /* ---------- mode loaders ---------- */
  const modeRoot = useCallback(() => {
    const r = roots.find((x) => path === x || path.startsWith(x.replace(/\/$/, "") + "/"));
    return r || roots[0] || "/home";
  }, [roots, path]);

  const loadTrash = useCallback(async () => {
    setSpecialBusy(true);
    try {
      setSpecial(await api.get<any>("/api/files/trash"));
    } catch (e: any) {
      toast.push(e?.message || "trash failed", "danger");
    } finally {
      setSpecialBusy(false);
    }
  }, [toast]);

  const loadRecent = useCallback(async () => {
    setSpecialBusy(true);
    try {
      setSpecial(await api.get<any>(`/api/files/recent${qs({ path: modeRoot(), limit: 40 })}`));
    } catch (e: any) {
      toast.push(e?.message || "recent failed", "danger");
    } finally {
      setSpecialBusy(false);
    }
  }, [modeRoot, toast]);

  const loadCategory = useCallback(
    async (cat: string) => {
      setSpecialBusy(true);
      try {
        setSpecial(await api.get<any>(`/api/files/category${qs({ path: modeRoot(), cat, limit: 300 })}`));
      } catch (e: any) {
        toast.push(e?.message || "category failed", "danger");
      } finally {
        setSpecialBusy(false);
      }
    },
    [modeRoot, toast]
  );

  const loadAnalyze = useCallback(
    async (target: string) => {
      setSpecialBusy(true);
      try {
        setSpecial(await api.get<any>(`/api/files/analyze${qs({ path: target })}`));
      } catch (e: any) {
        toast.push(e?.message || "analyze failed", "danger");
      } finally {
        setSpecialBusy(false);
      }
    },
    [toast]
  );

  const loadCatCounts = useCallback(async () => {
    try {
      const r = await api.get<any>(`/api/files/categories${qs({ path: modeRoot() })}`);
      setCatCounts(r.categories || null);
    } catch {
      /* sidebar counts are best-effort */
    }
  }, [modeRoot]);

  const runSearch = useCallback(
    async (p: string, q: string) => {
      setSearchBusy(true);
      try {
        setSpecial(await api.get<any>(`/api/files/search${qs({ path: p, q, limit: 300 })}`));
      } catch (e: any) {
        toast.push(e?.message || "search failed", "danger");
      } finally {
        setSearchBusy(false);
      }
    },
    [toast]
  );

  useEffect(() => {
    if (mode.kind === "trash") loadTrash();
    if (mode.kind === "recent") loadRecent();
    if (mode.kind === "favorites") setSpecial(null);
    if (mode.kind === "analyze" && !special) loadAnalyze(modeRoot());
    if (mode.kind === "category") loadCategory(mode.cat);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode]);

  /* refresh sidebar category counts when root changes (browse modes only) */
  useEffect(() => {
    if (mode.kind === "browse") loadCatCounts();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode.kind, path]);

  /* ---------- derived browse list ---------- */
  const items = useMemo(() => {
    const raw: Item[] = data?.items ?? [];
    const visible = showHidden ? raw : raw.filter((i) => !i.name.startsWith("."));
    const q = searchInput.trim().toLowerCase();
    const filtered = q ? visible.filter((i) => i.name.toLowerCase().includes(q)) : visible;
    return sortItems(filtered, sort, sortDir);
  }, [data, showHidden, searchInput, sort, sortDir]);

  const shown: Item[] = useMemo(() => {
    if (mode.kind === "trash") return sortItems(special?.items ?? [], "date", -1);
    if (mode.kind === "favorites") {
      return [];
    }
    if (mode.kind === "browse") return items;
    if (mode.kind === "search") {
      return (special?.results ?? []).map((r: any) => ({
        name: r.name, type: r.dir ? "dir" : "file", size: r.size, mtime: r.mtime, mode: "", path: r.path,
      }));
    }
    if (mode.kind === "recent" || mode.kind === "category") {
      return (special?.files ?? []).map((r: any) => ({
        name: r.name, type: "file", size: r.size, mtime: r.mtime, mode: "", path: r.path,
      }));
    }
    if (mode.kind === "analyze") return [];
    return [];
  }, [mode, special, items]);

  const flatMode = mode.kind !== "browse" && mode.kind !== "favorites" && mode.kind !== "analyze" && mode.kind !== "trash";

  /* ---------- actions ---------- */
  const one = (it: Item) => (it as any).path || join(path, it.name);

  const openItem = (it: Item) => {
    const p = one(it);
    if (it.type === "dir") {
      navigate(p);
      return;
    }
    if (IMG_RE.test(it.name)) {
      setPreview({ kind: "image", item: it, path: p });
      return;
    }
    if (VIDEO_RE.test(it.name)) {
      setPlaying({ item: it, path: p, kind: "video" });
      return;
    }
    if (AUDIO_RE.test(it.name)) {
      setPlaying({ item: it, path: p, kind: "audio" });
      return;
    }
    api.get<any>(`/api/files/preview${qs({ path: p })}`)
      .then((r) => {
        if (r.encoding === "binary-refused") {
          toast.push("Binary file — preview not available", "info");
          return;
        }
        setPreview({ kind: "text", item: it, path: p, content: r.content, truncated: r.truncated });
      })
      .catch((e) => toast.push(e?.message || "preview failed", "danger"));
  };

  /* ---------- text editor (Files 2.0) ---------- */
  const startEdit = () => {
    if (!preview) return;
    if (preview.truncated) {
      toast.push("File is larger than the 64 KiB preview — editing only saves the shown part, so it stays read-only", "info");
      return;
    }
    setEditText(preview.content ?? "");
    setEditing(true);
  };

  const saveEdit = async () => {
    if (!preview) return;
    setSaving(true);
    try {
      await api.post("/api/files/write", { path: preview.path, content: editText });
      toast.push("Saved", "ok");
      setPreview({ ...preview, content: editText });
      setEditing(false);
      refresh();
    } catch (e: any) {
      toast.push(e?.message || "save failed", "danger");
    } finally {
      setSaving(false);
    }
  };

  const toggleSel = (it: Item, additive = true) => {
    const p = one(it);
    setSelection((s) => {
      const n = new Set(additive ? s : []);
      if (n.has(p)) n.delete(p);
      else n.add(p);
      return n;
    });
  };

  const selectAll = () => setSelection(new Set(shown.map(one)));

  const doMkdir = () =>
    setPrompt({
      title: "New folder",
      label: "Folder name",
      value: "",
      onOk: async (name) => {
        try {
          await api.post("/api/files/mkdir", { path: join(path, name) });
          toast.push(`Created ${name}`, "ok");
          load(path);
        } catch (e: any) {
          toast.push(e?.message || "mkdir failed", "danger");
        }
      },
    });

  const doRename = (it: Item) =>
    setPrompt({
      title: "Rename",
      label: "New name",
      value: it.name,
      onOk: async (name) => {
        if (name === it.name) return;
        try {
          await api.post("/api/files/rename", { path: one(it), new_name: name });
          toast.push(`Renamed to ${name}`, "ok");
          load(path);
        } catch (e: any) {
          toast.push(e?.message || "rename failed", "danger");
        }
      },
    });

  const doDelete = (paths: string[]) =>
    setConfirmBox({
      title: paths.length > 1 ? `Delete ${paths.length} items?` : `Delete "${baseName(paths[0] || "")}"?`,
      body: "Items are moved to trash — nothing is destroyed until you empty the trash.",
      danger: true,
      onOk: async () => {
        try {
          const r = await api.post<any>("/api/files/batch", { op: "delete", paths });
          toast.push(`Deleted ${r.done}/${r.total} (moved to trash)`, r.ok ? "ok" : "info");
          setSelection(new Set());
          refresh();
        } catch (e: any) {
          toast.push(e?.message || "delete failed", "danger");
        }
      },
    });

  const doChmod = (it: Item) =>
    setPrompt({
      title: "Permissions",
      label: "Mode (octal, e.g. 644)",
      value: it.mode?.replace(/^[-dlbcps]/, "") || "644",
      numeric: true,
      onOk: async (mode_) => {
        try {
          await api.post("/api/files/chmod", { path: one(it), mode: mode_ });
          toast.push(`chmod ${mode_} applied`, "ok");
          load(path);
        } catch (e: any) {
          toast.push(e?.message || "chmod failed", "danger");
        }
      },
    });

  const dispatchDest = (op: "copy" | "move", paths: string[], dest: string) => {
    setSelection(new Set());
    void startTransfer(op, paths, dest);
  };

  const askDest = (title: string, paths: string[], op: "copy" | "move") =>
    setDestBox({
      title,
      paths,
      onOk: (dest) => {
        if (clip?.op === "cut" && op === "move" && dest === path) setClip(null);
        dispatchDest(op, paths, dest);
      },
    });

  const doZip = (paths: string[]) =>
    setPrompt({
      title: "Compress to ZIP",
      label: "Archive name",
      value: `${baseName(paths[0] || "archive").replace(/\.[^.]+$/, "")}.zip`,
      onOk: async (name) => {
        try {
          const r = await api.post<any>("/api/files/compress", { paths, name });
          toast.push(`Created ${baseName(r.path)} (${r.entries} entries, ${bytes(r.size)})`, "ok");
          load(path);
        } catch (e: any) {
          toast.push(e?.message || "compress failed", "danger");
        }
      },
    });

  const doExtract = (it: Item) => {
    const p = one(it);
    const dest = join(path, baseName(p).replace(/\.(zip)$/i, "") + "-extracted");
    api
      .post<any>("/api/files/extract", { path: p, dest_dir: dest })
      .then((r) => {
        toast.push(`Extracted ${r.extracted} files into ${baseName(dest)}`, "ok");
        load(path);
      })
      .catch((e) => toast.push(e?.message || "extract failed", "danger"));
  };

  const askDestForPaste = () => {
    if (!clip) return;
    const op = clip.op === "copy" ? "copy" : "move";
    const paths = clip.paths;
    setDestBox({
      title: clip.op === "copy" ? `Paste ${paths.length} item(s) — copy` : `Paste ${paths.length} item(s) — move`,
      paths,
      onOk: (dest) => {
        if (clip.op === "cut") setClip(null);
        dispatchDest(op, paths, dest);
      },
    });
  };

  /* ---------- copy / move with live percent (server job polling) ---------- */
  const patchTransfer = (id: number, patch: Partial<{ pct: number; state: "run" | "ok" | "err"; detail?: string; msg?: string }>) =>
    setTransfers((t) => t.map((x) => (x.id === id ? { ...x, ...patch } : x)));

  const startTransfer = async (op: "copy" | "move", paths: string[], dest: string) => {
    if (!paths.length) return;
    const id = ++transferSeq.current;
    const label = paths.length === 1 ? baseName(paths[0]) : `${paths.length} items`;
    setTransfers((t) => [...t, { id, label, op, pct: 0, state: "run", detail: "starting..." }]);
    setTransferOpen(true);
    const poll = async (jobId: string) => {
      try {
        const j = await api.get<any>(`/api/files/transfer/${encodeURIComponent(jobId)}`);
        const detail = j.total_bytes > 0
          ? `${bytes(j.done_bytes)} of ${bytes(j.total_bytes)}${j.current ? ` - ${j.current}` : ""}`
          : j.current ? `working on ${j.current}...` : undefined;
        if (j.status === "running") {
          patchTransfer(id, { pct: j.pct ?? 0, state: "run", detail });
          transferTimers.current.push(window.setTimeout(() => void poll(jobId), 500));
          return;
        }
        if (j.status === "error") {
          patchTransfer(id, { pct: j.pct ?? 0, state: "err", detail, msg: j.error || `${op} failed` });
          toast.push(j.error || `${op} failed`, "danger");
          refreshRef.current();
          return;
        }
        const results: any[] = j.results || [];
        const ok = results.filter((r) => r.ok).length;
        const total = j.total_items || paths.length;
        const failMsg = results.find((r) => !r.ok)?.error;
        patchTransfer(id, { pct: 100, state: ok > 0 ? "ok" : "err", detail: `${ok}/${total} item(s)`, msg: ok === total ? undefined : failMsg });
        toast.push(`${op === "copy" ? "Copied" : "Moved"} ${ok}/${total}`, ok === total ? "ok" : "info");
        refreshRef.current();
      } catch (e: any) {
        patchTransfer(id, { state: "err", msg: e?.message || "progress lost" });
      }
    };
    try {
      const job = await api.post<any>("/api/files/transfer", { op, paths, dest_dir: dest });
      void poll(job.id);
    } catch (e: any) {
      patchTransfer(id, { state: "err", msg: e?.message || `${op} failed` });
      toast.push(e?.message || `${op} failed`, "danger");
    }
  };

  const downloadItem = (it: Item) => {
    const a = document.createElement("a");
    a.href = `/api/files/download${qs({ path: one(it) })}`;
    a.download = it.name;
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  const downloadZipOfSelection = async (paths: string[]) => {
    try {
      const name = `${baseName(path)}-selection-${Date.now().toString().slice(-6)}.zip`;
      const r = await api.post<any>("/api/files/compress", { paths, name });
      toast.push(`Zipped ${paths.length} items → ${baseName(r.path)}`, "ok");
      const a = document.createElement("a");
      a.href = `/api/files/download${qs({ path: r.path })}`;
      a.download = baseName(r.path);
      document.body.appendChild(a);
      a.click();
      a.remove();
      load(path);
    } catch (e: any) {
      toast.push(e?.message || "zip download failed", "danger");
    }
  };

  const showDetails = (it: Item) => {
    const p = one(it);
    setDetails({
      name: it.name,
      rows: [
        ["Type", it.type],
        ["Size", it.type === "dir" ? "—" : bytes(it.size)],
        ["Modified", epoch(it.mtime)],
        ["Permissions", it.mode || "—"],
        ["Owner", it.owner ? `${it.owner}:${it.group ?? ""}` : "—"],
        ["Path", <span className="break-all font-mono text-[11px]">{p}</span>],
      ],
    });
  };

  /* ---------- uploads (XHR → real progress) ---------- */
  const uploadFiles = (files: FileList | File[]) => {
    const list = Array.from(files);
    list.forEach((f) => {
      const id = ++uploadSeq.current;
      setUploads((u) => [...u, { id, name: f.name, pct: 0, state: "run" }]);
      const xhr = new XMLHttpRequest();
      const fd = new FormData();
      fd.append("file", f);
      xhr.open("POST", `/api/files/upload${qs({ path })}`);
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) {
          const pctv = Math.round((e.loaded / e.total) * 100);
          setUploads((u) => u.map((x) => (x.id === id ? { ...x, pct: pctv } : x)));
        }
      };
      xhr.onload = () => {
        const ok = xhr.status >= 200 && xhr.status < 300;
        let msg = "";
        try {
          const b = JSON.parse(xhr.responseText || "{}");
          msg = ok ? "" : b?.detail || `HTTP ${xhr.status}`;
        } catch {
          msg = `HTTP ${xhr.status}`;
        }
        setUploads((u) => u.map((x) => (x.id === id ? { ...x, pct: 100, state: ok ? "ok" : "err", msg } : x)));
        if (ok) load(path);
      };
      xhr.onerror = () => setUploads((u) => u.map((x) => (x.id === id ? { ...x, state: "err", msg: "network error" } : x)));
      xhr.send(fd);
    });
  };

  useEffect(() => { refreshRef.current = refresh; }, [refresh]);

  /* ---------- keyboard shortcuts ---------- */
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a" && shown.length) {
        e.preventDefault();
        selectAll();
      } else if (e.key === "Delete" && selection.size > 0 && mode.kind === "browse") {
        doDelete([...selection]);
      } else if (e.key === "F2" && selection.size === 1 && mode.kind === "browse") {
        const it = items.find((i) => one(i) === [...selection][0]);
        if (it) doRename(it);
      } else if (e.key === "Escape") {
        setSelection(new Set());
        setMenu(null);
        setSheet(null);
        setMoreMenu(false);
        setSortMenu(false);
      }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shown, selection, mode, items, path]);

  /* ---------- context menu on desktop ---------- */
  const onItemContextMenu = (e: React.MouseEvent, it: Item) => {
    if (isMobile) return;
    e.preventDefault();
    if (!selection.has(one(it))) setSelection(new Set([one(it)]));
    setMenu({ x: Math.min(e.clientX, window.innerWidth - 220), y: Math.min(e.clientY, window.innerHeight - 330), item: it });
  };

  useEffect(() => {
    if (!menu) return;
    const h = () => setMenu(null);
    window.addEventListener("click", h);
    return () => window.removeEventListener("click", h);
  }, [menu]);

  /* ====================================================== render pieces == */

  const menuActions = (it: Item, close: () => void) => {
    const isFav = favorites.includes(one(it));
    const acts: { icon: string; label: string; onClick: () => void; danger?: boolean }[] = [
      ...(it.type === "dir" ? [{ icon: "folder", label: "Open", onClick: () => navigate(one(it)) }] : []),
      { icon: "download", label: "Download", onClick: () => downloadItem(it) },
      { icon: "copy", label: "Copy", onClick: () => { setClip({ op: "copy", paths: [one(it)] }); toast.push("Copied to clipboard", "ok"); } },
      { icon: "scissors", label: "Cut", onClick: () => { setClip({ op: "cut", paths: [one(it)] }); toast.push("Cut — paste to move", "ok"); } },
      { icon: "edit", label: "Rename", onClick: () => doRename(it) },
      { icon: "lock", label: "Permissions", onClick: () => doChmod(it) },
      ...(it.type === "dir"
        ? [{ icon: isFav ? "star" : "pin", label: isFav ? "Unpin" : "Pin to sidebar", onClick: () => toggleFav(one(it)) }]
        : []),
      ...(ARCHIVE_RE.test(it.name) ? [{ icon: "archive", label: "Extract here", onClick: () => doExtract(it) }] : []),
      { icon: "info", label: "Details", onClick: () => showDetails(it) },
      { icon: "trash", label: "Delete", danger: true, onClick: () => doDelete([one(it)]) },
    ];
    return acts.map((a) => (
      <button
        key={a.label}
        className={cn(
          "flex w-full items-center gap-2.5 rounded-lg px-3 py-2.5 text-left text-[12.5px] transition-colors active:bg-white/[0.06]",
          a.danger ? "text-danger hover:bg-danger/10" : "text-slate-300 hover:bg-white/[0.05]"
        )}
        onClick={() => {
          close();
          a.onClick();
        }}
      >
        <Icon name={a.icon} size={15} className={a.danger ? "" : "text-slate-500"} />
        {a.label}
      </button>
    ));
  };

  /* ---- file area content by mode ---- */
  const specialHeader = () => {
    if (mode.kind === "search")
      return { title: `Search: "${mode.q}"`, sub: `${special?.results?.length ?? 0} results in ${special?.root ?? mode.path}${special?.truncated ? " (more matched — refine the query)" : ""}` };
    if (mode.kind === "recent") return { title: "Recent files", sub: `${special?.files?.length ?? 0} newest under ${special?.root ?? ""}` };
    if (mode.kind === "trash") return { title: "Trash", sub: `${special?.items?.length ?? 0} items — ${special?.trash ?? ""}` };
    if (mode.kind === "favorites") return { title: "Pinned folders", sub: `${favorites.length} shortcuts` };
    if (mode.kind === "analyze") return { title: "Storage analyzer", sub: special?.path ?? modeRoot() };
    if (mode.kind === "category") {
      const c = CATS.find((x) => x.id === mode.cat);
      return { title: `${c?.label ?? mode.cat}`, sub: `${special?.total_seen ?? 0} files under ${special?.root ?? ""}` };
    }
    return { title: "", sub: "" };
  };

  /* ---- storage analyzer ---- */
  const Analyzer = () => {
    const a = special;
    if (!a) return <div className="p-8"><Spinner /></div>;
    const cats = a.categories as Record<string, { count: number; size: number }>;
    const order = ["images", "videos", "audio", "documents", "archives", "other"];
    const total = Math.max(1, order.reduce((s, k) => s + (cats[k]?.size || 0), 0));
    const colors: Record<string, string> = {
      images: "bg-emerald-500/80", videos: "bg-indigo-500/80", audio: "bg-fuchsia-500/80",
      documents: "bg-sky-500/80", archives: "bg-warn/80", other: "bg-slate-500/70",
    };
    return (
      <div className="space-y-4 p-3 md:p-4">
        <div className="flex flex-wrap items-center gap-2">
          {roots.map((r) => (
            <Chip key={r} icon="disk" label={r} active={a.path === r} onClick={() => loadAnalyze(r)} />
          ))}
          <span className="flex-1" />
          <Badge tone={a.truncated ? "warn" : "muted"}>{a.truncated ? "large tree — partial scan" : `${a.scanned} entries scanned`}</Badge>
        </div>
        <div className="panel p-4">
          <div className="flex h-4 w-full overflow-hidden rounded-full">
            {order.map((k) =>
              cats[k]?.size ? <div key={k} className={colors[k]} style={{ width: `${(cats[k].size / total) * 100}%` }} /> : null
            )}
          </div>
          <div className="mt-3 grid grid-cols-2 gap-2 md:grid-cols-3">
            {order.map((k) => (
              <div key={k} className="flex items-center gap-2 text-[12px]">
                <i className={cn("h-2.5 w-2.5 shrink-0 rounded-full", colors[k])} />
                <span className="capitalize text-slate-400">{k}</span>
                <span className="ml-auto text-slate-200">{bytes(cats[k]?.size || 0)}</span>
                <span className="text-2xs text-slate-600">×{cats[k]?.count || 0}</span>
              </div>
            ))}
          </div>
        </div>
        <div className="panel overflow-hidden">
          <div className="border-b border-white/[0.06] px-4 py-2.5 text-[12px] font-medium text-slate-300">
            What is using the space — top {a.children.length}
          </div>
          {a.children.map((c: any) => (
            <button
              key={c.path}
              className="flex w-full items-center gap-3 px-4 py-2.5 text-left hover:bg-white/[0.03]"
              onClick={() => {
                if (c.type === "dir") { loadAnalyze(c.path); }
                else downloadItem({ name: c.name, type: "file", size: c.size, mtime: 0, mode: "" } as Item);
              }}
            >
              <Icon name={c.type === "dir" ? "folder" : extIcon(c.name, "file")} size={16} className={c.type === "dir" ? "text-accent/80" : "text-slate-500"} />
              <span className="min-w-0 flex-1 truncate text-[12.5px] text-slate-200">{c.name}</span>
              <div className="hidden w-40 md:block">
                <Meter value={(c.size / Math.max(1, a.children[0]?.size || 1)) * 100} tone="accent" height={4} />
              </div>
              <span className="w-20 text-right text-2xs text-slate-400">{bytes(c.size)}</span>
            </button>
          ))}
        </div>
        <div className="text-2xs text-slate-600">
          Free on this filesystem: {bytes(a.free_bytes)} — click a folder to drill down.
        </div>
      </div>
    );
  };

  /* ---- favorites view ---- */
  const Favorites = () => (
    <div className="p-3 md:p-4">
      {favorites.length === 0 ? (
        <Empty icon="pin">No pinned folders yet — long-press (mobile) or right-click (desktop) a folder and choose “Pin to sidebar”.</Empty>
      ) : (
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
          {favorites.map((f) => (
            <div key={f} className="group flex items-center gap-2 rounded-xl border border-white/[0.06] bg-ink-900/70 p-3 hover:border-white/[0.12]">
              <Icon name="folder" size={16} className="shrink-0 text-accent/80" />
              <button className="min-w-0 flex-1 text-left" onClick={() => navigate(f)}>
                <div className="truncate text-[12.5px] text-slate-200">{baseName(f)}</div>
                <div className="truncate font-mono text-[10px] text-slate-600">{f}</div>
              </button>
              <button className="shrink-0 rounded-lg p-1.5 text-slate-600 hover:text-danger" title="Unpin" onClick={() => toggleFav(f)}>
                <Icon name="close" size={13} />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );

  /* ---- trash view ---- */
  const Trash = () => {
    const t = special;
    if (!t) return <div className="p-8"><Spinner /></div>;
    return (
      <div className="space-y-3 p-3 md:p-4">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="muted">{t.trash}</Badge>
          <span className="flex-1" />
          <TBtn icon="trash" label="Empty trash" tone="danger" onClick={() =>
            setConfirmBox({
              title: "Empty trash?",
              body: `${t.items.length} items will be destroyed permanently. This cannot be undone.`,
              danger: true,
              onOk: async () => {
                try {
                  const r = await api.post<any>("/api/files/trash/empty");
                  toast.push(`Trash emptied (${r.removed} items)`, "ok");
                  loadTrash();
                } catch (e: any) {
                  toast.push(e?.message || "failed", "danger");
                }
              },
            })
          } />
        </div>
        {t.items.length === 0 ? (
          <Empty icon="trash">Trash is empty.</Empty>
        ) : (
          <div className="panel overflow-hidden">
            {t.items.map((it: any) => (
              <div key={it.name} className="flex items-center gap-2.5 border-b border-white/[0.04] px-3 py-2.5 last:border-0">
                <Icon name={it.type === "dir" ? "folder" : "file"} size={16} className={it.type === "dir" ? "text-accent/80" : "text-slate-500"} />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[12.5px] text-slate-200">{it.name.replace(/^\d{8}-\d{6}-[0-9a-f]{6}-/, "")}</div>
                  <div className="truncate font-mono text-[10px] text-slate-600">{it.name}</div>
                </div>
                <span className="hidden text-2xs text-slate-600 sm:block">{epoch(it.mtime)}</span>
                <TBtn icon="restart" label="Restore" onClick={() =>
                  setDestBox({
                    title: `Restore "${it.name.replace(/^\d{8}-\d{6}-[0-9a-f]{6}-/, "")}" to…`,
                    paths: [],
                    onOk: async (dest) => {
                      try {
                        await api.post("/api/files/trash/restore", { name: it.name, dest_dir: dest });
                        toast.push("Restored", "ok");
                        loadTrash();
                      } catch (e: any) {
                        toast.push(e?.message || "restore failed", "danger");
                      }
                    },
                  })
                } />
                <TBtn icon="x" label="Delete" tone="danger" onClick={() =>
                  setConfirmBox({
                    title: "Destroy this item?",
                    body: `"${it.name}" will be permanently deleted.`,
                    danger: true,
                    onOk: async () => {
                      try {
                        await api.post("/api/files/trash/delete", { name: it.name });
                        toast.push("Destroyed", "ok");
                        loadTrash();
                      } catch (e: any) {
                        toast.push(e?.message || "failed", "danger");
                      }
                    },
                  })
                } />
              </div>
            ))}
          </div>
        )}
      </div>
    );
  };

  /* ============================================================ layout == */

  const sidebar = (
    <div className="hidden w-56 shrink-0 flex-col gap-4 lg:flex">
      <div>
        <div className="label mb-1.5 px-1">Storage</div>
        <div className="space-y-1">
          {roots.map((r) => (
            <button
              key={r}
              className={cn(
                "flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12.5px] transition-colors",
                mode.kind === "browse" && path.startsWith(r) ? "bg-white/[0.06] text-slate-100" : "text-slate-400 hover:bg-white/[0.03]"
              )}
              onClick={() => navigate(r)}
            >
              <Icon name="disk" size={15} className={mode.kind === "browse" && path.startsWith(r) ? "text-accent" : ""} />
              <span className="min-w-0 flex-1 truncate font-mono text-[11.5px]">{r}</span>
            </button>
          ))}
        </div>
      </div>
      <div>
        <div className="label mb-1.5 px-1">Quick access</div>
        <div className="space-y-0.5">
          {[
            { id: "recent", icon: "clock", label: "Recent" },
            { id: "favorites", icon: "star", label: "Pinned" },
            { id: "trash", icon: "trash", label: "Trash" },
            { id: "analyze", icon: "chart", label: "Storage analyzer" },
          ].map((q) => (
            <button
              key={q.id}
              className={cn(
                "flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12.5px] transition-colors",
                mode.kind === q.id ? "bg-white/[0.06] text-slate-100" : "text-slate-400 hover:bg-white/[0.03]"
              )}
              onClick={() => setMode({ kind: q.id } as Mode)}
            >
              <Icon name={q.icon} size={15} className={mode.kind === q.id ? "text-accent" : ""} />
              {q.label}
            </button>
          ))}
        </div>
      </div>
      <div>
        <div className="label mb-1.5 px-1">Categories</div>
        <div className="space-y-0.5">
          {CATS.map((c) => (
            <button
              key={c.id}
              className={cn(
                "flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12.5px] transition-colors",
                mode.kind === "category" && mode.cat === c.id ? "bg-white/[0.06] text-slate-100" : "text-slate-400 hover:bg-white/[0.03]"
              )}
              onClick={() => setMode({ kind: "category", cat: c.id })}
            >
              <Icon name={c.icon} size={15} className={mode.kind === "category" && mode.cat === c.id ? "text-accent" : TYPE_COLOR[c.id === "images" ? "image" : c.id === "videos" ? "film" : c.id === "audio" ? "music" : c.id === "documents" ? "doc" : "zip"]} />
              <span className="flex-1">{c.label}</span>
              {catCounts?.[c.id] && <span className="text-2xs text-slate-600">{catCounts[c.id].count}</span>}
            </button>
          ))}
        </div>
      </div>
      {favorites.length > 0 && (
        <div>
          <div className="label mb-1.5 px-1">Pinned folders</div>
          <div className="space-y-0.5">
            {favorites.slice(0, 8).map((f) => (
              <button key={f} className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12.5px] text-slate-400 hover:bg-white/[0.03]" onClick={() => navigate(f)} title={f}>
                <Icon name="pin" size={15} />
                <span className="min-w-0 flex-1 truncate">{baseName(f)}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );

  const chips = (
    <div className="fm-scrollx flex items-center gap-1.5 overflow-x-auto pb-0.5 lg:hidden">
      {roots.map((r) => (
        <Chip key={r} icon="disk" label={r} active={mode.kind === "browse" && path.startsWith(r)} onClick={() => navigate(r)} />
      ))}
      <Chip icon="clock" label="Recent" active={mode.kind === "recent"} onClick={() => setMode({ kind: "recent" })} />
      <Chip icon="star" label="Pinned" active={mode.kind === "favorites"} onClick={() => setMode({ kind: "favorites" })} />
      <Chip icon="trash" label="Trash" active={mode.kind === "trash"} onClick={() => setMode({ kind: "trash" })} />
      <Chip icon="chart" label="Analyzer" active={mode.kind === "analyze"} onClick={() => setMode({ kind: "analyze" })} />
      {CATS.map((c) => (
        <Chip key={c.id} icon={c.icon} label={c.label} active={mode.kind === "category" && mode.cat === c.id} onClick={() => setMode({ kind: "category", cat: c.id })} />
      ))}
    </div>
  );

  const toolbar = (
    <div className="sticky top-0 z-20 -mx-4 space-y-2 border-b border-white/[0.06] bg-ink-950/85 px-4 pb-2.5 pt-2 backdrop-blur-xl lg:-mx-5 lg:px-5">
      <div className="flex items-center gap-1.5">
        <TBtn icon="back" onClick={() => history.back()} title="Back" className="!px-2" />
        <TBtn icon="up" onClick={() => navigate(parentOf(path))} title="Parent folder" className="!px-2" />
        {mode.kind === "browse" && !editingPath ? (
          <Breadcrumbs path={path} roots={roots} onNavigate={navigate} />
        ) : (
          <form
            className="flex min-w-0 flex-1 items-center"
            onSubmit={(e) => {
              e.preventDefault();
              setEditingPath(false);
              navigate(pathInput);
            }}
          >
            <input
              autoFocus
              className="field h-8 flex-1 py-0.5 font-mono text-[11.5px]"
              value={pathInput}
              onChange={(e) => setPathInput(e.target.value)}
              onKeyDown={(e) => e.key === "Escape" && setEditingPath(false)}
              placeholder="/absolute/path"
            />
          </form>
        )}
        <TBtn icon="edit" onClick={() => { setPathInput(path); setEditingPath((v) => !v); }} title="Edit path" className="!px-2" />
        <TBtn icon="refresh" onClick={refresh} title="Refresh" className="!px-2" />
      </div>
      <div className="flex items-center gap-1.5">
        <form
          className="relative min-w-0 flex-1"
          onSubmit={(e) => {
            e.preventDefault();
            const q = searchInput.trim();
            if (q) {
              setMode({ kind: "search", path, q });
              runSearch(path, q);
            }
          }}
        >
          <Icon name="search" size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-600" />
          <input
            className="field h-9 pl-8 pr-8 text-[12.5px]"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder={mode.kind === "browse" ? "Filter here — press Enter for deep search…" : "Search current folder…"}
          />
          {searchInput && (
            <button type="button" className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full p-1 text-slate-500 hover:text-slate-200" onClick={() => { setSearchInput(""); if (mode.kind !== "browse") { setMode({ kind: "browse" }); setSpecial(null); load(path); } }}>
              <Icon name="close" size={12} />
            </button>
          )}
        </form>
        <div className="relative">
          <TBtn icon="sort" onClick={() => { setSortMenu((v) => !v); setMoreMenu(false); }} title="Sort" className="!px-2" />
          {sortMenu && (
            <div className="panel absolute right-0 top-10 z-30 w-52 animate-slideUp p-1.5">
              {[
                { id: "name", label: "Name" },
                { id: "size", label: "Size" },
                { id: "date", label: "Date" },
                { id: "type", label: "Type" },
              ].map((o) => (
                <button
                  key={o.id}
                  className={cn("flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-[12.5px]", sort === o.id ? "bg-white/[0.06] text-slate-100" : "text-slate-400 hover:bg-white/[0.04]")}
                  onClick={() => { setSort(o.id); setSortMenu(false); }}
                >
                  <Icon name={o.id === "name" ? "listview" : o.id === "size" ? "database" : o.id === "date" ? "clock" : "file"} size={13} />
                  {o.label}
                  {sort === o.id && (
                    <button className="ml-auto rounded p-0.5 text-accent" onClick={(e) => { e.stopPropagation(); setSortDir((d) => (d === 1 ? -1 : 1)); }}>
                      <Icon name="chevron" size={12} className={sortDir === 1 ? "" : "rotate-180"} />
                    </button>
                  )}
                </button>
              ))}
            </div>
          )}
        </div>
        <TBtn icon={view === "grid" ? "listview" : "grid"} onClick={() => setView(view === "grid" ? "list" : "grid")} title={view === "grid" ? "List view" : "Grid view"} className="!px-2" />
        <TBtn icon={showHidden ? "eyeoff" : "eye"} onClick={() => setShowHidden((v) => !v)} title="Hidden files" active={showHidden} className="!px-2" />
        {clip && (
          <TBtn icon="paste" onClick={askDestForPaste} title={`Paste ${clip.paths.length} item(s)`} active className="!px-2" />
        )}
        <div className="relative">
          <TBtn icon="plus" label="New" tone="primary" onClick={() => { setMoreMenu((v) => !v); setSortMenu(false); }} title="Create / add" />
          {moreMenu && (
            <div className="panel absolute right-0 top-10 z-30 w-56 animate-slideUp p-1.5">
              <button className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2.5 text-left text-[12.5px] text-slate-300 hover:bg-white/[0.05]" onClick={() => { setMoreMenu(false); doMkdir(); }}>
                <Icon name="folderplus" size={15} className="text-slate-500" /> New folder
              </button>
              <button className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2.5 text-left text-[12.5px] text-slate-300 hover:bg-white/[0.05]" onClick={() => { setMoreMenu(false); uploadRef.current?.click(); }}>
                <Icon name="upload" size={15} className="text-slate-500" /> Upload files
              </button>
              <button className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2.5 text-left text-[12.5px] text-slate-300 hover:bg-white/[0.05]" onClick={() => { setMoreMenu(false); if (selection.size) doZip([...selection]); else toast.push("Select items first", "info"); }}>
                <Icon name="zip" size={15} className="text-slate-500" /> Compress selection
              </button>
              <div className="my-1 border-t border-white/[0.06]" />
              <button className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2.5 text-left text-[12.5px] text-slate-300 hover:bg-white/[0.05]" onClick={() => { setMoreMenu(false); if (shown.length) selectAll(); }}>
                <Icon name="check" size={15} className="text-slate-500" /> Select all
              </button>
              <button className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2.5 text-left text-[12.5px] text-slate-300 hover:bg-white/[0.05]" onClick={() => { setMoreMenu(false); setMode({ kind: "analyze" }); }}>
                <Icon name="chart" size={15} className="text-slate-500" /> Storage analyzer
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );

  /* ---------- main render ---------- */
  const sh = specialHeader();
  const subtitle =
    mode.kind === "browse"
      ? data?.error
        ? data.error
        : `${items.length} items · free ${bytes(data?.free_bytes)}${data?.via === "helper" ? " · privileged view" : ""}`
      : sh.sub;

  return (
    <div className="fm-root -mx-4 -my-4 lg:-mx-5 lg:-my-5" onClick={() => setMoreMenu(false)}>
      <div className="flex gap-4 px-4 lg:px-5">
        {sidebar}
        <div className="min-w-0 flex-1 pb-24">
          <Card
            title={
              mode.kind === "browse" ? (
                "File manager"
              ) : (
                <span className="flex items-center gap-2">
                  <button className="rounded-md p-1 text-slate-400 hover:bg-white/[0.06] hover:text-slate-100" onClick={() => { setMode({ kind: "browse" }); setSpecial(null); load(path); }}>
                    <Icon name="back" size={14} />
                  </button>
                  {sh.title}
                </span>
              )
            }
            subtitle={subtitle}
            icon={mode.kind === "browse" ? "folder" : mode.kind === "analyze" ? "chart" : mode.kind === "trash" ? "trash" : "search"}
          >
            <div className="space-y-2">
              {chips}
              {mode.kind === "browse" && data?.error && <ErrorNote>{data.error}</ErrorNote>}
              {mode.kind === "browse" && err && <ErrorNote>{err}</ErrorNote>}
            </div>
          </Card>

          <div className="mt-3">{toolbar}</div>

          {/* ---------- file area ---------- */}
          <div className="fm-area mt-3">
            {(loading || specialBusy || searchBusy) && (
              <div className="flex items-center justify-center gap-2 py-10 text-[12px] text-slate-500">
                <Spinner /> {mode.kind === "analyze" ? "Scanning (this can take a few seconds)…" : "Loading…"}
              </div>
            )}

            {!loading && !specialBusy && mode.kind === "analyze" && <Analyzer />}
            {!specialBusy && mode.kind === "favorites" && <Favorites />}
            {!specialBusy && mode.kind === "trash" && <Trash />}

            {!loading && !specialBusy && !searchBusy && (mode.kind === "browse" || flatMode) && (
              <>
                {shown.length === 0 ? (
                  <Empty icon={mode.kind === "search" ? "search" : "folder"}>
                    {mode.kind === "search"
                      ? special?.results?.length === 0
                        ? `Nothing matched "${(mode as any).q}" under ${(mode as any).path}.`
                        : "No items."
                      : mode.kind === "browse" && searchInput
                      ? `Nothing here matches "${searchInput}". Press Enter to deep-search the whole tree.`
                      : "Empty directory or not readable."}
                  </Empty>
                ) : view === "grid" ? (
                  <div className={cn("grid gap-2", flatMode ? "grid-cols-3 sm:grid-cols-4 md:grid-cols-6 xl:grid-cols-8" : "grid-cols-3 sm:grid-cols-4 md:grid-cols-6 xl:grid-cols-8")}>
                    {shown.map((it) => {
                      const p = one(it);
                      return (
                        <Tile
                          key={p}
                          it={it}
                          p={p}
                          sel={selection.has(p)}
                          isMobile={isMobile}
                          onOpen={() => openItem(it)}
                          onSelectOne={() => setSelection(new Set([p]))}
                          onToggle={() => toggleSel(it)}
                          onSheet={() => { if (!selection.has(p)) setSelection(new Set([p])); setSheet(it); }}
                          onMenu={(e) => onItemContextMenu(e, it)}
                        />
                      );
                    })}
                  </div>
                ) : (
                  <div className="panel overflow-hidden">
                    <div className="hidden items-center gap-2.5 border-b border-white/[0.06] px-3 py-1.5 text-2xs uppercase tracking-wider text-slate-600 md:flex">
                      <span className="w-7" />
                      <span className="min-w-0 flex-1">Name</span>
                      <span className="w-24 text-right">Size</span>
                      <span className="hidden w-28 text-right sm:block">Modified</span>
                      <span className="hidden w-20 text-right lg:block">Mode</span>
                      <span className="hidden w-16 text-right xl:block">Owner</span>
                      <span className="w-14" />
                    </div>
                    {shown.map((it) => {
                      const p = one(it);
                      return (
                        <Row
                          key={p}
                          it={it}
                          p={p}
                          sel={selection.has(p)}
                          isMobile={isMobile}
                          flat={flatMode}
                          onOpen={() => openItem(it)}
                          onSelectOne={() => setSelection(new Set([p]))}
                          onToggle={() => toggleSel(it)}
                          onSheet={() => { if (!selection.has(p)) setSelection(new Set([p])); setSheet(it); }}
                          onMenu={(e) => onItemContextMenu(e, it)}
                          onDownload={() => downloadItem(it)}
                        />
                      );
                    })}
                  </div>
                )}
                {(mode.kind === "search" || mode.kind === "category" || mode.kind === "recent") && special?.truncated && (
                  <div className="mt-3 text-center text-2xs text-warn/80">Result list truncated — large tree. Refine your search or scan a smaller folder.</div>
                )}
                {flatMode && (
                  <div className="mt-3 text-center text-2xs text-slate-600">
                    Tap a file to open it · long-press for actions · {shown.length} shown
                  </div>
                )}
              </>
            )}

            {mode.kind === "browse" && !loading && items.length > 0 && !flatMode && (
              <div className="mt-3 text-center text-2xs text-slate-600">
                {isMobile ? "Tap to open · long-press for actions" : "Click to select · double-click to open · right-click for actions · Del / F2 / Ctrl+A work"}
                {" · "}
                Trash: {trashPath || "—"}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* ---------- floating selection bar ---------- */}
      {selection.size > 0 && (
        <div className="fixed inset-x-3 bottom-3 z-40 mx-auto flex max-w-3xl animate-slideUp flex-wrap items-center gap-1.5 rounded-2xl border border-white/[0.1] bg-ink-850/95 px-3 py-2 shadow-panel backdrop-blur-xl">
          <Badge tone="info">{selection.size} selected</Badge>
          <span className="flex-1" />
          <TBtn icon="check" label="All" onClick={selectAll} title="Select all" />
          <TBtn icon="copy" label="Copy" onClick={() => { setClip({ op: "copy", paths: [...selection] }); toast.push(`${selection.size} copied — use Paste`, "ok"); }} />
          <TBtn icon="scissors" label="Cut" onClick={() => { setClip({ op: "cut", paths: [...selection] }); toast.push(`${selection.size} cut — use Paste to move`, "ok"); }} />
          <TBtn icon="move" label="Move" onClick={() => askDest("Move items to…", [...selection], "move")} />
          <TBtn icon="zip" label="ZIP" onClick={() => doZip([...selection])} />
          <TBtn icon="download" label="Get" onClick={() => {
            const paths = [...selection];
            if (paths.length === 1) {
              const it = shown.find((x) => one(x) === paths[0]);
              if (it) downloadItem(it);
            } else downloadZipOfSelection(paths);
          }} title="Download (ZIP for multi)" />
          <TBtn icon="trash" onClick={() => doDelete([...selection])} tone="danger" title="Delete selection" />
          <TBtn icon="close" onClick={() => setSelection(new Set())} title="Clear selection" />
        </div>
      )}

      {/* ---------- context menu (desktop) ---------- */}
      {menu && (
        <div
          className="panel fixed z-50 w-56 animate-fadeIn overflow-hidden p-1.5"
          style={{ left: menu.x, top: menu.y }}
          onClick={(e) => e.stopPropagation()}
        >
          <div className="truncate border-b border-white/[0.06] px-3 py-2 text-[11px] text-slate-500">{menu.item.name}</div>
          {menuActions(menu.item, () => setMenu(null))}
        </div>
      )}

      {/* ---------- bottom action sheet (mobile) ---------- */}
      {sheet && (
        <div className="fixed inset-0 z-50 flex flex-col justify-end bg-black/60 backdrop-blur-[2px]" onClick={() => setSheet(null)}>
          <div
            className="fm-sheet mx-auto w-full max-w-md rounded-t-2xl border border-b-0 border-white/[0.1] bg-ink-900 p-3 pb-6"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-white/15" />
            <div className="mb-2 flex items-center gap-2 px-1">
              <Icon name={extIcon(sheet.name, sheet.type)} size={16} className={TYPE_COLOR[extIcon(sheet.name, sheet.type)]} />
              <span className="min-w-0 flex-1 truncate text-[13px] font-medium text-slate-100">{sheet.name}</span>
              <span className="text-2xs text-slate-600">{sheet.type === "dir" ? "Folder" : bytes(sheet.size)}</span>
            </div>
            <div className="grid grid-cols-1 gap-0.5">{menuActions(sheet, () => setSheet(null))}</div>
          </div>
        </div>
      )}

      {/* ---------- drag & drop overlay ---------- */}
      {dragOver && (
        <div className="pointer-events-none fixed inset-0 z-40 grid place-items-center bg-accent/5 backdrop-blur-[1px]">
          <div className="rounded-2xl border-2 border-dashed border-accent/50 bg-ink-900/90 px-8 py-6 text-center">
            <Icon name="upload" size={26} className="mx-auto mb-2 text-accent" />
            <div className="text-[13px] font-medium text-accent">Drop files to upload into {baseName(path)}</div>
          </div>
        </div>
      )}

      {/* ---------- transfers + uploads panel ---------- */}
      {(transfers.length > 0 || uploads.length > 0) && (
        <div className="fixed bottom-3 left-3 z-40 flex w-72 max-w-[calc(100vw-1.5rem)] flex-col gap-2">
          {transfers.length > 0 && (transferOpen ? (
            <div className="rounded-xl border border-white/[0.1] bg-ink-850/95 shadow-panel backdrop-blur-xl">
              <div className="flex items-center justify-between border-b border-white/[0.06] px-3 py-2">
                <span className="text-[12px] font-medium text-slate-200">Copy / Move</span>
                <div className="flex items-center gap-1">
                  <button className="rounded-md p-1 text-slate-500 hover:text-slate-200" title="Hide" onClick={() => setTransferOpen(false)}>
                    <Icon name="down" size={13} />
                  </button>
                  <button className="rounded-md p-1 text-slate-500 hover:text-danger" title="Clear finished" onClick={() => setTransfers((t) => t.filter((x) => x.state === "run"))}>
                    <Icon name="close" size={13} />
                  </button>
                </div>
              </div>
              <div className="max-h-56 space-y-2 overflow-y-auto p-3">
                {transfers.slice(-8).map((t) => (
                  <div key={t.id}>
                    <div className="flex items-center justify-between gap-2 text-[11.5px]">
                      <span className="min-w-0 truncate text-slate-300">
                        <span className="mr-1 text-slate-500">{t.op === "copy" ? "Copy" : "Move"}</span>
                        {t.label}
                      </span>
                      <span className={cn("shrink-0 text-2xs", t.state === "ok" ? "text-good" : t.state === "err" ? "text-danger" : "text-slate-500")}>
                        {t.state === "ok" ? "done" : t.state === "err" ? "failed" : `${t.pct}%`}
                      </span>
                    </div>
                    <Meter value={t.pct} tone={t.state === "err" ? "danger" : "accent"} height={3} />
                    {(t.msg || t.detail) && (
                      <div className={cn("mt-0.5 truncate text-2xs", t.state === "err" ? "text-danger/80" : "text-slate-500")}>
                        {t.msg || t.detail}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <button className="self-start rounded-full border border-white/[0.1] bg-ink-850/95 px-3 py-2 text-[12px] text-slate-300 shadow-panel" onClick={() => setTransferOpen(true)}>
              <Icon name="copy" size={13} className="mr-1 inline" />
              Copy / Move ({transfers.filter((t) => t.state === "run").length} active)
            </button>
          ))}
          {uploads.length > 0 && (uploadOpen ? (
            <div className="rounded-xl border border-white/[0.1] bg-ink-850/95 shadow-panel backdrop-blur-xl">
              <div className="flex items-center justify-between border-b border-white/[0.06] px-3 py-2">
                <span className="text-[12px] font-medium text-slate-200">Uploads</span>
                <div className="flex items-center gap-1">
                  <button className="rounded-md p-1 text-slate-500 hover:text-slate-200" title="Hide" onClick={() => setUploadOpen(false)}>
                    <Icon name="down" size={13} />
                  </button>
                  <button className="rounded-md p-1 text-slate-500 hover:text-danger" title="Clear list" onClick={() => setUploads([])}>
                    <Icon name="close" size={13} />
                  </button>
                </div>
              </div>
              <div className="max-h-56 space-y-2 overflow-y-auto p-3">
                {uploads.slice(-8).map((u) => (
                  <div key={u.id}>
                    <div className="flex items-center justify-between gap-2 text-[11.5px]">
                      <span className="min-w-0 truncate text-slate-300">{u.name}</span>
                      <span className={cn("shrink-0 text-2xs", u.state === "ok" ? "text-good" : u.state === "err" ? "text-danger" : "text-slate-500")}>
                        {u.state === "ok" ? "done" : u.state === "err" ? "failed" : `${u.pct}%`}
                      </span>
                    </div>
                    <Meter value={u.pct} tone={u.state === "err" ? "danger" : "accent"} height={3} />
                    {u.msg && <div className="mt-0.5 truncate text-2xs text-danger/80">{u.msg}</div>}
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <button className="self-start rounded-full border border-white/[0.1] bg-ink-850/95 px-3 py-2 text-[12px] text-slate-300 shadow-panel" onClick={() => setUploadOpen(true)}>
              <Icon name="upload" size={13} className="mr-1 inline" />
              Uploads ({uploads.filter((u) => u.state === "run").length} active)
            </button>
          ))}
        </div>
      )}

      {/* ---------- prompt dialog ---------- */}
      <Modal open={!!prompt} onClose={() => setPrompt(null)} title={prompt?.title ?? ""}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const v = prompt?.value.trim();
            if (!v) return;
            const onOk = prompt!.onOk;
            setPrompt(null);
            void onOk(v);
          }}
        >
          <label className="label mb-1.5 block">{prompt?.label}</label>
          <input
            autoFocus
            className="field"
            value={prompt?.value ?? ""}
            inputMode={prompt?.numeric ? "numeric" : "text"}
            onChange={(e) => setPrompt((p) => (p ? { ...p, value: e.target.value } : p))}
          />
          <div className="mt-4 flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setPrompt(null)}>Cancel</Button>
            <Button variant="primary" type="submit">OK</Button>
          </div>
        </form>
      </Modal>

      {/* ---------- confirm dialog ---------- */}
      <Modal open={!!confirmBox} onClose={() => setConfirmBox(null)} title={confirmBox?.title ?? ""}>
        <p className="text-[12.5px] leading-relaxed text-slate-400">{confirmBox?.body}</p>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmBox(null)}>Cancel</Button>
          <Button variant="danger" onClick={() => { const onOk = confirmBox!.onOk; setConfirmBox(null); void onOk(); }}>
            Confirm
          </Button>
        </div>
      </Modal>

      {/* ---------- destination picker ---------- */}
      <Modal open={!!destBox} onClose={() => setDestBox(null)} title={destBox?.title ?? ""}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const v = (document.getElementById("fm-dest-input") as HTMLInputElement)?.value.trim();
            if (!v) return;
            const onOk = destBox!.onOk;
            setDestBox(null);
            void onOk(v);
          }}
        >
          <label className="label mb-1.5 block">Destination directory (absolute path)</label>
          <input id="fm-dest-input" autoFocus className="field font-mono text-[12px]" defaultValue={path} />
          <div className="mt-2 flex flex-wrap gap-1.5">
            {roots.map((r) => (
              <button
                key={r}
                type="button"
                className="rounded-full border border-white/[0.08] bg-ink-800 px-2.5 py-1 font-mono text-[11px] text-slate-400 hover:border-accent/40 hover:text-accent"
                onClick={() => { (document.getElementById("fm-dest-input") as HTMLInputElement).value = r; }}
              >
                {r}
              </button>
            ))}
            <button
              type="button"
              className="rounded-full border border-white/[0.08] bg-ink-800 px-2.5 py-1 text-[11px] text-slate-400 hover:border-accent/40 hover:text-accent"
              onClick={() => { (document.getElementById("fm-dest-input") as HTMLInputElement).value = parentOf(path); }}
            >
              ↑ parent ({parentOf(path)})
            </button>
            {favorites.map((f) => (
              <button
                key={f}
                type="button"
                className="rounded-full border border-white/[0.08] bg-ink-800 px-2.5 py-1 font-mono text-[11px] text-slate-400 hover:border-accent/40 hover:text-accent"
                onClick={() => { (document.getElementById("fm-dest-input") as HTMLInputElement).value = f; }}
              >
                ★ {baseName(f)}
              </button>
            ))}
          </div>
          <div className="mt-4 flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setDestBox(null)}>Cancel</Button>
            <Button variant="primary" type="submit">Go</Button>
          </div>
        </form>
      </Modal>

      {/* ---------- details dialog ---------- */}
      <Modal open={!!details} onClose={() => setDetails(null)} title={details?.name ?? ""}>
        <KeyValue rows={details?.rows ?? []} />
      </Modal>

      {/* ---------- preview modal ---------- */}
      <Modal open={!!preview} onClose={() => { setPreview(null); setEditing(false); }} title={preview?.item?.name} wide>
        {preview?.kind === "image" && (
          <img src={`/api/files/raw${qs({ path: preview.path })}`} alt={preview.item.name} className="mx-auto max-h-[60vh] w-auto rounded-lg" />
        )}
        {preview?.kind === "text" && !editing && (
          <pre className="max-h-[60vh] overflow-auto rounded-lg bg-ink-950 p-3 font-mono text-[11px] leading-relaxed text-slate-300">
            {preview.content}
            {preview.truncated && "\n… (truncated at 64 KiB)"}
          </pre>
        )}
        {preview?.kind === "text" && editing && (
          <textarea
            value={editText}
            onChange={(e) => setEditText(e.target.value)}
            spellCheck={false}
            className="h-[55vh] w-full resize-y rounded-lg border border-white/[0.08] bg-ink-950 p-3 font-mono text-[11.5px] leading-relaxed text-slate-200 outline-none focus:border-accent/40"
          />
        )}
        <div className="mt-3 flex flex-wrap justify-end gap-2">
          {preview?.kind === "text" && !editing && !preview.truncated && (
            <Button variant="ghost" onClick={startEdit}>
              <Icon name="edit" size={13} /> Edit
            </Button>
          )}
          {editing && (
            <>
              <Button variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
              <Button variant="primary" onClick={saveEdit} disabled={saving}>
                {saving ? <Spinner /> : <Icon name="check" size={13} />} Save
              </Button>
            </>
          )}
          {!editing && (
            <>
              <Button variant="ghost" onClick={() => { const p = preview!.path; const it = preview!.item; setPreview(null); setEditing(false); if (it.type === "dir") navigate(p); }}>
                Close
              </Button>
              <Button variant="primary" onClick={() => { downloadItem(preview!.item); }}>
                <Icon name="download" size={13} /> Download
              </Button>
            </>
          )}
        </div>
      </Modal>

      {/* ---------- media player ---------- */}
      <Modal open={!!playing} onClose={() => setPlaying(null)} title={playing?.item?.name} wide>
        {playing?.kind === "video" && (
          <video
            src={/\.(mp4|m4v|webm|ogv|mov)$/i.test(playing.item.name)
              ? `/api/files/raw${qs({ path: playing.path })}`
              : `/api/files/stream${qs({ path: playing.path })}`}
            controls
            autoPlay
            playsInline
            className="w-full rounded-lg bg-black"
            style={{ maxHeight: "60vh" }}
          />
        )}
        {playing?.kind === "audio" && (
          <div className="flex flex-col items-center gap-4 py-6">
            <Icon name="music" size={40} className="text-fuchsia-400/80" />
            <audio src={`/api/files/raw${qs({ path: playing.path })}`} controls autoPlay className="w-full max-w-md" />
          </div>
        )}
      </Modal>

      {/* ---------- hidden file input for uploads ---------- */}
      <input
        ref={uploadRef}
        type="file"
        multiple
        className="hidden"
        onChange={(e) => {
          if (e.target.files?.length) uploadFiles(e.target.files);
          e.target.value = "";
        }}
      />

      {/* global drag & drop handlers live on the root div */}
      <DropZone onDrag={setDragOver} onFiles={uploadFiles} />
    </div>
  );
}

/* drag & drop on the whole page — a separate component so handlers stay stable */
function DropZone({ onDrag, onFiles }: { onDrag: (v: boolean) => void; onFiles: (f: FileList | File[]) => void }) {
  const depth = useRef(0);
  useEffect(() => {
    const over = (e: DragEvent) => {
      if (!e.dataTransfer?.types?.includes("Files")) return;
      e.preventDefault();
    };
    const enter = (e: DragEvent) => {
      if (!e.dataTransfer?.types?.includes("Files")) return;
      depth.current += 1;
      onDrag(true);
    };
    const leave = () => {
      depth.current = Math.max(0, depth.current - 1);
      if (depth.current === 0) onDrag(false);
    };
    const drop = (e: DragEvent) => {
      e.preventDefault();
      depth.current = 0;
      onDrag(false);
      if (e.dataTransfer?.files?.length) onFiles(e.dataTransfer.files);
    };
    window.addEventListener("dragover", over);
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragover", over);
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("drop", drop);
    };
  }, [onDrag, onFiles]);
  return null;
}
