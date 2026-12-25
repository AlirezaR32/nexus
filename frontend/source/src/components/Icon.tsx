type Props = { name: string; className?: string; size?: number };

const P: Record<string, string> = {
  overview: "M3 3h7v7H3zM14 3h7v4h-7zM14 11h7v10h-7zM3 14h7v7H3z",
  agents: "M12 2a3 3 0 0 1 3 3v1h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h2V5a3 3 0 0 1 3-3zM9 12h.01M15 12h.01",
  sessions: "M4 5h16v11H8l-4 4z",
  providers: "M12 2v4m0 12v4M2 12h4m12 0h4M5 5l3 3m8 8 3 3m0-14-3 3M8 16l-3 3",
  infra: "M3 5h18v5H3zM3 14h18v5H3zM7 7.5h.01M7 16.5h.01",
  terminal: "M4 4h16v16H4zM7 9l3 3-3 3M13 15h4",
  approvals: "M12 3l7 4v6c0 4-3 6.5-7 8-4-1.5-7-4-7-8V7zM9 12l2 2 4-4",
  logs: "M5 3h9l5 5v13H5zM14 3v5h5M8 13h8M8 17h5",
  settings: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-1.8-.3 1.6 1.6 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.6 1.6 0 0 0-1-1.5 1.6 1.6 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.6 1.6 0 0 0 .3-1.8 1.6 1.6 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.6 1.6 0 0 0 1.5-1 1.6 1.6 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.6 1.6 0 0 0 1.8.3H9a1.6 1.6 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.6 1.6 0 0 0 1 1.5 1.6 1.6 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.6 1.6 0 0 0-.3 1.8V9a1.6 1.6 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.6 1.6 0 0 0-1.5 1z",
  refresh: "M21 12a9 9 0 1 1-3-6.7M21 3v6h-6",
  play: "M7 4l12 8-12 8z",
  stop: "M6 6h12v12H6z",
  restart: "M3 12a9 9 0 1 0 9-9M3 3v6h6",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4",
  bell: "M12 3a5 5 0 0 0-5 5v4l-2 3h14l-2-3V8a5 5 0 0 0-5-5zM10 19a2 2 0 0 0 4 0",
  logout: "M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 17l-5-5 5-5M5 12h10",
  close: "M6 6l12 12M18 6L6 18",
  check: "M4 12l5 5L20 6",
  x: "M6 6l12 12M18 6L6 18",
  chevron: "M9 6l6 6-6 6",
  down: "M6 9l6 6 6-6",
  plus: "M12 5v14M5 12h14",
  disk: "M4 6h16v5H4zM4 13h16v5H4zM8 8.5h.01M8 15.5h.01",
  net: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3 3.5 3 14 0 18M12 3c-3 3.5-3 14 0 18",
  cpu: "M6 6h12v12H6zM9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3",
  memory: "M4 8h16v8H4zM8 8v8M12 8v8M16 8v8",
  file: "M6 3h8l4 4v14H6zM14 3v4h4",
  key: "M15 7a4 4 0 1 1-3.2 6.4L4 21l-1-1 2-2-1-1 2-2 1 1 1.6-1.6A4 4 0 0 1 15 7z",
  clock: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3 2",
  shield: "M12 3l7 4v6c0 4-3 6.5-7 8-4-1.5-7-4-7-8V7z",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0",
  menu: "M3 6h18M3 12h18M3 18h18",
  bolt: "M13 2L4 14h6l-1 8 9-12h-6z",
  database: "M12 3c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3zM4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6",
  folder: "M3 6h6l2 2h10v11H3z",
  trash: "M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14",
  download: "M12 3v12M7 11l5 5 5-5M4 21h16",
  eye: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  pause: "M8 5v14M16 5v14",
  vpn: "M12 3l7 4v5c0 4-2.8 6.6-7 8-4.2-1.4-7-4-7-8V7zM12 10v4M12 16.5h.01",
  film: "M4 4h16v16H4zM8 4v16M16 4v16M4 8h4M4 16h4M16 8h4M16 16h4",
  // additions for cinema, devices and the online hub
  power: "M12 3v9M6.3 6.3a8 8 0 1 0 11.4 0",
  audio: "M4 10v4M8 7v10M12 4v16M16 7v10M20 10v4",
  subtitle: "M4 5h16v14H4zM6 12h8M6 15h12M17 12h1",
  tv: "M4 5h16v11H4zM2 19h20M9 19v-3M12 19v-3",
  wifi: "M2.5 9a15 15 0 0 1 19 0M5.5 12.5a10.5 10.5 0 0 1 13 0M8.5 16a6 6 0 0 1 7 0M12 19.5h.01",
  bot: "M7 8h10a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2zM12 8V4M9 4h6M9.5 13h.01M14.5 13h.01M9 17h6",
  music: "M9 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0zM19 16a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0zM9 18V5l10 2v9",
  globe: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3 3.5 3 14 0 18M12 3c-3 3.5-3 14 0 18",
  devices: "M4 5h11v9H4zM8 18h6M9 14v4M17 8h4v8h-4M19 16v3",
  heart: "M12 20s-7-4.6-9.3-8.6C1 8.6 3 5.5 6 5.5c2 0 3.3 1 4.5 2.6C11.7 6.5 13 5.5 15 5.5c3 0 5 3.1 3.3 5.9C16 15.4 12 20 12 20z",
  /* --- file manager 2.0 --- */
  image: "M4 5h16v14H4zM4 15l4-4 4 4 5-5 3 3M8.5 9a1 1 0 1 1 0-.01",
  doc: "M6 3h9l4 4v14H6zM9 12h6M9 16h6M9 8h3",
  archive: "M4 4h16v4H4zM5 8v12h14V8M10 12h4",
  grid: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
  listview: "M4 6h16M4 12h16M4 18h16",
  star: "M12 3l2.7 5.7 6.3.8-4.6 4.4 1.2 6.1L12 17l-5.6 3 1.2-6.1L3 9.5l6.3-.8z",
  more: "M12 5a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3zM12 10.5a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3zM12 16a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3z",
  copy: "M9 9h11v11H9zM15 9V5H4v11h5",
  paste: "M9 4h6v3H9zM8 5H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2v-2M16 4h2a2 2 0 0 1 2 2v3M9 14h6M9 17h4",
  scissors: "M6 4l12 12M18 4L6 16M8 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0zM21 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0z",
  move: "M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3",
  info: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 8h.01M12 11v5",
  lock: "M6 11h12v10H6zM9 11V7a3 3 0 0 1 6 0v4",
  up: "M12 19V5M5 12l7-7 7 7",
  upload: "M12 15V3M7 8l5-5 5 5M4 21h16",
  pin: "M9 3h6v5l3 3v2H6v-2l3-3zM12 13v8",
  folderplus: "M3 6h6l2 2h10v11H3zM12 11v6M9 14h6",
  back: "M19 12H5M12 19l-7-7 7-7",
  sort: "M8 5v14M8 5l-3 3M8 5l3 3M16 19V5M16 19l-3-3M16 19l3-3",
  eyeoff: "M3 3l18 18M10 5.3A9.8 9.8 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3 3.9M6.6 6.6C3.8 8.3 2 12 2 12s3.5 7 10 7c1.5 0 2.9-.3 4.1-.9M9.9 9.9a3 3 0 0 0 4.2 4.2",
  chart: "M3 21h18M6 21v-6M11 21V8M16 21v-11M21 21V4",
  home: "M3 11l9-8 9 8M5 10v11h5v-6h4v6h5V10",
  edit: "M4 20h4L19 9a2.1 2.1 0 0 0-3-3L5 17zM13.5 6.5l3 3",
  zip: "M6 3h12v18H6zM12 3v4M12 9v2M12 13v2M10 17h4v3h-4z",
  history: "M3 12a9 9 0 1 0 3-6.7M3 3v6h6M12 7v5l3.5 2",
};

export default function Icon({ name, className = "", size = 16 }: Props) {
  const d = P[name] || P.overview;
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d={d} />
    </svg>
  );
}
