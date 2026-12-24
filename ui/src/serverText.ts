import { localeTag, t } from "./i18n";
import { LOCALES, currentLang, currentTld, DEFAULT_LANG } from "./i18n";

/** Teks yang dibuat server: terjemahkan lewat kunci stabil (id layanan, kode peringatan); bila belum ada terjemahannya pakai teks server apa adanya. */
const has = (k: string) => k in (LOCALES[currentLang()]?.messages ?? {});

/** Semua versi PHP-FPM berbagi deskripsi yang sama: versi baru tanpa kunci sendiri memakai teks php-8.5, bukan teks Indonesia dari server. */
const SVC_SHARED = (id: string) => (id.startsWith("php-") ? "svc.desc.php-8.5" : "");
export const svcDesc = (id: string, fallback: string) => (has(`svc.desc.${id}`) ? t(`svc.desc.${id}`) : has(SVC_SHARED(id)) ? t(SVC_SHARED(id)) : fallback);

export interface AlertLike { title: string; detail: string; code?: string; args?: Record<string, string | number> }
export const alertTitle = (a: AlertLike) => (a.code && has(`alert.${a.code}.t`) ? t(`alert.${a.code}.t`, a.args) : a.title);
/** Sisa ruang dari server ("58.2") mengikuti desimal bahasa UI. Hanya `free`: argumen lain bisa berupa versi ("8.4"), yang titiknya bukan desimal. */
const alertArgs = (args: AlertLike["args"]) => {
  if (!args) return args;
  const out = { ...args };
  if (typeof args.err === "string") out.err = errMsg(args.err);
  if (/^\d+\.\d+$/.test(String(args.free))) out.free = Number(args.free).toLocaleString(localeTag());
  return out;
};
export const alertDetail = (a: AlertLike) => (a.code && has(`alert.${a.code}.d`) ? t(`alert.${a.code}.d`, alertArgs(a.args)) : a.detail);

export interface CleanRow { id: string; label: string; why?: string; cost?: string }
const ck = (id: string, s: "l" | "w" | "c") => `clean.cat.${id.replace(/:/g, "-")}.${s}`;
/** Katalog pembersihan: nama, alasan, dan akibat diterjemahkan lewat id entri; entri terdeteksi (tanpa kunci) memakai teks server. */
export const cleanLabel = (r: CleanRow) => (has(ck(r.id, "l")) ? t(ck(r.id, "l")) : r.label);
export const cleanWhy = (r: CleanRow) => (has(ck(r.id, "w")) ? t(ck(r.id, "w")) : (r.why ?? ""));
export const cleanCost = (r: CleanRow) => (has(ck(r.id, "c")) ? t(ck(r.id, "c")) : (r.cost ?? ""));

// ---------- teks server mentah -> kunci ----------
// Kamus bahasa dasar (id) memuat teks server apa adanya: err.* dibuat `make gen-api` dari katalog Go (internal/core/errtexts.go),
// policy.* dan lab.* adalah penolakan dan alasan dari CLI lab, jobsum.* baris ringkasan lab tanpa awalannya, joblog.* baris log lainnya. {x} = bagian yang berubah.
// Indeks balik ini mencocokkan teks mentah ke kunci. Kelengkapannya dijaga cli/tests/test_server_texts.py dan errtexts_test.go.

interface Pattern { key: string; re: RegExp; names: string[]; fixed: number; /** Potongan tetap terpanjang: disaring dulu dengan includes(), jauh lebih murah daripada RegExp untuk log ribuan baris. */ lit: string }
interface Index { exact: Map<string, string>; pats: Pattern[] }
const indexes = new Map<string, Index>();
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

function index(prefixes: readonly string[]): Index {
  const id = prefixes.join("|");
  const hit = indexes.get(id);
  if (hit) return hit;
  const idx: Index = { exact: new Map(), pats: [] };
  for (const [key, msg] of Object.entries(LOCALES[DEFAULT_LANG].messages)) {
    if (!prefixes.some((p) => key.startsWith(p)) || key.endsWith(".one")) continue; // .one = bentuk tunggal en; teks id-nya sama dengan kunci dasarnya
    const names: string[] = [];
    let src = "";
    let prev = 0;
    let fixed = 0;
    for (const m of msg.matchAll(/\{(\w+)\}/g)) {
      const at = m.index ?? 0;
      src += esc(msg.slice(prev, at)) + "([\\s\\S]*?)";
      fixed += at - prev;
      names.push(m[1]);
      prev = at + m[0].length;
    }
    if (!names.length) {
      idx.exact.set(msg, key);
      continue;
    }
    src += esc(msg.slice(prev));
    fixed += msg.length - prev;
    idx.pats.push({ key, re: new RegExp(`^${src}$`), names, fixed, lit: msg.split(/\{\w+\}/).reduce((a, b) => (b.length > a.length ? b : a), "") });
  }
  idx.pats.sort((a, b) => b.fixed - a.fixed); // pola paling spesifik dulu, sama dengan core.ErrCode di Go
  indexes.set(id, idx);
  return idx;
}

/** "disk X tidak terpasang" bukan "{name} terpasang" dengan nama "disk X tidak": pola yang memotong kalimat tepat sesudah kata ini dilewati. */
const CUT = /(?:^|\s)(?:tidak|belum|bukan|sudah|sedang)$/i;

/** Cocokkan teks mentah server ke kunci berawalan salah satu prefix ("err.", "jobsum.", ...). null bila tidak dikenal. least = panjang minimal bagian tetapnya. */
export function matchServerText(prefix: string | readonly string[], text: string, least = 0): { key: string; args: Record<string, string> } | null {
  const idx = index(typeof prefix === "string" ? [prefix] : prefix);
  const k = text.length >= least ? idx.exact.get(text) : undefined;
  if (k) return { key: k, args: {} };
  for (const p of idx.pats) {
    if (p.fixed < least) break; // urut dari yang terpanjang
    if (!text.includes(p.lit)) continue;
    const m = p.re.exec(text);
    // {term} hanya cocok dengan kata tetap yang terdaftar: "--cron: jam: di luar rentang" adalah alasan di dalam "--cron: {a}", bukan term "--cron: jam"
    if (!m || p.names.some((n, i) => n === "term" && !(`job.word.${m[i + 1]}` in LOCALES[DEFAULT_LANG].messages))) continue;
    if (p.names.some((_, i) => CUT.test(m[i + 1]) && !text.endsWith(m[i + 1]))) continue;
    const args: Record<string, string> = {};
    p.names.forEach((n, i) => {
      args[n] = m[i + 1];
    });
    return { key: p.key, args };
  }
  return null;
}

/** Galat dari katalog Go (err.*), penolakan katalog dan kebijakan Docker (policy.*), dan alasan CLI lab (lab.*): satu indeks supaya pola paling spesifik menang. */
const ERR = ["err.", "policy.", "lab."] as const;
const SUM = ["jobsum."] as const;
const LOG = ["joblog."] as const;
/** Potongan di dalam pesan lain: kata keadaan dari baris ringkasan ("menyala", "sudah aktif") atau dari log ("alat CLI", "batas IP"). */
const NESTED = ["jobsum.", "joblog."] as const;
const matchErr = (text: string) => matchServerText(ERR, text);

/** Placeholder yang isinya kata tetap dari lab (job.word.*). Nama lain bisa berisi nama situs atau paket, jadi tidak disentuh. */
const WORD_ARGS = new Set(["term", "when", "state", "label"]);

/** Argumen yang sendiri berupa pesan server (mis. "ditolak kebijakan: {err}") ikut diterjemahkan, paling dalam dua tingkat.
 *  status = status job ("job masih {status}"); list = beberapa pesan yang dipisah "; "; steps = nama langkah yang dipisah ", ".
 *  n berupa angka dikirim sebagai angka supaya bentuk tunggal (.one) berlaku. */
function trArgs(args: Record<string, string | number> | undefined, depth: number): Record<string, string | number> {
  const out: Record<string, string | number> = {};
  const n = typeof args?.n === "string" && /^\d{1,15}$/.test(args.n) ? Number(args.n) : undefined;
  const count: Record<string, number> = n === undefined ? {} : { n };
  for (const [k, v] of Object.entries(args ?? {})) {
    if (k === "tld") continue; // akhiran domain yang berlaku diisi format(); teks CLI bisa masih menulis .lab
    if (typeof v !== "string") out[k] = v;
    else if (k === "n" && n !== undefined) out[k] = n;
    else if (k === "status" && has(`job.status.${v}`)) out[k] = t(`job.status.${v}`).toLowerCase();
    else if (WORD_ARGS.has(k) && has(`job.word.${v}`)) out[k] = t(`job.word.${v}`, count);
    else if (k === "steps") out[k] = v.split(", ").map((x) => (has(`job.word.${x}`) ? t(`job.word.${x}`, { n: 1 }) : x)).join(", ");
    else if (depth >= 2) out[k] = v;
    else if (k === "list") out[k] = v.split("; ").map((x) => errMsgAt(x, depth + 1)).join("; ");
    else out[k] = errMsgAt(v, depth + 1);
  }
  return out;
}

/** Awalan baris galat dari die() di CLI lab. */
const LAB = "lab: ";

function errMsgAt(msg: string, depth: number): string {
  const m = matchErr(msg) ?? (msg.startsWith(LAB) ? matchErr(msg.slice(LAB.length)) : null) ?? (depth > 0 ? matchServerText(NESTED, msg) : null);
  if (m && has(m.key)) return t(m.key, trArgs(m.args, depth));
  if (depth > 0 && msg.includes("; ")) return msg.split("; ").map((x) => errMsgAt(x, depth)).join("; ");
  // Pesan beberapa baris: baris pertama dari lab, sisanya keluaran alat apa adanya.
  const nl = msg.indexOf("\n");
  return nl > 0 ? errMsgAt(msg.slice(0, nl), depth) + msg.slice(nl) : msg;
}

/** Pesan galat server (teks Indonesia mentah) dalam bahasa UI; pesan yang tidak dikenal (keluaran lab/OS) tampil apa adanya.
 *  Penolakan CLI lab ("lab: <pesan>") yang terdaftar ikut diterjemahkan, tanpa awalan "lab: ". */
export const errMsg = (msg: string) => errMsgAt(msg, 0);

/** Baris "lab: <pesan>" (atau penolakan addsite.sh, yang tidak berawalan) yang terdaftar -> terjemahannya; selain itu null (baris tampil apa adanya). */
export function labErrLine(line: string): string | null {
  const raw = line.trim();
  const m = raw.startsWith(LAB) ? matchErr(raw.slice(LAB.length)) : matchServerText("lab.addsite.", raw);
  return m && has(m.key) ? t(m.key, trArgs(m.args, 0)) : null;
}

/** Baris penolakan lab yang dikenal -> terjemahannya. Di bahasa dasar barisnya tetap seperti aslinya, termasuk awalan "lab: ". */
function refusal(line: string): string {
  const tr = labErrLine(line);
  return tr === null || line.trim().endsWith(tr) ? line : tr;
}

/** Alasan yang dicetak sebagai baris biasa dikenali hanya bila bagian tetapnya cukup panjang: "{a}: {b}" cocok dengan keluaran alat apa pun, dan satu kata seperti
 *  "menyala" bisa saja dicetak aplikasi pengguna. */
const LOG_FIXED = 12;

/** Satu baris log pekerjaan (tanpa indentasi) dalam bahasa UI; null bila bukan baris lab yang dikenal. */
function logText(body: string): string | null {
  const m = matchServerText(LOG, body);
  if (m && has(m.key)) return t(m.key, trArgs(m.args, 0));
  const lab = labErrLine(body);
  if (lab !== null) return lab;
  const s = summaryLine(body);
  if (s) return `${s.label}: ${s.text}`;
  const r = matchServerText(ERR, body, LOG_FIXED) ?? matchServerText(SUM, body, LOG_FIXED);
  return r && has(r.key) ? t(r.key, trArgs(r.args, 0)) : null;
}

/** Log yang sedang berjalan dibaca ulang tiap beberapa detik; baris yang sudah diterjemahkan tidak dicocokkan lagi. */
const seen = new Map<string, string>();
let seenFor = "";

function logLine(line: string): string {
  const body = line.trim();
  if (!body) return line;
  const hit = seen.get(line);
  if (hit !== undefined) return hit;
  const tr = logText(body);
  const out = tr === null ? line : line.slice(0, line.indexOf(body)) + tr;
  if (seen.size > 20000) seen.clear();
  seen.set(line, out);
  return out;
}

/** Keluaran job mentah dalam bahasa UI, baris demi baris: log, ringkasan, dan penolakan lab yang dikenal diterjemahkan; baris lain (keluaran alat, OS) dan bahasa dasar
 *  tidak diubah. Hanya untuk ditampilkan: yang disalin pengguna tetap keluaran aslinya. */
export function labOutput(out: string): string {
  const lang = currentLang();
  const at = `${lang} ${currentTld()}`; // terjemahan memuat akhiran domain yang berlaku
  if (at !== seenFor) {
    seen.clear();
    seenFor = at;
  }
  return out.split("\n").map(lang === DEFAULT_LANG ? refusal : logLine).join("\n");
}

/** Badan JSON galat server: pakai "code"/"args" bila ada terjemahannya, selain itu cocokkan teks "error" (atau fallback). */
export function errFromBody(data: { error?: unknown; code?: unknown; args?: unknown } | null | undefined, fallback: string): string {
  const code = typeof data?.code === "string" ? data.code : "";
  const args = data?.args && typeof data.args === "object" ? (data.args as Record<string, string>) : undefined;
  if (code.startsWith("err.") && has(code)) return t(code, trArgs(args, 0));
  return errMsg(typeof data?.error === "string" && data.error ? data.error : fallback);
}

// ---------- status dan ringkasan job ----------
/** Status job dari server (antre, berjalan, ok, gagal, timeout, terputus, sebagian) dalam bahasa UI; status tak dikenal apa adanya. */
export const jobStatusText = (s: string) => (has(`job.status.${s}`) ? t(`job.status.${s}`) : s);

/** Awalan baris ringkasan lab yang dikenali, dari yang paling panjang. Isi log di sekitarnya tidak diubah. */
const SUM_PREFIX: [string, string][] = [
  ["GAGAL pada langkah", "failStep"],
  ["SEBAGIAN BERHASIL.", "partial"],
  ["PERINGATAN KERAS:", "strong"],
  ["PERINGATAN:", "warn"],
  ["PERINGATAN", "warn"], // backup.sh: "PERINGATAN LOKASI BACKUP: ...", "PERINGATAN OFFSITE: ..."
  ["SELESAI:", "done"],
  ["GAGAL:", "fail"],
  ["SARAN:", "tip"],
  ["OK:", "ok"],
];
export type SumKind = "ok" | "done" | "fail" | "failStep" | "partial" | "warn" | "strong" | "tip";
export interface SumLine { kind: SumKind; label: string; text: string; raw: string }

/** Teks ringkasan atau butir masalah lab dalam bahasa UI: jobsum.* dulu, lalu alasan yang juga dipakai die(). null bila tidak dikenal. */
function sumText(body: string): string | null {
  const m = body ? (matchServerText(SUM, body) ?? matchErr(body)) : null;
  return m && has(m.key) ? t(m.key, trArgs(m.args, 0)) : null;
}

/** Satu baris keluaran lab -> baris ringkasan terjemahan bila berawalan OK:/GAGAL:/PERINGATAN (KERAS):/SARAN:/SELESAI:. */
export function summaryLine(line: string): SumLine | null {
  const raw = line.trim();
  for (const [p, kind] of SUM_PREFIX) {
    if (!raw.startsWith(p)) continue;
    const body = raw.slice(p.length).trim();
    return { kind: kind as SumKind, label: t(`job.sum.${kind}`), text: sumText(body) ?? body, raw };
  }
  // Penolakan lab ("lab: <pesan>") yang terdaftar juga menjadi baris ringkasan Gagal.
  const lab = labErrLine(raw);
  return lab === null ? null : { kind: "fail", label: t("job.sum.fail"), text: lab, raw };
}

/** Alasan satu baris job gagal (dari daftar job) dalam bahasa UI: penolakan lab, baris GAGAL, butir masalah, atau baris log yang dikenal; selain itu apa adanya. */
export function failReason(raw: string): string {
  return summaryLine(raw)?.text ?? sumText(raw) ?? (raw.startsWith(LAB) ? raw.slice(LAB.length) : labOutput(raw));
}

/** Jalur berkas dari keluaran `lab db dump` ("OK: <jalur> (<n> byte)"); "" bila barisnya tidak ada. */
export function dumpPath(out: string): string {
  for (const l of out.split("\n")) {
    const m = l.startsWith("OK: ") ? matchServerText("jobsum.db_dumped", l.slice(4).trim()) : null;
    if (m) return m.args.path;
  }
  return "";
}

// ---------- log audit ----------
/** Satu bagian detail audit; beberapa bagian dipisah "; " (pembaruan otomatis) atau ", " (pengaturan notifikasi). */
function auditPart(s: string): string {
  if (s.includes("; ")) return s.split("; ").map(auditPart).join("; ");
  const m = matchServerText("audit.det.", s);
  if (m && has(m.key)) return t(m.key, trArgs(m.args, 2));
  return s.includes(", ") ? s.split(", ").map(auditPart).join(", ") : s;
}

/** Detail catatan audit ("lokal -> mulai", "2 sesi") dalam bahasa UI. Nama situs, berkas, dan nilai lain apa adanya; "-" (aksi tanpa sasaran) dibuang. */
export function auditDetail(raw: string): string {
  const at = raw.lastIndexOf(" -> ");
  const st = at < 0 ? "" : `audit.det.st.${raw.slice(at + 4)}`;
  if (!st || !has(st)) return auditPart(raw);
  const what = raw.slice(0, at).trim();
  return what && what !== "-" ? `${auditPart(what)} -> ${t(st)}` : t(st);
}

/** Pelaku di log audit: nama akun apa adanya, "otomatis" (pembaruan terjadwal) diterjemahkan. */
export const auditUser = (user: string) => (has(`audit.user.${user}`) ? t(`audit.user.${user}`) : user);

export interface AppText { id: string; desc: string; notes?: string }
/** Aplikasi katalog bawaan: deskripsi dan catatan lewat id; aplikasi dari sumber katalog lain memakai teks aslinya. */
export const appDesc = (a: AppText) => (has(`docker.app.${a.id}.d`) ? t(`docker.app.${a.id}.d`) : a.desc);
export const appNotes = (a: AppText) => (a.notes && has(`docker.app.${a.id}.n`) ? t(`docker.app.${a.id}.n`) : (a.notes ?? ""));
