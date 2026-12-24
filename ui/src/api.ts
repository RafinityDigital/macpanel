import type { GetUrl, PostUrl } from "./api.gen";
import { localeTag, t } from "./i18n";
import { idleSeconds, noteSession } from "./idle";
import { NetError } from "./netError";
import { errFromBody, jobStatusText, labOutput } from "./serverText";

export class ApiError extends Error {
  status: number;
  data: any;
  constructor(status: number, message: string, data?: any) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

export const UNAUTH = "panel:unauth";
let role = "admin";
export const setRole = (r: string) => {
  role = r || "admin";
};
export const getRole = () => role;
let csrf = "";
/** Naik tiap kali masuk. Permintaan yang dikirim dengan cookie sebelumnya boleh terlambat dijawab 401; itu bukan tentang sesi yang sekarang. */
let signIns = 0;
export const setCsrf = (t: string) => {
  if (t !== csrf) signIns++;
  csrf = t;
};

type StepUp = () => Promise<boolean>;
let stepUp: StepUp | null = null;
export const setStepUpHandler = (h: StepUp) => {
  stepUp = h;
};

/** Satu permintaan. Jaringan putus menjadi pesan dalam bahasa UI (bukan "Failed to fetch"), dan halaman galat HTML dari nginx (502 saat panel dimulai ulang) tidak ditampilkan mentah. */
async function call(path: string, init: RequestInit): Promise<{ res: Response; data: any }> {
  let res: Response, text: string;
  const era = signIns;
  try {
    res = await fetch(path, { credentials: "same-origin", ...init, headers: { ...init.headers, "X-Idle": String(idleSeconds()) } });
    text = await res.text();
  } catch {
    throw new NetError(t("net.offline"));
  }
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text.trimStart().startsWith("<") ? null : { error: text.slice(0, 200) };
  }
  if (sessionOver(res.status, path)) {
    if (era === signIns) window.dispatchEvent(new Event(UNAUTH));
  } else noteSession(res.headers);
  return { res, data };
}

function send(method: string, path: string, body?: unknown): Promise<{ res: Response; data: any }> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = csrf;
  return call(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
}

/** 401 berarti sesi habis, kecuali di dua langkah masuk (di sana artinya kata sandi atau kode salah). Verifikasi ulang (stepup) menjawab 400 untuk kata sandi salah. */
const sessionOver = (status: number, path: string) => status === 401 && path !== "/api/auth/login" && path !== "/api/auth/totp";

/** Server meminta verifikasi kata sandi ulang: kode stabil, atau teks lama untuk server tanpa kode. */
const needsStepUp = (status: number, data: any) =>
  status === 403 && (data?.code === "err.core.password_reverification_required" || (typeof data?.error === "string" && data.error.includes("kata sandi ulang")));

/** Semua panggilan ke server. Bila server meminta verifikasi kata sandi ulang, tampilkan dialog lalu ulangi sekali. */
export async function api<T = any>(method: string, path: string, body?: unknown): Promise<T> {
  let { res, data } = await send(method, path, body);
  if (needsStepUp(res.status, data) && stepUp) {
    if (await stepUp()) ({ res, data } = await send(method, path, body));
  }
  if (!res.ok) throw new ApiError(res.status, data?.error || `HTTP ${res.status}`, data);
  return data as T;
}

/** Unggah berkas mentah (dump SQL). Tanpa JSON; ulang sekali bila server minta kata sandi ulang. */
export async function upload<T = any>(path: string, file: File): Promise<T> {
  const once = () => call(path, { method: "POST", headers: { "Content-Type": "application/octet-stream", "X-CSRF-Token": csrf }, body: file });
  let { res, data } = await once();
  if (needsStepUp(res.status, data) && stepUp) {
    if (await stepUp()) ({ res, data } = await once());
  }
  if (!res.ok) throw new ApiError(res.status, data?.error || `HTTP ${res.status}`, data);
  return data as T;
}

// Path diperiksa saat kompilasi terhadap tabel rute Go (api.gen.ts, dihasilkan oleh `make gen-api`):
// salah ketik atau rute yang sudah dihapus di server membuat `tsc` gagal, bukan 404 saat dipakai.
export const get = <T = any>(p: GetUrl) => api<T>("GET", p);
export const post = <T = any>(p: PostUrl, b: unknown = {}) => api<T>("POST", p, b);

/** Pesan galat yang aman ditampilkan, termasuk keluaran aksi (422). Kode galat server diterjemahkan ke bahasa UI;
 *  aksi yang gagal (job tercatat, tanpa field error) memakai status job sebagai judul, keluaran lab apa adanya di bawahnya. */
export function errText(e: unknown): string {
  if (e instanceof ApiError) {
    const out = typeof e.data?.output === "string" ? labOutput(e.data.output.trim()) : "";
    const st = !e.data?.error && typeof e.data?.status === "string" ? jobStatusText(e.data.status) : "";
    const msg = st || errFromBody(e.data, e.message);
    return out ? `${msg}\n${out}` : msg;
  }
  return e instanceof Error ? e.message : String(e);
}

export function fmtTime(unix: number): string {
  if (!unix) return "-";
  return new Date(unix * 1000).toLocaleString(localeTag(), { dateStyle: "medium", timeStyle: "short" });
}
