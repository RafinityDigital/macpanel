// Pindah tab di halaman yang sama lewat hash, tanpa menggulir ke atas dan tanpa memindahkan fokus (panah kiri/kanan di deret tab tetap jalan).
let quiet = 0; // penghitung, bukan bendera: dua ketukan cepat menghasilkan dua peristiwa hashchange

export function goTab(hash: string) {
  if (location.hash === hash) return;
  quiet++;
  location.hash = hash;
}

/** Dibaca sekali per hashchange oleh App: true = perpindahan tab, bukan perpindahan halaman. */
export function takeQuiet(): boolean {
  if (quiet === 0) return false;
  quiet--;
  return true;
}
