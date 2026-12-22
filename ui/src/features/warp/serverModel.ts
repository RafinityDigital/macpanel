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
