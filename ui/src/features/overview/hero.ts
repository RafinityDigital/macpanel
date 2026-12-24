import type { AlertItem } from "../../data";

export interface HeroSvc { installed: boolean; optional: boolean; state: string; label: string }

/** Ringkasan kesehatan layanan untuk judul Ringkasan. "all" hanya bila SEMUA layanan terpasang berjalan; layanan opsional yang sengaja mati menghasilkan "core" (judul dan hitungan tidak boleh saling bertentangan). Tanpa layanan terpasang ("none") tidak ada yang bisa disebut berjalan. */
export function heroOf<T extends HeroSvc>(services: T[]) {
  const installed = services.filter((s) => s.installed);
  const bad = installed.filter((s) => !s.optional && s.state !== "running");
  const offOptional = installed.filter((s) => s.optional && s.state !== "running");
  const running = installed.filter((s) => s.state === "running").length;
  const kind: "none" | "bad" | "core" | "all" = !installed.length ? "none" : bad.length ? "bad" : offOptional.length ? "core" : "all";
  return { kind, bad, offOptional, running, total: installed.length };
}

export interface Todo { id: string; tone: "bad" | "warn"; href: string; name?: string; alert?: AlertItem }

/** Peringatan situs membuka situsnya, bukan daftar semua situs. */
const alertHref = (a: AlertItem) => {
  const site = /^(?:site|ssl)-(.+)$/.exec(a.id)?.[1];
  return site && a.link === "#/website" ? `#/website/${site}` : a.link;
};

/**
 * Yang perlu dilakukan pengguna sekarang: layanan mati, lalu peringatan lain, yang penting dulu.
 * Peringatan "layanan mati" dilewati karena daftar layanan lebih baru (30 detik) daripada daftar peringatan (60 detik).
 */
export function todoOf(bad: { id: string; label: string }[], alerts: AlertItem[]): Todo[] {
  const rows: Todo[] = [
    ...bad.map((s): Todo => ({ id: `svc-${s.id}`, tone: "bad", href: `#/aplikasi/${s.id}`, name: s.label })),
    ...alerts.filter((a) => a.code !== "svc.down").map((a): Todo => ({ id: a.id, tone: a.level === "bad" ? "bad" : "warn", href: alertHref(a), alert: a })),
  ];
  return [...rows.filter((r) => r.tone === "bad"), ...rows.filter((r) => r.tone === "warn")];
}
