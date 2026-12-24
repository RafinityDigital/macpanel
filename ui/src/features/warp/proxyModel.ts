// Model murni (tanpa React) untuk susunan tab Proxy: apa yang sedang dipakai, apa yang boleh dilakukan. Diuji di proxyModel.test.ts.
import { canSysproxy, foreignServices, fullTunnel, type AppProxy, type IpCheck, type WarpStatus } from "./model";
import { liveState, sameIp, sourceReady, type EgressSource, type EgressStatus } from "./egressModel";
import { tunEngaged, type TunStatus } from "./tunModel";

/** Nama yang dibaca pengguna: pilihannya sendiri, lalu nama baku atau id. */
export const sourceName = (s: Pick<EgressSource, "id" | "kind" | "label">) => s.label || (s.kind === "warp" ? "Cloudflare WARP" : s.kind === "tor" ? "Tor" : s.id);

/** via = keluar lewat koneksi terpilih; down = menyala tetapi koneksinya tidak menjawab; held = sama, tetapi mode ketat menahannya; foreign = macOS memakai proxy lain; direct = tanpa proxy;
 *  outside = proxy panel mati, tetapi WARP memegang semua lalu lintas karena dinyalakan dari aplikasinya; starting, paused, unknown = hanya cakupan Semua aplikasi. */
export type Exit = "via" | "down" | "held" | "foreign" | "direct" | "outside" | "starting" | "paused" | "unknown";
/** Aplikasi mana yang lewat proxy. "all" selalu menang: selama menyala, proxy sistem di bawahnya tidak mengubah apa pun. */
export type Cover = "system" | "all";

export interface ProxyView {
  chosen: EgressSource | null;
  on: boolean;
  ready: boolean;
  exit: Exit;
  cover: Cover | null;
}

/** Koneksi terpilih bisa melayani proxy sistem? WARP sebagai terowongan penuh tidak menyediakan portnya. */
export const sysReady = (v: ProxyView, w: WarpStatus) => v.ready && (v.chosen?.kind !== "warp" || canSysproxy(w));

/** WARP yang tersambung dalam mode DNS tidak menyediakan proxy, jadi kesiapannya dibaca dari status WARP, bukan dari portnya saja. */
export function isReady(s: EgressSource, w: WarpStatus): boolean {
  return s.kind === "warp" ? canSysproxy(w) || fullTunnel(w) : sourceReady(s);
}

const TUN_EXIT: Partial<Record<TunStatus["state"], Exit>> = { starting: "starting", held: "held", waiting: "paused", unknown: "unknown" };

export function proxyView(w: WarpStatus, e: EgressStatus, tun?: TunStatus | null): ProxyView {
  if (tun && tunEngaged(tun)) {
    const used = e.sources.find((s) => s.id === (tun.source ?? e.active)) ?? null;
    return { chosen: used, on: true, ready: !!used && isReady(used, w), exit: TUN_EXIT[tun.state] ?? (tun.answers === false ? (tun.strict ? "held" : "down") : "via"), cover: "all" };
  }
  const chosen = e.sources.find((s) => s.id === e.active) ?? null;
  const on = w.sysproxy.enabled;
  const ready = !!chosen && isReady(chosen, w);
  return { chosen, on, ready, exit: on ? (ready ? "via" : w.sysproxy.strict ? "held" : "down") : foreignServices(w).length ? "foreign" : fullTunnel(w) ? "outside" : "direct", cover: on ? "system" : null };
}

/** Apa yang ikut pada cakupan Semua aplikasi. maybe = baru diketahui sesudah panel mengujinya saat dinyalakan. */
export const udpWith = (s: EgressSource | null): "both" | "tcp" | "maybe" => (s?.kind === "warp" ? "both" : s?.kind === "tor" ? "tcp" : "maybe");

/** Satu keadaan per baris. Urutan: yang rusak, yang tidak mengubah IP, lalu tanda pilihan. */
export type RowState = "old" | "live" | "exposed" | "used" | "chosen" | "ready";

export function rowState(s: EgressSource, w: WarpStatus, v: ProxyView): RowState {
  if (s.kind === "old") return "old";
  if (!isReady(s, w)) return "live";
  if (s.kind === "warp" && v.exit === "outside") return "used";
  if (sameIp(s)) return "exposed";
  if (s.id !== v.chosen?.id) return "ready";
  // Menyala tetapi terjeda, ditahan, atau tidak menjawab: Status mengatakan itu, jadi barisnya tidak boleh mengaku sedang dipakai.
  return v.exit === "via" ? "used" : "chosen";
}

/** Proxy masih lewat koneksi ini, jadi menghapusnya harus didahului mematikan proxy. Sama dengan penolakan di lab. */
export function carriesProxy(s: EgressSource, w: WarpStatus, e: EgressStatus, tun?: TunStatus | null): boolean {
  if (tunEngaged(tun) && s.id === (tun?.source ?? e.active)) return true;
  return w.sysproxy.enabled && (s.id === e.active || w.sysproxy.services.some((x) => x.enabled && x.port === s.port));
}

/** Rincian dibuka sendiri bila ada yang harus dikerjakan di dalamnya. */
export function needsAttention(s: EgressSource, w: WarpStatus, e: EgressStatus): boolean {
  if (s.kind === "old") return false;
  if (s.kind === "warp" && (!w.registered || !w.mode_safe)) return true;
  return s.id === e.active && !isReady(s, w) && liveState(s) !== "starting";
}

/** IP keluar terakhir yang diketahui untuk jalur yang sedang dipakai; tidak pernah diukur sendiri saat halaman disegarkan. */
export function knownIp(v: ProxyView, ip: IpCheck | null): { ip: string; at: number } | null {
  if (v.exit === "direct" || v.exit === "outside") return ip?.direct.ip ? { ip: ip.direct.ip, at: ip.at } : null;
  if (v.exit !== "via" || !v.chosen) return null;
  const c = v.chosen.check;
  const last = c ? { ip: c.via, at: c.at } : null;
  if (ip && ip.source === v.chosen.id && ip.proxy.ip && (!last || ip.at >= last.at)) return { ip: ip.proxy.ip, at: ip.at };
  return last;
}

/** Ukuran IP yang lebih tua dari ini tidak lagi ditulis sebagai IP sekarang; jaringannya bisa sudah berganti. */
export const freshIp = (at: number, now: number) => now - at < 15 * 60;

/** Aplikasi Docker yang sakelarnya masih menyala dari kartu lama. */
export const appsStillOn = (apps: AppProxy[] | undefined) => (apps ?? []).filter((a) => a.uses_warp);
