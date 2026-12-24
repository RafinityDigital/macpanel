// Model murni kartu DNS terenkripsi: tipe jawaban `lab doh` dan keputusan tampilan, tanpa React supaya bisa diuji langsung.

export type DohService = { name: string; dns: string[]; ours: boolean };

export type DohStatus = {
  installed: boolean;
  enabled: boolean;
  /** Rantai mati terlalu lama: DNS biasa dipakai sementara, penjaga mengembalikannya sendiri. */
  held?: boolean;
  provider: string;
  providers: string[];
  agent: boolean;
  guard: boolean;
  snippet: boolean;
  upstream_ok: boolean;
  system_ok: boolean;
  services: DohService[];
  /** "warp" = WARP penuh sedang menggantikan DNS macOS, jadi penyedia yang dipilih tidak dipakai. */
  taken_by?: string;
};

export type DohTest = {
  provider: string;
  plain: string;
  doh: string;
  system: string;
  intercepted: boolean;
  /** Semua aplikasi sedang menyala, jadi DNS biasa dijawab lewat koneksi: tidak ada jalur operator yang bisa diuji. */
  carried?: boolean;
  system_uses_doh: boolean;
};

/** off = belum menyala; on = menyala dan rantai menjawab; broken = menyala tetapi rantai tidak menjawab; held = penjaga memakai DNS biasa untuk sementara. */
export type DohPhase = "off" | "on" | "broken" | "held" | "warp";

export function dohPhase(d: DohStatus): DohPhase {
  if (!d.enabled) return "off";
  if (d.taken_by === "warp") return "warp";
  if (d.held) return "held";
  return d.upstream_ok && d.system_ok ? "on" : "broken";
}

/** Hasil uji untuk ditampilkan: dicegat, lolos, tidak perlu diuji, atau belum bisa disimpulkan (DoH belum berjalan atau tidak ada jawaban). */
export type Verdict = "intercepted" | "clean" | "carried" | "unknown";

export const VERDICT_TONE = { intercepted: "warn", clean: "ok", carried: "ok", unknown: "warn" } as const;

export function testVerdict(r: DohTest): Verdict {
  if (r.carried) return "carried";
  if (!r.plain || !r.doh) return "unknown";
  return r.intercepted ? "intercepted" : "clean";
}

/** Penyedia yang boleh dipilih: hanya yang dilaporkan lab, dengan bawaan cloudflare bila ada. */
export function defaultProvider(d: DohStatus): string {
  if (d.provider && d.providers.includes(d.provider)) return d.provider;
  return d.providers.includes("cloudflare") ? "cloudflare" : (d.providers[0] ?? "");
}

export function servicesLabel(s: DohService): "ours" | "auto" | "custom" {
  if (s.ours) return "ours";
  return s.dns.length ? "custom" : "auto";
}
