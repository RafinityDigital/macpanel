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

// Bagian yang pindah tempat. Tautan lama (penanda, peringatan yang sudah terkirim) tetap sampai ke isinya.
const MOVED: Record<string, string> = {
  "#/sistem/docker": "#/docker",
  "#/sistem/uninstall": "#/pengaturan/uninstall",
  "#/sistem/disk/swap": "#/sistem/memori/swap",
  "#/sistem/proxy/dns": "#/sistem/dns/terenkripsi",
};

/** Ganti alamat lama dengan yang baru tanpa menambah riwayat, jadi tombol Kembali tidak berputar di sini. */
export function followMoved() {
  const to = MOVED[location.hash.replace(/\/$/, "")];
  if (to) history.replaceState(history.state, "", to);
}
