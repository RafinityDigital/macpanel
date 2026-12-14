import { useEffect, useSyncExternalStore } from "react";

/**
 * Muat ulang data halaman tanpa refresh browser.
 * Setiap hook data (useLoad, usePoll, useSharedPoll) yang sedang terpasang mendaftarkan fungsi muat ulangnya di sini;
 * tombol navbar dan pintasan Shift+R memanggil semuanya sekaligus. Hanya mengulang GET yang sudah ada:
 * aksi berat seperti hitung ulang du atau scan disk tidak ikut (itu tombol masing-masing).
 */
type Task = () => Promise<unknown>;

const tasks = new Set<Task>();
/** Satu sumber yang macet (mis. disk USB yang tidak menjawab) tidak boleh membuat tombol berputar selamanya; datanya tetap diganti saat tiba. */
export const LIMIT_MS = 20000;
const wait = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
let state = { busy: false, at: 0 };
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((f) => f());

export function registerRefresh(f: Task): () => void {
  tasks.add(f);
  return () => {
    tasks.delete(f);
  };
}

/** Pasang fungsi muat ulang selama komponen terpasang. */
export function useRefreshable(f: Task) {
  useEffect(() => {
    const off = registerRefresh(f);
    return off;
  }, [f]);
}

/** Jalankan semua muat ulang yang terdaftar. Panggilan ganda saat masih berjalan diabaikan. Mengembalikan jumlah sumber data. */
export async function refreshAll(): Promise<number> {
  if (state.busy) return 0;
  const list = [...tasks];
  state = { ...state, busy: true };
  emit();
  try {
    await Promise.all(
      list.map((f) =>
        Promise.race([
          Promise.resolve()
            .then(f)
            .catch(() => undefined),
          wait(LIMIT_MS),
        ]),
      ),
    );
  } finally {
    state = { busy: false, at: Date.now() };
    emit();
  }
  return list.length;
}

export function useRefreshState() {
  return useSyncExternalStore(
    (f) => {
      listeners.add(f);
      return () => listeners.delete(f);
    },
    () => state,
  );
}

/** Untuk tes. */
export const refreshCount = () => tasks.size;
