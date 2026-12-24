import type { ReactNode } from "react";
import Icon from "../Icon";
import { Badge, Button, KeyValue, Modal, Spinner } from "../ui";
import { bytes } from "../../lib/format";
import {
  durationLabel,
  resolutionLabel,
  titleFor,
  type MediaItem,
} from "../../lib/cinemaTypes";

export default function MovieDetail({
  item,
  onClose,
  onPlay,
  onMetadata,
  onArtwork,
  onToggleHidden,
  onForget,
  busy,
  tmdbAvailable,
  canManage,
}: {
  item: MediaItem | null;
  onClose: () => void;
  onPlay: (mode: "direct" | "remux") => void;
  onMetadata: () => void;
  onArtwork?: () => void;
  onToggleHidden: (hidden: boolean) => void;
  onForget: () => void;
  busy: boolean;
  tmdbAvailable: boolean;
  canManage: boolean;
}) {
  if (!item) return null;
  const backdrop = item.backdrop_url || item.poster_url;
  return (
    <Modal open onClose={onClose} title={titleFor(item)} wide>
      <div className="space-y-4">
        <div className="relative -mx-4 -mt-4 overflow-hidden rounded-t-xl border-b border-white/[0.06] bg-ink-950">
          {backdrop ? (
            <img
              src={backdrop}
              alt=""
              className="h-44 w-full object-cover opacity-60"
              onError={(e) => {
                (e.currentTarget as HTMLImageElement).style.display = "none";
              }}
            />
          ) : (
            <div className="grid h-44 place-items-center text-slate-700">
              <Icon name="film" size={44} />
            </div>
          )}
          <div className="absolute inset-0 bg-gradient-to-t from-ink-900 via-ink-900/40 to-transparent" />
          <div className="absolute bottom-3 left-4 right-4 flex items-end gap-4">
            <div className="hidden w-20 shrink-0 overflow-hidden rounded-lg border border-white/10 shadow-lg sm:block">
              {item.poster_url ? (
                <img src={item.poster_url} alt="" className="aspect-[2/3] w-full object-cover" />
              ) : (
                <div className="grid aspect-[2/3] place-items-center bg-ink-800 text-slate-600">
                  <Icon name="film" size={20} />
                </div>
              )}
            </div>
            <div className="min-w-0 flex-1">
              <h3 className="truncate text-[17px] font-semibold text-slate-100">
                {titleFor(item)}
              </h3>
              <div className="mt-1 flex flex-wrap items-center gap-1.5 text-2xs text-slate-400">
                {item.year ? <span>{item.year}</span> : null}
                {item.duration_s ? <span>· {durationLabel(item.duration_s)}</span> : null}
                {item.width && item.height ? (
                  <span>· {item.width}×{item.height}</span>
                ) : null}
                {item.rating ? <span>· ★ {Number(item.rating).toFixed(1)}</span> : null}
                {item.kind === "episode" && item.season != null && item.episode != null ? (
                  <Badge tone="info">
                    S{String(item.season).padStart(2, "0")}E{String(item.episode).padStart(2, "0")}
                  </Badge>
                ) : null}
              </div>
            </div>
          </div>
        </div>

        {item.genres.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {item.genres.map((g) => (
              <Badge key={g} tone="muted">
                {g}
              </Badge>
            ))}
          </div>
        )}

        <p className="max-w-3xl text-[12.5px] leading-relaxed text-slate-300">
          {item.overview || "No overview yet. Fetch metadata from TMDB to fill in the synopsis, genres and artwork."}
        </p>

        <div className="grid gap-4 lg:grid-cols-2">
          <div>
            <div className="label mb-2">File</div>
            <KeyValue
              rows={[
                ["Name", item.file.name],
                ["Size", bytes(item.size)],
                ["Container", (item.container || item.file.container || "—").toUpperCase()],
                ["Video", item.video_codec ? item.video_codec.toUpperCase() : "—"],
                ["Audio", item.audio_codec ? item.audio_codec.toUpperCase() : "—"],
                ["Resolution", item.height ? resolutionLabel(item) : "—"],
                ["Bitrate", item.bitrate ? `${Math.round(item.bitrate / 1000)} kbps` : "—"],
                ["Added", item.created_at ? new Date(item.created_at + "Z").toLocaleDateString() : "—"],
                ...(item.file.path ? [["Path", item.file.path] as [string, ReactNode]] : []),
              ]}
            />
          </div>
          <div className="space-y-3">
            <div>
              <div className="label mb-1.5 flex items-center gap-1.5">
                <Icon name="audio" size={11} /> Audio tracks
              </div>
              {item.audio_tracks.length === 0 ? (
                <p className="text-2xs text-slate-500">No audio streams detected.</p>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {item.audio_tracks.map((t) => (
                    <span
                      key={t.index}
                      className="rounded-md border border-white/[0.07] bg-white/[0.02] px-2 py-1 text-2xs text-slate-300"
                    >
                      #{t.index} {t.language ? `· ${t.language}` : ""} {t.codec ? `· ${t.codec}` : ""}
                      {t.channels ? `· ${t.channels}ch` : ""}
                    </span>
                  ))}
                </div>
              )}
            </div>
            <div>
              <div className="label mb-1.5 flex items-center gap-1.5">
                <Icon name="file" size={11} /> Subtitles
              </div>
              {item.subtitles.length === 0 ? (
                <p className="text-2xs text-slate-500">No subtitle tracks found. Add a sidecar .srt next to the file and rescan.</p>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {item.subtitles.map((s) => (
                    <span
                      key={s.index}
                      className="rounded-md border border-white/[0.07] bg-white/[0.02] px-2 py-1 text-2xs text-slate-300"
                      title={s.embedded ? "Embedded in the container" : s.title}
                    >
                      #{s.index} {s.language ? `· ${s.language}` : ""} · {s.codec}
                      {s.embedded ? " · embedded" : " · sidecar"}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 border-t border-white/[0.06] pt-3">
          <Button variant="primary" onClick={() => onPlay("direct")}>
            <Icon name="play" size={12} /> Play
          </Button>
          <Button onClick={() => onPlay("remux")} title="Remux to fragmented MP4 without re-encoding (for AVI/TS/WMV)">
            <Icon name="bolt" size={12} /> Remux play
          </Button>
          <Button onClick={onMetadata} disabled={busy || !tmdbAvailable || item.kind === "episode"}
            title={!tmdbAvailable ? "Set NEXUS_TMDB_API_KEY to enable TMDB enrichment" : undefined}>
            {busy ? <Spinner /> : <Icon name="refresh" size={12} />} Fetch metadata
          </Button>
          {canManage && (
            <>
              <Button onClick={() => onArtwork?.()} disabled={busy}
                title="Choose an online poster or backdrop from TMDB">
                <Icon name="refresh" size={12} /> Artwork
              </Button>
              <Button onClick={() => onToggleHidden(!item.hidden)}>
                <Icon name="eye" size={12} /> {item.hidden ? "Unhide" : "Hide"}
              </Button>
              <Button variant="danger" onClick={onForget}>
                <Icon name="trash" size={12} /> Forget
              </Button>
            </>
          )}
        </div>
      </div>
    </Modal>
  );
}
