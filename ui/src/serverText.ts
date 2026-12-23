import { t } from "./i18n";
import { LOCALES, currentLang, DEFAULT_LANG } from "./i18n";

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

// ---------- teks server mentah -> kunci ----------
// Kamus bahasa dasar (id) memuat teks server apa adanya: err.* dibuat `make gen-api` dari katalog Go (internal/core/errtexts.go),
// jobsum.* adalah baris ringkasan lab tanpa awalannya. {x} = bagian yang berubah. Indeks balik ini mencocokkan teks mentah ke kunci.

interface Pattern { key: string; re: RegExp; names: string[]; fixed: number }
interface Index { exact: Map<string, string>; pats: Pattern[] }
const indexes = new Map<string, Index>();
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

function index(prefix: string): Index {
  const hit = indexes.get(prefix);
  if (hit) return hit;
  const idx: Index = { exact: new Map(), pats: [] };
  for (const [key, msg] of Object.entries(LOCALES[DEFAULT_LANG].messages)) {
    if (!key.startsWith(prefix)) continue;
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
    idx.pats.push({ key, re: new RegExp(`^${src}$`), names, fixed });
  }
  idx.pats.sort((a, b) => b.fixed - a.fixed); // pola paling spesifik dulu, sama dengan core.ErrCode di Go
  indexes.set(prefix, idx);
  return idx;
}

/** Cocokkan teks mentah server ke kunci berawalan prefix ("err." atau "jobsum."). null bila tidak dikenal. */
export function matchServerText(prefix: string, text: string): { key: string; args: Record<string, string> } | null {
  const idx = index(prefix);
  const k = idx.exact.get(text);
  if (k) return { key: k, args: {} };
  for (const p of idx.pats) {
    const m = p.re.exec(text);
    if (!m) continue;
    const args: Record<string, string> = {};
    p.names.forEach((n, i) => {
      args[n] = m[i + 1];
    });
    return { key: p.key, args };
  }
  return null;
}

/** Galat dari katalog Go (err.*) atau penolakan katalog dan kebijakan Docker dari CLI (policy.*). */
const matchErr = (text: string) => matchServerText("err.", text) ?? matchServerText("policy.", text);

/** Argumen yang sendiri berupa pesan server (mis. "ditolak kebijakan: {err}") ikut diterjemahkan, paling dalam dua tingkat.
 *  Argumen bernama status adalah status job ("job masih {status}"); list = beberapa pesan yang dipisah "; ". */
function trArgs(args: Record<string, string | number> | undefined, depth: number): Record<string, string | number> {
  const out: Record<string, string | number> = {};
  for (const [k, v] of Object.entries(args ?? {})) {
    if (k === "status" && typeof v === "string" && has(`job.status.${v}`)) out[k] = t(`job.status.${v}`).toLowerCase();
    else if (k === "list" && typeof v === "string" && depth < 2) out[k] = v.split("; ").map((x) => errMsgAt(x, depth + 1)).join("; ");
    else out[k] = typeof v === "string" && depth < 2 ? errMsgAt(v, depth + 1) : v;
  }
  return out;
}

/** Awalan baris galat dari die() di CLI lab. */
const LAB = "lab: ";

function errMsgAt(msg: string, depth: number): string {
  const m = matchErr(msg) ?? (msg.startsWith(LAB) ? matchErr(msg.slice(LAB.length)) : null);
  return m && has(m.key) ? t(m.key, trArgs(m.args, depth)) : msg;
}

/** Pesan galat server (teks Indonesia mentah) dalam bahasa UI; pesan yang tidak dikenal (keluaran lab/OS) tampil apa adanya.
 *  Penolakan CLI lab ("lab: <pesan>") yang terdaftar di katalog err.* ikut diterjemahkan, tanpa awalan "lab: ". */
export const errMsg = (msg: string) => errMsgAt(msg, 0);

/** Baris "lab: <pesan>" yang pesannya terdaftar di katalog err.* -> terjemahannya; selain itu null (baris tampil apa adanya). */
export function labErrLine(line: string): string | null {
  const raw = line.trim();
  if (!raw.startsWith(LAB)) return null;
  const m = matchErr(raw.slice(LAB.length));
  return m && has(m.key) ? t(m.key, trArgs(m.args, 0)) : null;
}

/** Keluaran job mentah dengan baris penolakan lab yang dikenal diterjemahkan; baris lain (log alat, OS) dan bahasa dasar tidak diubah. */
export const labOutput = (out: string) =>
  out
    .split("\n")
    .map((l) => {
      const tr = labErrLine(l);
      return tr === null || tr === l.trim().slice(LAB.length) ? l : tr;
    })
    .join("\n");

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
  ["SELESAI:", "done"],
  ["GAGAL:", "fail"],
  ["SARAN:", "tip"],
  ["OK:", "ok"],
];
export type SumKind = "ok" | "done" | "fail" | "failStep" | "partial" | "warn" | "strong" | "tip";
export interface SumLine { kind: SumKind; label: string; text: string; raw: string }

/** Satu baris keluaran lab -> baris ringkasan terjemahan bila berawalan OK:/GAGAL:/PERINGATAN (KERAS):/SARAN:/SELESAI:.
 *  Argumen berupa kata tetap dari lab (paket, pustaka) diterjemahkan lewat job.word.*, argumen lain lewat errMsg. */
export function summaryLine(line: string): SumLine | null {
  const raw = line.trim();
  for (const [p, kind] of SUM_PREFIX) {
    if (!raw.startsWith(p)) continue;
    const body = raw.slice(p.length).trim();
    const m = body ? matchServerText("jobsum.", body) : null;
    let text = body;
    if (m && has(m.key)) {
      const args = trArgs(m.args, 0);
      for (const [k, v] of Object.entries(m.args)) if (has(`job.word.${v}`)) args[k] = t(`job.word.${v}`);
      text = t(m.key, args);
    }
    return { kind: kind as SumKind, label: t(`job.sum.${kind}`), text, raw };
  }
  // Penolakan lab ("lab: <pesan>") yang terdaftar di katalog err.* juga menjadi baris ringkasan Gagal.
  const lab = labErrLine(raw);
  return lab === null ? null : { kind: "fail", label: t("job.sum.fail"), text: lab, raw };
}

/** Alasan satu baris job gagal (dari daftar job) dalam bahasa UI: penolakan lab, baris GAGAL, atau butir masalah; selain itu apa adanya. */
export function failReason(raw: string): string {
  const s = summaryLine(raw);
  if (s) return s.text;
  const m = matchServerText("jobsum.", raw);
  if (m && has(m.key)) return t(m.key, m.args);
  return raw.startsWith(LAB) ? raw.slice(LAB.length) : raw;
}

export interface AppText { id: string; desc: string; notes?: string }
/** Aplikasi katalog bawaan: deskripsi dan catatan lewat id; aplikasi dari sumber katalog lain memakai teks aslinya. */
export const appDesc = (a: AppText) => (has(`docker.app.${a.id}.d`) ? t(`docker.app.${a.id}.d`) : a.desc);
export const appNotes = (a: AppText) => (a.notes && has(`docker.app.${a.id}.n`) ? t(`docker.app.${a.id}.n`) : (a.notes ?? ""));
