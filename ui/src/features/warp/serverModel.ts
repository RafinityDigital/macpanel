// Model murni (tanpa React) untuk akun dan langganan proxy. Diuji di serverModel.test.ts.
import { matchServerText } from "../../serverText";

export interface ProxyServer {
  key: string;
  name: string;
  type: string;
  /** Alamat yang sudah disamarkan server. */
  host: string;
  ms: number | null;
  /** null = belum diuji, false = tidak menjawab pada uji terakhir. */
  ok: boolean | null;
  /** Kegagalan ini sudah lama dan sedang diuji ulang di latar. */
  retest?: boolean;
  /** Akun meminta sertifikat tidak diperiksa: diizinkan pengguna, atau permintaannya ditolak. */
  insecure: "" | "allowed" | "refused";
  plain: boolean;
  blocked: boolean;
}

export interface ServerList {
  id: string;
  pick: string;
  now: string;
  running: boolean;
  servers: ProxyServer[];
}

const LABEL: Record<string, string> = { trojan: "Trojan", vless: "VLESS", vmess: "VMess", ss: "Shadowsocks", hysteria2: "Hysteria2" };
export const typeLabel = (t: string) => LABEL[t] ?? t;
export const typeList = (types: Record<string, number> | undefined) => Object.keys(types ?? {}).map(typeLabel).join(", ");

/** Yang menjawab dari yang tercepat, lalu yang belum diuji, lalu yang gagal; urutan asal dipertahankan di tiap kelompok. */
export function bySpeed(rows: readonly ProxyServer[]): ProxyServer[] {
  const rank = (s: ProxyServer) => (s.blocked ? 3 : s.ok === false ? 2 : s.ok ? 0 : 1);
  return [...rows].sort((a, b) => rank(a) - rank(b) || (a.ms ?? 0) - (b.ms ?? 0));
}

/** Tempelan berupa satu URL langganan http tanpa enkripsi: butuh persetujuan sebelum dikirim. */
export const isPlainHttp = (text: string) => /^http:\/\/\S+$/i.test(text.trim());

/** Penolakan lab karena ada akun yang meminta sertifikat tidak diperiksa; null untuk galat lain. */
export function asksInsecure(e: unknown): { n: string; m: string } | null {
  const out = (e as { data?: { output?: unknown } } | null)?.data?.output;
  if (typeof out !== "string") return null;
  for (const line of out.split("\n")) {
    const hit = matchServerText("err.", line.trim().replace(/^lab: /, ""));
    if (hit?.key === "err.px.asks_insecure") return { n: hit.args.n, m: hit.args.m };
  }
  return null;
}

const HASH = /^(?=.*[0-9])(?=.*[a-f])[0-9a-f][0-9a-f-]{7,}$/i;

function linkName(line: string): string {
  try {
    const vmess = /^vmess:\/\/([A-Za-z0-9+/=_-]+)$/i.exec(line);
    if (vmess) {
      const bytes = Uint8Array.from(atob(vmess[1].replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
      return String((JSON.parse(new TextDecoder().decode(bytes)) as { ps?: unknown }).ps ?? "");
    }
    return decodeURIComponent(line.split("#").slice(1).join("#"));
  } catch {
    return "";
  }
}

/** Nama yang sudah ada di tempelan, untuk mengisi kolom nama. "" bila tidak ada, acak, atau berupa URL langganan (lab yang mengambilnya dari penyedia). */
export function suggestName(text: string): string {
  const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const links = lines.filter((l) => /^(trojan|vless|vmess|ss|hysteria2|hy2):\/\//i.test(l));
  const yaml = /(?:^|[{,\s-])name:\s*(?:"([^"]+)"|'([^']+)'|([^,}\n]+))/.exec(text.slice(Math.max(0, text.indexOf("proxies:"))));
  const count = links.length || (text.match(/(?:^|[{,\s-])server:/g) ?? []).length;
  const raw = links.length ? linkName(links[0]) : text.includes("proxies:") && yaml ? (yaml[1] ?? yaml[2] ?? yaml[3]) : "";
  const name = raw.replace(/\s+/g, " ").trim();
  if (!name || HASH.test(name) || name.includes("://")) return "";
  const more = count > 1 ? ` +${count - 1}` : "";
  return name.slice(0, 40 - more.length).trim() + more;
}

/** Cari dan saring baru berguna untuk daftar panjang. */
export const LONG_LIST = 10;
