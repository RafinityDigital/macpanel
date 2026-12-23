import { useCallback, useEffect, useReducer } from "react";
import { errText } from "./api";
import { registerRefresh } from "./refresh";

/**
 * Polling yang dibagi per kunci: halaman dan header yang membaca data yang sama (layanan, peringatan, sistem) memakai SATU permintaan dan SATU timer,
 * dan data terakhir tetap ada saat pindah halaman (tampil seketika, lalu disegarkan di latar belakang bila sudah basi).
 */
interface Entry<T> {
  data: T | null;
  error: string;
  loading: boolean;
  at: number;
  inflight: Promise<void> | null;
  /** Permintaan susulan yang sudah dijanjikan (lihat reloadAfter). */
  again: Promise<void> | null;
  subs: Set<() => void>;
  timer: ReturnType<typeof setInterval> | null;
  every: number;
  fn: () => Promise<T>;
}

/** Data yang lebih muda dari ini dianggap segar saat komponen baru dipasang (tanpa permintaan baru). */
export const FRESH_MS = 5000;
const store = new Map<string, Entry<unknown>>();

function entry<T>(key: string, fn: () => Promise<T>, every: number): Entry<T> {
  let e = store.get(key) as Entry<T> | undefined;
  if (!e) {
    e = { data: null, error: "", loading: true, at: 0, inflight: null, again: null, subs: new Set(), timer: null, every, fn };
    store.set(key, e as Entry<unknown>);
  }
  e.fn = fn;
  return e;
}

function load<T>(e: Entry<T>): Promise<void> {
  if (e.inflight) return e.inflight;
  e.inflight = (async () => {
    try {
      e.data = await e.fn();
      e.error = "";
      e.at = Date.now();
    } catch (x) {
      e.error = errText(x);
    } finally {
      e.loading = false;
      e.inflight = null;
      e.subs.forEach((f) => f());
    }
  })();
  return e.inflight;
}

/** Muat ulang setelah sebuah aksi. Permintaan yang sudah di jalan mungkin dibaca server SEBELUM aksi itu, jadi hasilnya belum cukup:
 *  satu permintaan lagi menyusul setelahnya. Panggilan bersamaan tetap berbagi satu permintaan susulan. */
function reloadAfter<T>(e: Entry<T>): Promise<void> {
  if (!e.inflight) return load(e);
  e.again ??= e.inflight.then(() => {
    e.again = null;
    return load(e);
  });
  return e.again;
}

/** Hapus semua data tersimpan (dipanggil saat keluar/sesi habis supaya data akun lain tidak tampil). */
export function clearSharedPolls() {
  for (const e of store.values()) if (e.timer) clearInterval(e.timer);
  store.clear();
}

export function useSharedPoll<T>(key: string, fn: () => Promise<T>, everyMs: number) {
  const [, force] = useReducer((n: number) => n + 1, 0);
  const e = entry(key, fn, everyMs);
  useEffect(() => {
    const cur = entry(key, fn, everyMs);
    cur.every = Math.min(cur.every, everyMs);
    cur.subs.add(force);
    const unreg = registerRefresh(() => load(cur)); // tombol Muat ulang navbar; inflight yang sama dipakai bersama
    if (Date.now() - cur.at > FRESH_MS) void load(cur);
    if (!cur.timer) {
      cur.timer = setInterval(() => {
        if (document.visibilityState === "visible" && cur.subs.size) void load(cur);
      }, cur.every);
    }
    return () => {
      unreg();
      cur.subs.delete(force);
      if (!cur.subs.size && cur.timer) {
        clearInterval(cur.timer);
        cur.timer = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, everyMs]);
  const reload = useCallback(() => reloadAfter(entry(key, fn, everyMs)), [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return { data: e.data, error: e.error, loading: e.loading, reload };
}
