import { useCallback, useRef, useState } from "react";
import { isActive, useTrackedJobs } from "../../jobs";

/**
 * Tombol yang sedang bekerja, per kunci. Satu string "busy" tidak cukup: aksi kedua menimpa yang pertama,
 * jadi tombol pertama aktif lagi padahal permintaannya belum selesai. Panggilan ganda dengan kunci yang sama diabaikan.
 */
export function useBusy() {
  const [keys, setKeys] = useState<ReadonlySet<string>>(new Set());
  const live = useRef(new Set<string>());
  const run = useCallback(async (key: string, fn: () => Promise<unknown>) => {
    if (live.current.has(key)) return;
    live.current.add(key);
    setKeys(new Set(live.current));
    try {
      await fn();
    } finally {
      live.current.delete(key);
      setKeys(new Set(live.current));
    }
  }, []);
  return { has: (key: string) => keys.has(key), run };
}

/** Apakah job dengan label ini masih antre/berjalan. Tetap benar setelah pindah halaman, karena daftar job dipegang aplikasi. */
export function useJobActive() {
  const jobs = useTrackedJobs();
  return (label: string) => jobs.some((j) => j.label === label && isActive(j.status));
}

/**
 * Buang jawaban yang datang setelah pilihannya diganti. useLoad menyimpan jawaban mana pun yang tiba terakhir,
 * jadi permintaan lama yang lambat bisa menimpa isi pilihan baru.
 */
export function useLatest(key: string) {
  const now = useRef(key);
  now.current = key;
  return <T,>(p: Promise<T>): Promise<T> => {
    const mine = key;
    const never = new Promise<T>(() => {});
    return p.then(
      (v) => (now.current === mine ? v : never),
      (e) => {
        if (now.current !== mine) return never;
        throw e;
      },
    );
  };
}
