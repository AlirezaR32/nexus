import { useEffect, useRef, useState } from "react";
import { api, qs } from "../lib/api";
import { usePoll } from "../lib/hooks";
import Icon from "../components/Icon";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorNote,
  Modal,
  Spinner,
  useToast,
} from "../components/ui";
import { bytes } from "../lib/format";

type Item = {
  name: string;
  type: string;
  size: number;
  mtime: number;
  mode: string;
  owner?: string;
  group?: string;
};

function join(p: string, name: string) {
  if (p.endsWith("/")) return p + name;
  return p + "/" + name;
}

function parentOf(p: string) {
  if (p === "/" ) return "/";
  const i = p.lastIndexOf("/");
  if (i <= 0) return "/";
  return p.slice(0, i);
}

function isMedia(name: string) {
  return /\.(mp4|m4v|mkv|avi|mov|webm|mpg|mpeg|ts|flv|wmv|ogv|3gp|mp3|m4a|aac|flac|ogg|wav)$/i.test(name);
}
function isImage(name: string) {
  return /\.(jpg|jpeg|png|gif|webp|avif|bmp|ico|svg)$/i.test(name);
}

export default function Files() {
  const toast = useToast();
  const roots = usePoll<any>("/api/files/roots", 0);
  const [path, setPath] = useState("/home");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [selected, setSelected] = useState<Item | null>(null);
  const [preview, setPreview] = useState<any>(null);
  const [playing, setPlaying] = useState<Item | null>(null);
  const uploadRef = useRef<HTMLInputElement>(null);

  const load = async (p: string) => {
    setLoading(true);
    setErr(null);
    try {
      const r = await api.get<any>(`/api/files/list${qs({ path: p })}`);
      setData(r);
      setPath(r.path || p);
      setSelected(null);
    } catch (e: any) {
      setErr(e?.message || "failed");
    } finally {
      setLoading(false);
    }
  };

  // initial
  useEffect(() => {
    load("/home");
  }, []);

  const items: Item[] = data?.items ?? [];

  const navigate = (p: string) => load(p);

  const doMkdir = async () => {
    const name = window.prompt("New folder name:");
    if (!name) return;
    try {
      await api.post("/api/files/mkdir", { path: join(path, name) });
      toast.push(`Created ${name}`, "ok");
      load(path);
    } catch (e: any) {
      toast.push(e?.message || "mkdir failed", "danger");
    }
  };

  const doRename = async (it: Item) => {
    const name = window.prompt("New name:", it.name);
    if (!name || name === it.name) return;
    try {
      await api.post("/api/files/rename", { path: join(path, it.name), new_name: name });
      toast.push(`Renamed to ${name}`, "ok");
      load(path);
    } catch (e: any) {
      toast.push(e?.message || "rename failed", "danger");
    }
  };

  const doDelete = async (it: Item) => {
    if (!window.confirm(`Move "${it.name}" to trash?`)) return;
    try {
      const r = await api.post<any>("/api/files/delete", { path: join(path, it.name) });
      toast.push(`Moved to trash`, "ok");
      load(path);
    } catch (e: any) {
      toast.push(e?.message || "delete failed", "danger");
    }
  };

  const doChmod = async (it: Item) => {
    const mode = window.prompt("Mode (octal, e.g. 644):", it.mode?.replace(/^-/, "") || "644");
    if (!mode) return;
    try {
      await api.post("/api/files/chmod", { path: join(path, it.name), mode });
      toast.push(`chmod ${mode}`, "ok");
      load(path);
    } catch (e: any) {
      toast.push(e?.message || "chmod failed", "danger");
    }
  };

  const doCopy = async (it: Item) => {
    const dest = window.prompt("Copy to directory:", path);
    if (!dest) return;
    try {
      const r = await api.post<any>("/api/files/copy", { path: join(path, it.name), dest_dir: dest });
      toast.push(`Copied`, "ok");
      if (dest === path) load(path);
    } catch (e: any) {
      toast.push(e?.message || "copy failed", "danger");
    }
  };

  const doMove = async (it: Item) => {
    const dest = window.prompt("Move to directory:", parentOf(path));
    if (!dest) return;
    try {
      await api.post<any>("/api/files/move", { path: join(path, it.name), dest_dir: dest });
      toast.push(`Moved`, "ok");
      load(path);
    } catch (e: any) {
      toast.push(e?.message || "move failed", "danger");
    }
  };

  const onUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (!f) return;
    try {
      const fd = new FormData();
      fd.append("file", f);
      const res = await fetch(`/api/files/upload${qs({ path })}`, {
        method: "POST",
        credentials: "same-origin",
        body: fd,
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body?.detail || `HTTP ${res.status}`);
      toast.push(`Uploaded ${f.name}`, "ok");
      load(path);
    } catch (e: any) {
      toast.push(e?.message || "upload failed", "danger");
    } finally {
      if (uploadRef.current) uploadRef.current.value = "";
    }
  };

  const doPreview = async (it: Item) => {
    const p = join(path, it.name);
    if (it.type === "dir") {
      navigate(p);
      return;
    }
    if (isImage(it.name)) {
      setPreview({ kind: "image", item: it, path: p });
      return;
    }
    if (isMedia(it.name)) {
      setPlaying(it);
      return;
    }
    try {
      const r = await api.get<any>(`/api/files/preview${qs({ path: p })}`);
      setPreview({ kind: "text", item: it, content: r.content, truncated: r.truncated });
    } catch (e: any) {
      toast.push(e?.message || "preview failed", "danger");
    }
  };

  const downloadHref = (it: Item) => `/api/files/download${qs({ path: join(path, it.name) })}`;

  return (
    <div className="space-y-4">
      <Card
        title="File manager"
        subtitle={data?.error ? data.error : `${items.length} entries · ${data?.free_bytes != null ? (data.free_bytes / 1024 / 1024 / 1024).toFixed(1) + " GiB free" : ""}`}
        icon="folder"
        right={
          <div className="flex items-center gap-1.5">
            <Button size="sm" variant="ghost" onClick={() => load(path)}>Refresh</Button>
            <Button size="sm" variant="primary" onClick={doMkdir}>New folder</Button>
            <Button size="sm" variant="ghost" onClick={() => uploadRef.current?.click()}>Upload</Button>
            <input ref={uploadRef} type="file" className="hidden" onChange={onUpload} />
          </div>
        }
      >
        <div className="flex items-center gap-1.5 border-b border-white/[0.05] px-1 pb-2">
          <select
            className="field h-7 w-36 py-1 text-[11.5px]"
            value={(roots.data?.roots ?? []).find((r: string) => path === r || path.startsWith(r + "/")) || (roots.data?.roots?.[0] ?? "/home")}
            onChange={(e) => navigate(e.target.value)}
          >
            {(roots.data?.roots ?? ["/home"]).map((r: string) => (
              <option key={r} value={r}>{r}</option>
            ))}
          </select>
          <input
            className="field h-7 flex-1 font-mono text-[11.5px]"
            value={path}
            onChange={(e) => setPath(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && navigate(path)}
          />
          <Button size="sm" variant="ghost" onClick={() => navigate(parentOf(path))} title="Up">↑</Button>
        </div>

        {loading && <div className="p-4"><Spinner /></div>}
        {err && <div className="p-3"><ErrorNote>{err}</ErrorNote></div>}
        {data?.error && <div className="p-3"><ErrorNote>{data.error}</ErrorNote></div>}

        {!loading && items.length === 0 && !err && (
          <Empty icon="folder">Empty directory or not readable.</Empty>
        )}

        <div className="max-h-[60vh] overflow-y-auto">
          {items.map((it) => (
            <div
              key={it.name}
              className={`flex items-center gap-2 px-2 py-1.5 text-[12px] hover:bg-white/[0.03] ${selected?.name === it.name ? "bg-white/[0.05]" : ""}`}
              onClick={() => setSelected(it)}
              onDoubleClick={() => doPreview(it)}
            >
              <Icon name={it.type === "dir" ? "folder" : isMedia(it.name) ? "play" : "file"} size={13} className="shrink-0 text-slate-500" />
              <span className="min-w-0 flex-1 truncate text-slate-300">{it.name}</span>
              <span className="text-2xs text-slate-600">{it.type === "dir" ? "—" : bytes(it.size)}</span>
              <span className="text-2xs text-slate-600">{it.mode}</span>
              <div className="flex items-center gap-0.5">
                <Button size="sm" variant="ghost" title="Rename" onClick={(e) => { e.stopPropagation(); doRename(it); }}>
                  <Icon name="edit" size={11} />
                </Button>
                <Button size="sm" variant="ghost" title="chmod" onClick={(e) => { e.stopPropagation(); doChmod(it); }}>
                  #
                </Button>
                <Button size="sm" variant="ghost" title="Copy" onClick={(e) => { e.stopPropagation(); doCopy(it); }}>
                  ⎘
                </Button>
                <Button size="sm" variant="ghost" title="Move" onClick={(e) => { e.stopPropagation(); doMove(it); }}>
                  →
                </Button>
                <a
                  href={downloadHref(it)}
                  className="btn btn-ghost px-2 py-1 text-[11.5px]"
                  title="Download"
                  onClick={(e) => e.stopPropagation()}
                >
                  ↓
                </a>
                <Button size="sm" variant="danger" title="Delete" onClick={(e) => { e.stopPropagation(); doDelete(it); }}>
                  <Icon name="x" size={11} />
                </Button>
              </div>
            </div>
          ))}
        </div>
        <div className="border-t border-white/[0.05] px-3 py-2 text-2xs text-slate-600">
          Trash: {roots.data?.trash ?? "—"} · deletions move files to trash, never rm
        </div>
      </Card>

      {/* Preview modal */}
      <Modal
        open={!!preview}
        onClose={() => setPreview(null)}
        title={preview?.item?.name}
        wide
      >
        {preview?.kind === "image" && (
          <img src={`/api/files/raw${qs({ path: preview.path })}`} alt={preview.item.name} className="max-h-[60vh] w-auto" />
        )}
        {preview?.kind === "text" && (
          <pre className="max-h-[60vh] overflow-auto rounded-lg bg-ink-950 p-3 font-mono text-[11px] leading-relaxed text-slate-300">
            {preview.content}
            {preview.truncated && "\n… (truncated)"}
          </pre>
        )}
      </Modal>

      {/* Player modal */}
      <Modal
        open={!!playing}
        onClose={() => setPlaying(null)}
        title={playing?.name}
        wide
      >
        {playing && (
          <video
            src={isMedia(playing.name) && !/\.(mp4|m4v|webm|ogv|mov)$/i.test(playing.name)
              ? `/api/files/stream${qs({ path: join(path, playing.name) })}`
              : `/api/files/raw${qs({ path: join(path, playing.name) })}`}
            controls
            autoPlay
            className="w-full rounded-lg bg-black"
            style={{ maxHeight: "60vh" }}
          />
        )}
      </Modal>
    </div>
  );
}
