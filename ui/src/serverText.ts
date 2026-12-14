import { t } from "./i18n";
import { LOCALES, currentLang } from "./i18n";

/** Teks yang dibuat server: terjemahkan lewat kunci stabil (id layanan, kode peringatan); bila belum ada terjemahannya pakai teks server apa adanya. */
const has = (k: string) => k in (LOCALES[currentLang()]?.messages ?? {});

/** Semua versi PHP-FPM berbagi deskripsi yang sama: versi baru tanpa kunci sendiri memakai teks php-8.5, bukan teks Indonesia dari server. */
const SVC_SHARED = (id: string) => (id.startsWith("php-") ? "svc.desc.php-8.5" : "");
export const svcDesc = (id: string, fallback: string) => (has(`svc.desc.${id}`) ? t(`svc.desc.${id}`) : has(SVC_SHARED(id)) ? t(SVC_SHARED(id)) : fallback);

export interface AlertLike { title: string; detail: string; code?: string; args?: Record<string, string | number> }
export const alertTitle = (a: AlertLike) => (a.code && has(`alert.${a.code}.t`) ? t(`alert.${a.code}.t`, a.args) : a.title);
export const alertDetail = (a: AlertLike) => (a.code && has(`alert.${a.code}.d`) ? t(`alert.${a.code}.d`, a.args && typeof a.args.err === "string" ? { ...a.args, err: errMsg(a.args.err) } : a.args) : a.detail);

export interface CleanRow { id: string; label: string; why?: string; cost?: string }
const ck = (id: string, s: "l" | "w" | "c") => `clean.cat.${id.replace(/:/g, "-")}.${s}`;
/** Katalog pembersihan: nama, alasan, dan akibat diterjemahkan lewat id entri; entri terdeteksi (tanpa kunci) memakai teks server. */
export const cleanLabel = (r: CleanRow) => (has(ck(r.id, "l")) ? t(ck(r.id, "l")) : r.label);
export const cleanWhy = (r: CleanRow) => (has(ck(r.id, "w")) ? t(ck(r.id, "w")) : (r.why ?? ""));
export const cleanCost = (r: CleanRow) => (has(ck(r.id, "c")) ? t(ck(r.id, "c")) : (r.cost ?? ""));

/** Pesan galat server (teks Indonesia apa adanya) -> kunci terjemahan. Dijaga tes: setiap pesan WriteError di internal/docker harus ada di sini. */
export const SERVER_ERRORS: Record<string, string> = {
  "id aplikasi tidak valid": "err.docker.0",
  "gagal membaca katalog aplikasi": "err.docker.1",
  "gagal membaca daftar versi (periksa koneksi ke GitHub)": "err.docker.2",
  "versi tidak valid": "err.docker.3",
  "ketik ulang id aplikasi untuk menghapus data": "err.docker.4",
  "URL tidak valid: wajib https, tanpa kredensial": "err.docker.5",
  "id sumber tidak valid": "err.docker.6",
  "permintaan tidak valid": "err.docker.7",
  "nama container tidak valid": "err.docker.8",
  "gagal membaca log container": "err.docker.9",
  "aksi: start, stop, restart, remove": "err.docker.10",
  "ketik ulang nama container untuk konfirmasi": "err.docker.11",
  "referensi image tidak valid (mis. nginx:1.27 atau postgres:17)": "err.docker.12",
  "referensi image tidak valid": "err.docker.13",
  "ketik ulang image untuk konfirmasi": "err.docker.14",
  "nama proyek tidak valid": "err.docker.15",
  "aksi harus start atau stop": "err.docker.21",
  "tujuan harus internal atau disk eksternal di /Volumes": "err.docker.19",
  "ketik hapus untuk menghapus cadangan": "err.docker.20",
  "aksi: up atau down": "err.docker.16",
  "gagal membaca log proyek": "err.docker.17",
  "gagal membaca Docker": "err.docker.18",
};
/** Pesan galat non-Docker yang dikirim server (backup offsite). Dijaga serverText.test.ts. */
export const OTHER_ERRORS: Record<string, string> = {
  "disk tujuan tidak terpasang atau salinan hilang": "err.backup.0",
  "arsip tidak ada (disk lokasinya mungkin sedang tidak terpasang)": "err.backup.1",
  "gagal membaca isi arsip": "err.backup.2",
};
export const errMsg = (msg: string) => {
  const k = SERVER_ERRORS[msg] ?? OTHER_ERRORS[msg];
  return k && has(k) ? t(k) : msg;
};

export interface AppText { id: string; desc: string; notes?: string }
/** Aplikasi katalog bawaan: deskripsi dan catatan lewat id; aplikasi dari sumber katalog lain memakai teks aslinya. */
export const appDesc = (a: AppText) => (has(`docker.app.${a.id}.d`) ? t(`docker.app.${a.id}.d`) : a.desc);
export const appNotes = (a: AppText) => (a.notes && has(`docker.app.${a.id}.n`) ? t(`docker.app.${a.id}.n`) : (a.notes ?? ""));
