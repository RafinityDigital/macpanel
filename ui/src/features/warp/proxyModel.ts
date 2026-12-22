// Model murni (tanpa React) untuk susunan tab Proxy: apa yang sedang dipakai, apa yang boleh dilakukan. Diuji di proxyModel.test.ts.
import { canSysproxy, foreignServices, type AppProxy, type IpCheck, type WarpStatus } from "./model";
import { liveState, sourceReady, type EgressSource, type EgressStatus } from "./egressModel";

/** Nama yang dibaca pengguna. Sumber selain WARP dan Tor memakai nama yang ia beri sendiri. */
export const sourceName = (s: Pick<EgressSource, "id" | "kind">) => (s.kind === "warp" ? "Cloudflare WARP" : s.kind === "tor" ? "Tor" : s.id);

/** via = keluar lewat koneksi terpilih; down = menyala tetapi koneksinya tidak menjawab; foreign = macOS memakai proxy lain; direct = tanpa proxy. */
export type Exit = "via" | "down" | "foreign" | "direct";

export interface ProxyView {
  chosen: EgressSource | null;
  on: boolean;
  ready: boolean;
  exit: Exit;
}

/** WARP yang tersambung dalam mode DNS tidak menyediakan proxy, jadi kesiapannya dibaca dari status WARP, bukan dari portnya saja. */
export function isReady(s: EgressSource, w: WarpStatus): boolean {
  return s.kind === "warp" ? canSysproxy(w) : sourceReady(s);
}

export function proxyView(w: WarpStatus, e: EgressStatus): ProxyView {
  const chosen = e.sources.find((s) => s.id === e.active) ?? null;
  const on = w.sysproxy.enabled;
  const ready = !!chosen && isReady(chosen, w);
  return { chosen, on, ready, exit: on ? (ready ? "via" : "down") : foreignServices(w).length ? "foreign" : "direct" };
}

/** Tanda pilihan. "Dipakai" hanya bila proxy sistem benar-benar menyala; selain itu pilihan saja, tanpa peringatan. */
export function choice(s: EgressSource, v: ProxyView): "used" | "chosen" | "" {
  if (s.id !== v.chosen?.id) return "";
  return v.on ? "used" : "chosen";
}

/** Proxy sistem masih lewat koneksi ini, jadi menghapusnya harus didahului mematikan proxy sistem. Sama dengan penolakan di lab. */
export function carriesProxy(s: EgressSource, w: WarpStatus, e: EgressStatus): boolean {
  return w.sysproxy.enabled && (s.id === e.active || w.sysproxy.services.some((x) => x.enabled && x.port === s.port));
}

/** Rincian dibuka sendiri bila ada yang harus dikerjakan di dalamnya. */
export function needsAttention(s: EgressSource, w: WarpStatus, e: EgressStatus): boolean {
  if (s.kind === "warp" && (!w.registered || !w.mode_safe)) return true;
  return s.id === e.active && !isReady(s, w) && liveState(s) !== "starting";
}

/** IP keluar terakhir yang diketahui untuk jalur yang sedang dipakai; tidak pernah diukur sendiri saat halaman disegarkan. */
export function knownIp(v: ProxyView, ip: IpCheck | null): { ip: string; at: number } | null {
  if (v.exit === "direct") return ip?.direct.ip ? { ip: ip.direct.ip, at: ip.at } : null;
  if (v.exit !== "via" || !v.chosen) return null;
  const c = v.chosen.check;
  const last = c ? { ip: c.via, at: c.at } : null;
  if (ip && ip.source === v.chosen.id && ip.proxy.ip && (!last || ip.at >= last.at)) return { ip: ip.proxy.ip, at: ip.at };
  return last;
}

/** Aplikasi Docker yang sakelarnya masih menyala dari kartu lama. */
export const appsStillOn = (apps: AppProxy[] | undefined) => (apps ?? []).filter((a) => a.uses_warp);
