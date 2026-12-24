import Icon from "../Icon";
import { durationLabel, resolutionLabel, titleFor, type MediaItem } from "../../lib/cinemaTypes";

export default function MovieCard({
  item,
  onOpen,
  compact = false,
}: {
  item: MediaItem;
  onOpen: (item: MediaItem) => void;
  compact?: boolean;
}) {
  return (
    <button
      onClick={() => onOpen(item)}
      title={titleFor(item)}
      className="group flex flex-col overflow-hidden rounded-xl border border-white/[0.06] bg-ink-900/70 text-left transition hover:border-accent/40 hover:bg-ink-850 focus:outline-none focus:ring-2 focus:ring-accent/60"
    >
      <div className="relative aspect-[2/3] w-full overflow-hidden bg-ink-800">
        {item.poster_url ? (
          <img
            src={item.poster_url}
            alt=""
            loading="lazy"
            className="h-full w-full object-cover transition duration-300 group-hover:scale-[1.03]"
            onError={(e) => {
              (e.currentTarget as HTMLImageElement).style.display = "none";
            }}
          />
        ) : null}
        <div
          className="pointer-events-none absolute inset-0 flex flex-col justify-end bg-gradient-to-t from-black/85 via-black/10 to-transparent p-2"
          aria-hidden="true"
        >
          {!item.poster_url && (
            <div className="absolute inset-0 grid place-items-center">
              <div className="grid h-12 w-12 place-items-center rounded-full border border-white/10 bg-white/[0.04] text-slate-500">
                <Icon name="film" size={22} />
              </div>
            </div>
          )}
          <div className="flex items-center gap-1">
            {item.hidden && (
              <span className="rounded bg-warn/20 px-1 py-0.5 text-[9px] font-medium text-warn">hidden</span>
            )}
            {item.kind === "episode" && (
              <span className="rounded bg-accent/15 px-1 py-0.5 text-[9px] font-medium uppercase tracking-wide text-accent">
                Episode
              </span>
            )}
            {item.height ? (
              <span className="rounded bg-white/10 px-1 py-0.5 text-[9px] font-medium text-slate-200">
                {resolutionLabel(item)}
              </span>
            ) : null}
          </div>
        </div>
      </div>
      <div className={compact ? "p-2" : "p-2.5"}>
        <div className="truncate text-[12.5px] font-medium text-slate-200" title={titleFor(item)}>
          {titleFor(item)}
        </div>
        <div className="mt-0.5 flex items-center gap-1.5 text-2xs text-slate-500">
          {item.year ? <span>{item.year}</span> : null}
          {item.year && item.duration_s ? <span>·</span> : null}
          {item.duration_s ? <span>{durationLabel(item.duration_s)}</span> : null}
          {!item.year && !item.duration_s ? <span>{item.file?.container?.toUpperCase()}</span> : null}
        </div>
      </div>
    </button>
  );
}
