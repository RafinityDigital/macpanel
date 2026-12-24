// Model murni (tanpa React) untuk tab Proxy. Diuji di model.test.ts.

export type WarpState = "connected" | "connecting" | "disconnected" | "unavailable";

export interface WarpStatus {
  installed: boolean;
  cli: boolean;
  registered: boolean;
  state: WarpState;
  reason: string;
  mode: string;
  mode_raw: string;
  mode_safe: boolean;
  /** Terowongan penuh yang dipasang Semua aplikasi; dikembalikan ke mode Proxy saat dimatikan. */
  full?: boolean;
  proxy_port: number;
  proxy_alive: boolean;
  sysproxy: {
    enabled: boolean;
    services: { service: string; enabled: boolean; server: string; port: number; foreign: boolean }[];
    guard: boolean;
    /** Mode ketat: koneksi yang mati menahan lalu lintas, proxy sistem tidak dimatikan. */
    strict?: boolean;
    held?: { at: number } | null;
    bypass: string[];
    auto_off?: { at: number } | null;
    last_off?: { off_at: number; on_at: number | null } | null;
  };
  safe_modes: string[];
  proxy_url: string;
  docker_proxy_url: string;
}

export interface IpSide {
  ip: string;
  colo: string;
  warp: string;
  error: string;
}

export interface IpCheck {
  /** Id koneksi yang diuji; null bila tidak ada yang dipilih (hanya jalur langsung yang diperiksa). */
  source: string | null;
  /** Tanpa proxy. Bukan berarti IP rumah: router bisa saja memakai VPN sendiri. */
  direct: IpSide;
  proxy: IpSide;
  hidden: boolean;
  /** Salah satu jalur gagal: tidak bisa dibandingkan. Panel lama tidak mengirimnya; hitung ulang di ipVerdict. */
  unknown?: boolean;
  at: number;
}

export type IpVerdict = "hidden" | "notHidden" | "unknown";

/** Kesimpulan cek IP. Jalur yang gagal bukan bukti IP bocor, jadi hasilnya "tidak bisa dipastikan", bukan merah. */
export function ipVerdict(ip: IpCheck): IpVerdict {
  if (ip.hidden) return "hidden";
  if (ip.unknown ?? !(ip.direct.ip && ip.proxy.ip)) return "unknown";
  return "notHidden";
}

export const IP_VERDICT_TONE = { hidden: "ok", notHidden: "warn", unknown: "warn" } as const;

export type Phase = "notinstalled" | "unregistered" | "unsafe" | "off" | "connecting" | "dns" | "ready" | "full";

/** Satu kata untuk keadaan WARP. Urutan penting: mode tidak aman lebih penting daripada tersambung atau tidak. */
export function phase(w: WarpStatus): Phase {
  if (!w.installed || !w.cli) return "notinstalled";
  if (!w.registered) return "unregistered";
  if (!w.mode_safe) return "unsafe";
  if (w.state === "connecting") return "connecting";
  if (w.state !== "connected") return "off";
  if (w.full) return "full";
  return w.mode === "proxy" && w.proxy_alive ? "ready" : "dns";
}

/** WARP siap dipakai proxy sistem: tersambung, mode proxy, dan portnya melayani. Koneksi lain: lihat isReady di proxyModel. */
export function canSysproxy(w: WarpStatus): boolean {
  return w.state === "connected" && w.mode === "proxy" && w.proxy_alive;
}

/** Terowongan penuh, dipasang panel atau dari aplikasi WARP: bisa membawa Semua aplikasi, tetapi tidak punya port untuk proxy sistem. */
export const fullTunnel = (w: WarpStatus) => w.state === "connected" && w.mode === "warp";

export function foreignServices(w: WarpStatus): string[] {
  return w.sysproxy.services.filter((s) => s.foreign).map((s) => s.service);
}

export const PHASE_TONE: Record<Phase, "ok" | "warn" | "bad" | "mute" | "info"> = {
  notinstalled: "mute",
  unregistered: "warn",
  unsafe: "bad",
  off: "mute",
  connecting: "info",
  dns: "warn",
  ready: "ok",
  full: "ok",
};

/** Baris `lab warp app status`. `uses_warp` = memakai proxy dari panel, lewat koneksi apa pun (nama lama dipertahankan). */
export interface AppProxy {
  id: string;
  name: string;
  state: string;
  supported: boolean;
  available: boolean;
  reason: string;
  uses_warp: boolean;
  other: boolean;
  value: string;
  login: boolean;
  reachable: boolean | null;
  kind?: "compose";
  external?: boolean;
  services?: string[];
}

/** Berapa lama pemberitahuan "sempat mati, mulai ulang browser" ditampilkan setelah proxy sistem menyala lagi. */
export const BACK_ON_NOTICE_S = 6 * 3600;

/** Proxy sistem sempat dimatikan penjaga dan baru menyala lagi: kembalikan rentangnya selama masih relevan, selain itu null. */
export function recentOutage(sp: WarpStatus["sysproxy"], nowS: number): { from: number; to: number } | null {
  const lo = sp.last_off;
  if (!sp.enabled || !lo || typeof lo.off_at !== "number" || typeof lo.on_at !== "number") return null;
  if (lo.on_at < lo.off_at || nowS - lo.on_at > BACK_ON_NOTICE_S || nowS < lo.on_at - 60) return null;
  return { from: lo.off_at, to: lo.on_at };
}
