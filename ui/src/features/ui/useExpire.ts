import { useEffect, useRef } from "react";

/** Pesan hasil satu aksi bukan keadaan, jadi hilang sendiri: yang berhasil sebentar, yang gagal cukup lama untuk dibaca.
 *  Keadaan yang masih berlangsung tidak memakai ini; ia ditulis dari datanya. Pesan di dalam dialog juga tidak, karena formulirnya masih diisi. */
export const OK_MS = 10_000;
export const BAD_MS = 30_000;

/** Waktunya baru dihitung selama halaman terlihat, supaya pesan tidak habis sebelum sempat dibaca. */
export function useExpire(value: unknown, clear: () => void, ms: number = BAD_MS) {
  const ref = useRef(clear);
  ref.current = clear;
  useEffect(() => {
    if (!value) return;
    let h = 0;
    const arm = () => {
      window.clearTimeout(h);
      if (document.visibilityState !== "hidden") h = window.setTimeout(() => ref.current(), ms);
    };
    arm();
    document.addEventListener("visibilitychange", arm);
    return () => {
      window.clearTimeout(h);
      document.removeEventListener("visibilitychange", arm);
    };
  }, [value, ms]);
}

/** Bentuk umum { tone, text }: lamanya mengikuti nadanya. */
export function useNoteExpire(note: { tone: string } | null, clear: () => void) {
  useExpire(note, clear, note?.tone === "ok" ? OK_MS : BAD_MS);
}
