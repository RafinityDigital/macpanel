// Sentuhan terakhir pada panel (di tab mana pun) dan sisa waktu sesi.
//
// Halaman menyegarkan datanya sendiri tiap beberapa detik, jadi server tidak bisa menghitung batasnya dari permintaan terakhir. Tiap permintaan menyebut
// sudah berapa detik panel tidak disentuh (X-Idle), dan tiap jawaban menyebut batas yang berlaku sekarang (X-Idle-Limit) serta sisa sampai batas mutlak
// 12 jam (X-Session-Left). Yang mengakhiri sesi tetap server; hitungan di sini hanya untuk memberi tahu sebelum itu terjadi.

/** Peringatan tampil selama menit terakhir. */
export const WARN_SEC = 60;
const KEY = "panel-touched";
const SHARE_MS = 1000; // pointermove datang puluhan kali per detik; tab lain cukup tahu sekali per detik

let mine = Date.now();
let sharedAt = 0;
let held = false;
let limit = 0; // detik; 0 = belum masuk, atau server tidak menyebutnya
let ends = 0;

function share() {
  sharedAt = mine;
  try {
    localStorage.setItem(KEY, String(mine));
  } catch {
    /* penyimpanan terblokir: tab ini menghitung sendiri */
  }
}

function touch() {
  if (held) return;
  mine = Date.now();
  if (Math.abs(mine - sharedAt) >= SHARE_MS) share();
}

if (typeof window !== "undefined") {
  for (const ev of ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"]) window.addEventListener(ev, touch, { capture: true, passive: true });
}

/** Sentuhan terakhir di tab mana pun. Nilai dari masa depan (jam komputer dimundurkan) diabaikan. */
function lastTouch(): number {
  const now = Date.now();
  mine = Math.min(mine, now);
  let other = 0;
  try {
    other = Number(localStorage.getItem(KEY)) || 0;
  } catch {
    /* lihat share() */
  }
  return other <= now ? Math.max(mine, other) : mine;
}

export const idleSeconds = (): number => Math.floor((Date.now() - lastTouch()) / 1000);

/** Selama peringatan tampil, tetikus yang bergerak menuju tombolnya bukan jawaban: hanya tombol itu, atau pemakaian di tab lain, yang memperpanjang. */
export const holdTouch = (on: boolean) => {
  held = on;
};

/** Pemakai memilih tetap masuk. */
export function stay() {
  held = false;
  mine = Date.now();
  share();
}

/** Dipanggil untuk tiap jawaban server. */
export function noteSession(h: Headers | undefined) {
  const l = Number(h?.get("X-Idle-Limit"));
  const left = Number(h?.get("X-Session-Left"));
  if (!(l > 0) || !(left > 0)) return;
  limit = l;
  ends = Date.now() + left * 1000;
}

export function forgetSession() {
  limit = 0;
  held = false;
}

/** max = batas mutlak sejak masuk; tidak bisa diperpanjang. */
export interface TimeLeft {
  sec: number;
  why: "idle" | "max";
  /** Batas tanpa sentuhan yang berlaku, dalam detik. */
  limit: number;
}

export function timeLeft(): TimeLeft | null {
  if (!limit) return null;
  const now = Date.now();
  const idle = (lastTouch() - now) / 1000 + limit;
  const max = (ends - now) / 1000;
  // Tetap masuk tidak ada gunanya bila batas mutlaknya menyusul dalam menit yang sama.
  return { sec: Math.ceil(Math.min(idle, max)), why: max - idle > WARN_SEC ? "idle" : "max", limit };
}
