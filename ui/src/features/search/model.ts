import { t } from "../../i18n";
import { mayOpen } from "../../role";
import { taskStatus } from "../manage/text";
import { MODE_LABEL } from "../sites/types";
// Global search: the index (pages, tabs, sites, services, databases, tasks, documents) and the ranking. Pure, without the DOM.

export type Group = "Halaman" | "Website" | "Layanan" | "Database" | "Tugas" | "Dokumen";
export const GROUP_ORDER: Group[] = ["Halaman", "Website", "Layanan", "Database", "Tugas", "Dokumen"];
/** The page that shows what is in a group: who cannot open it gets nothing from that group. */
export const GROUP_PAGE: Partial<Record<Group, string>> = { Website: "website", Layanan: "aplikasi", Database: "database", Tugas: "tugas", Dokumen: "dokumen" };

export interface Item {
  id: string;
  group: Group;
  label: string;
  hint?: string;
  hash: string; // target, e.g. "#/sistem/tailscale"
  keywords?: string; // other words that may find this item (not shown)
  admin?: boolean;
}

// Pages and tabs that can be opened directly. The keywords contain the terms people search for, not just the menu name.
const page = (id: string, hash: string, label: () => string, hint: () => string, keywords: string, admin?: boolean): Item => ({
  id, group: "Halaman", hash, keywords, admin,
  get label() { return label(); },
  get hint() { return hint(); },
});
// Label and hint follow the language when they are read (getters). The keywords contain Indonesian and English terms so the search works in both languages.
export const PAGES: Item[] = [
  page("p-ringkasan", "#/ringkasan", () => t("nav.overview"), () => t("dev.search.h.ringkasan"), "beranda home dashboard status overview summary"),
  page("p-analitik", "#/analitik", () => t("nav.analytics"), () => t("an.search.h"), "statistik trafik traffic statistics visitors pengunjung kunjungan halaman pages negara country referer bot hapus log simpan retensi retention delete"),
  page("p-pantau", "#/pantau", () => t("nav.monitor"), () => t("dev.search.h.pantau"), "monitoring grafik cpu ram suhu jaringan monitor charts memory temperature network"),
  page("p-website", "#/website", () => t("nav.websites"), () => t("dev.search.h.website"), "situs domain nginx ssl proxy vhost website sites domain certificate"),
  page("p-aplikasi", "#/aplikasi", () => t("nav.apps"), () => t("dev.search.h.aplikasi"), "layanan service nginx redis php-fpm mysql start stop restart apps services"),
  page("p-database", "#/database", () => t("nav.databases"), () => t("dev.search.h.database"), "mysql mariadb postgres postgresql redis dump user sql databases"),
  page("p-database-lambat", "#/database/lambat", () => t("db.slow.title"), () => t("nav.databases"), "slow query lambat lama indeks index performa performance log sql", true),
  page("p-runtime", "#/runtime", () => t("nav.runtimes"), () => t("dev.search.h.runtime"), "php node python composer versi ekstensi fpm mise runtimes version extensions"),
  page("p-docker", "#/docker", () => t("nav.docker"), () => t("dev.search.h.docker"), "colima container image compose"),
  page("p-tugas", "#/tugas", () => t("nav.tasks"), () => t("dev.search.h.tugas"), "supervisor queue crontab jadwal schedule launchd workers cron jobs tasks scheduled"),
  page("p-tugas-job", "#/tugas/job", () => t("dev.search.l.tugas-job"), () => t("nav.tasks"), "crontab jadwal shell skrip url php scheduled script"),
  page("p-tugas-worker", "#/tugas/worker", () => t("dev.task.tab.worker"), () => t("nav.tasks"), "supervisor queue horizon artisan"),
  page("p-sistem", "#/sistem", () => t("nav.system"), () => t("dev.search.h.sistem"), "keamanan firewall ssh system security"),
  page("p-sistem-keamanan", "#/sistem/keamanan", () => t("dev.search.l.sistem-keamanan"), () => t("nav.system"), "firewall ssh port paparan lan security exposure"),
  page("p-sistem-proses", "#/sistem/proses", () => t("dev.search.l.sistem-proses"), () => t("nav.system"), "kill htop pid cpu processes"),
  page("p-sistem-disk", "#/sistem/disk", () => t("dev.search.l.sistem-disk"), () => t("dev.search.h.sistem-disk"), "disk ssd bersihkan clean cache sampah optimasi lega space storage free up junk ruang"),
  page("p-sistem-memori", "#/sistem/memori", () => t("dev.search.l.sistem-memori"), () => t("dev.search.h.sistem-memori"), "ram memori memory swap lambat slow penuh full"),
  page("p-sistem-terpasang", "#/sistem/terpasang", () => t("dev.search.l.sistem-terpasang"), () => t("nav.system"), "paket homebrew brew formula cask pustaka terpasang hapus packages installed libraries remove"),
  page("p-sistem-dns", "#/sistem/dns", () => "DNS", () => t("dev.search.h.sistem-dns"), "dnsmasq resolver wildcard lab"),
  page("p-sistem-doh", "#/sistem/dns/terenkripsi", () => t("doh.title"), () => t("dev.search.h.sistem-doh"), "doh dns terenkripsi encrypted cloudflare quad9 google dnscrypt pencegatan interception hide"),
  page("p-sistem-tailscale", "#/sistem/tailscale", () => "Tailscale", () => t("dev.search.h.sistem-tailscale"), "vpn tailnet install stop start uninstall login ip"),
  page("p-sistem-proxy", "#/sistem/proxy", () => "Proxy", () => t("dev.search.h.sistem-proxy"), "ip keluar koneksi trojan vless langganan tor warp mode ketat strict webrtc cloudflare exit connection hide"),
  page("p-pengaturan-pemasangan", "#/pengaturan/pemasangan", () => t("setup.health.title"), () => t("setup.search.h"), "mulai di sini periksa pemasangan sebelum lengkap todo setup check install health start getting started onboarding"),
  page("p-pengaturan-domain-publik", "#/pengaturan/domain-publik", () => t("settings.pd.title"), () => t("dev.search.h.pd"), "alamat tetap domain sendiri cloudflare tunnel nameserver internet webhook github permanent address own domain public"),
  page("p-pengaturan-uninstall", "#/pengaturan/uninstall", () => t("dev.search.l.uninstall"), () => t("dev.search.h.uninstall"), "hapus lepas copot remove uninstall panel"),
  page("p-pengaturan-tentang", "#/pengaturan/tentang", () => t("settings.about.title"), () => t("dev.search.h.about"), "nomor versi version number commit lisensi license about"),
  page("p-backup", "#/backup", () => t("nav.backup"), () => t("dev.search.h.backup"), "cadangan restore jadwal harian schedule daily"),
  page("p-backup-isi", "#/backup/isi", () => t("ops.bk.tab.contents"), () => t("nav.backup"), "folder tambahan lokasi rahasia age jadwal retensi extra folders location secrets schedule retention"),
  page("p-backup-repo", "#/backup/repo", () => t("ops.repo.title"), () => t("nav.backup"), "git github push unpushed commit repo repository belum terkirim"),
  page("p-pembaruan", "#/pembaruan", () => t("nav.updates"), () => t("dev.search.h.pembaruan"), "update upgrade brew outdated updates"),
  page("p-pembaruan-celah", "#/pembaruan/celah", () => t("ops.up.tab.vuln"), () => t("nav.updates"), "cve kerentanan audit composer npm pnpm paket keamanan vulnerability packages security advisories"),
  page("p-pembaruan-dukungan", "#/pembaruan/dukungan", () => t("ops.up.tab.support"), () => t("nav.updates"), "eol end of life habis dukungan versi php node laravel mysql postgres support version"),
  page("p-pembaruan-macpanel", "#/pembaruan/macpanel", () => t("ops.up.tab.macpanel"), () => t("nav.updates"), "yang baru what's whats new changelog catatan perubahan rilis release notes riwayat history versi version"),
  page("p-aktivitas", "#/aktivitas", () => t("nav.activity"), () => t("dev.search.h.aktivitas"), "audit log riwayat history login pekerjaan job jobs activity"),
  page("p-pengaturan", "#/pengaturan", () => t("nav.settings"), () => t("dev.search.h.pengaturan"), "tema gaya aksen warna logo favicon nama panel domain tld notifikasi ntfy telegram bot token api settings theme notifications"),
  page("p-profil", "#/profil", () => t("profile.mine"), () => t("dev.search.h.profil"), "akun saya nama avatar kata sandi 2fa totp bahasa keluar account my profile password language two-step verification"),
  page("p-keamanan", "#/keamanan", () => t("nav.security"), () => t("dev.search.h.keamanan"), "sesi login riwayat perangkat tepercaya keluarkan izin allowlist nginx tailnet gagal blokir sessions login history trusted devices revoke access"),
  page("p-waf", "#/waf", () => t("nav.waf"), () => t("dev.search.h.waf"), "firewall serangan attack blokir ip block bot scanner brute force sql injection xss batas laju rate limit statistik"),
  page("p-waf-blokir", "#/waf/blokir", () => t("waf.tab.blocks"), () => t("nav.waf"), "blokir ip user agent browser negara country halaman path block list allowlist geo otomatis automatic"),
  page("p-waf-darurat", "#/waf", () => t("guard.em.title"), () => t("nav.waf"), "darurat perawatan putuskan tutup semua situs publik serangan banjir ddos emergency maintenance cut off close all sites attack flood"),
  page("p-waf-riwayat", "#/waf/riwayat", () => t("guard.hist.title"), () => t("nav.waf"), "kejadian blokir otomatis dibuka ditutup events blocked automatic log timeline"),
  page("p-waf-situs", "#/waf/situs", () => t("waf.sites.title"), () => t("nav.waf"), "aturan mode laju rate limit login per situs site rules"),
  page("p-waf-formulir", "#/waf/situs", () => t("body.title"), () => t("nav.waf"), "formulir form isian kiriman post waf periksa serangan sql injection xss coraza crs contents input check"),
  page("p-pengguna", "#/pengguna", () => t("nav.users"), () => t("dev.search.h.pengguna"), "user akun admin viewer users accounts roles", true),
  page("p-dokumen", "#/dokumen", () => t("nav.docs"), () => t("dev.search.h.dokumen"), "docs bantuan panduan help documentation"),
];

const norm = (s: string) => s.toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f]/g, "");

/** The score of a likely typo: the letters in sequence within one word. Shown only when nothing else matches. */
const TYPO = 8;

/** 0 = no match. Start of the label > start of a word > inside the label > keywords > a likely typo. */
export function score(it: Item, query: string): number {
  const q = norm(query).trim();
  if (!q) return 1;
  const label = norm(it.label);
  const rest = norm(`${it.hint ?? ""} ${it.keywords ?? ""}`);
  const words = q.split(/\s+/);
  let total = 0;
  for (const w of words) {
    let s = 0;
    if (label === w) s = 100;
    else if (label.startsWith(w)) s = 80;
    else if (label.split(/[\s./:_-]+/).some((x) => x.startsWith(w))) s = 60;
    else if (label.includes(w)) s = 45;
    else if (rest.split(/[\s./:_,-]+/).some((x) => x.startsWith(w))) s = 25;
    else if (rest.includes(w)) s = 15;
    else if (w.length >= 4 && label.split(/[\s./:_-]+/).some((x) => x[0] === w[0] && subseq(x, w))) s = TYPO;
    if (!s) return 0; // every word must match
    total += s;
  }
  return total / words.length;
}

function subseq(text: string, q: string): boolean {
  let i = 0;
  for (const c of text) if (c === q[i] && ++i === q.length) return true;
  return false;
}

export interface Hit {
  item: Item;
  score: number;
}

/** Sorted by score; each group is limited so that one kind does not drown out the others. Without a keyword: only the main pages. */
export function rank(items: Item[], query: string, role = "admin", perGroup = 6): Hit[] {
  const q = query.trim();
  const visible = items.filter((i) => (!i.admin || role === "admin") && mayOpen(i.hash.replace(/^#\//, "").split("/")[0], role));
  const pool = q ? visible : visible.filter((i) => i.group === "Halaman" && !i.id.includes("-", 2) && !/^p-(tugas|sistem|pengaturan)-/.test(i.id));
  const all = pool.map((item) => ({ item, score: score(item, q) })).filter((h) => h.score > 0);
  const real = all.filter((h) => h.score > TYPO);
  const hits = real.length ? real : all;
  const out: Hit[] = [];
  for (const g of GROUP_ORDER) {
    const inG = hits.filter((h) => h.item.group === g).sort((a, b) => b.score - a.score) // stable sort: equal scores keep the menu order;
    out.push(...inG.slice(0, q ? perGroup : 20));
  }
  return out;
}

// ---------- item builders from API data ----------
interface SiteLike { name: string; host: string; mode: string; system: boolean; enabled: boolean }
interface SvcLike { id: string; label: string; group: string; state: string }
interface TaskLike { name: string; status: string }
interface DocLike { name: string; title: string }

export const fromSites = (l: SiteLike[]): Item[] => l.map((s) => ({ id: `s-${s.name}`, group: "Website", label: s.host, hint: `${MODE_LABEL[s.mode] ?? s.mode}${s.system ? t("dev.search.sys") : ""}${s.enabled ? "" : t("dev.search.paused")}`, hash: `#/website/${encodeURIComponent(s.name)}` }));
export const fromServices = (l: SvcLike[]): Item[] => l.map((s) => ({ id: `v-${s.id}`, group: "Layanan", label: s.label, hint: `${t(`svc.group.${s.group}`)}, ${s.state === "running" ? t("dev.search.running") : s.state === "not_installed" ? t("dev.search.notInstalled") : t("dev.search.notRunning")}`, hash: `#/aplikasi/${encodeURIComponent(s.id)}`, keywords: s.id }));
export const fromDatabases = (m: Record<string, string[]>): Item[] => Object.entries(m).flatMap(([engine, names]) => (names ?? []).map((n) => ({ id: `d-${engine}-${n}`, group: "Database" as Group, label: n, hint: engine, hash: "#/database" })));
export const fromTasks = (kind: "worker" | "job", l: TaskLike[]): Item[] => l.map((x) => ({ id: `t-${kind}-${x.name}`, group: "Tugas", label: x.name, hint: `${t(kind === "job" ? "dev.task.noun.job" : "dev.task.noun.worker")}, ${taskStatus(x.status).toLowerCase()}`, hash: `#/tugas/${kind}` }));
export const fromDocs = (l: DocLike[]): Item[] => l.map((d) => ({ id: `k-${d.name}`, group: "Dokumen", label: d.title, hint: t("nav.docs"), hash: `#/dokumen/${encodeURIComponent(d.name)}` }));
