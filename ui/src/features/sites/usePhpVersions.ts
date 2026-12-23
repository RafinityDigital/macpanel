import { useEffect, useState } from "react";
import { get } from "../../api";

/** Tidak ada daftar versi yang di-hardcode: daftar nyata datang dari server, jadi 8.6, 8.7, dst. muncul sendiri. */
export const PHP_FALLBACK: string[] = [];

export const sortVersions = (vs: readonly string[]): string[] => [...new Set(vs)].sort((a, b) => a.split(".").map(Number).reduce((d, x, i) => d || x - Number(b.split(".")[i]), 0));

/** Daftar versi PHP untuk pilihan formulir: yang terpasang di server (terurut menurut angka); cadangan statis sampai termuat. */
export function usePhpVersions(): string[] {
  const [vs, setVs] = useState<string[]>(PHP_FALLBACK);
  useEffect(() => {
    let off = false;
    get<{ php: { version: string; installed: boolean }[] }>("/api/php")
      .then((r) => {
        const got = r.php.filter((p) => p.installed).map((p) => p.version);
        if (!off && got.length > 0) setVs(sortVersions(got));
      })
      .catch(() => {});
    return () => {
      off = true;
    };
  }, []);
  return vs;
}

/** a >= b untuk versi "mayor.minor" (angka, bukan teks: 8.10 lebih baru dari 8.5). */
export const phpAtLeast = (a: string, b: string): boolean => {
  const [a1 = 0, a2 = 0] = a.split(".").map(Number);
  const [b1 = 0, b2 = 0] = b.split(".").map(Number);
  return a1 > b1 || (a1 === b1 && a2 >= b2);
};

/** Versi bawaan formulir: PHP CLI default server bila terpasang, kalau tidak yang terbaru terpasang; kosong sampai data termuat. */
export const pickPreferred = (def: string, installed: readonly string[]): string => {
  const vs = sortVersions(installed);
  return def && vs.includes(def) ? def : (vs[vs.length - 1] ?? "");
};

export function usePhpPreferred(): string {
  const [v, setV] = useState("");
  useEffect(() => {
    let off = false;
    get<{ default: string; installed: string[] }>("/api/php/default")
      .then((r) => {
        if (!off) setV(pickPreferred(r.default, r.installed));
      })
      .catch(() => {});
    return () => {
      off = true;
    };
  }, []);
  return v;
}

/** true hanya bila server sudah menjawab dan memang belum ada PHP terpasang (bukan saat masih memuat atau gagal). */
export function useNoPhp(): boolean {
  const [none, setNone] = useState(false);
  useEffect(() => {
    let off = false;
    get<{ php: { installed: boolean }[] }>("/api/php")
      .then((r) => {
        if (!off) setNone(!r.php.some((p) => p.installed));
      })
      .catch(() => {});
    return () => {
      off = true;
    };
  }, []);
  return none;
}
