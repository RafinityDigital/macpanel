/**
 * Urutan permintaan untuk satu sumber data. Jawaban yang lambat bisa tiba sesudah jawaban yang lebih baru; yang tua tidak boleh menimpanya.
 * Yang dibandingkan adalah jawaban yang SUDAH tampil, bukan permintaan terakhir: server yang selalu lebih lambat dari jeda polling tetap menampilkan data.
 */
export interface Order {
  /** Nomor untuk permintaan baru. */
  next: () => number;
  /** Bolehkah hasil permintaan ini dipakai? Yang diterima membuat semua yang lebih tua tidak berlaku. */
  take: (n: number) => boolean;
  /** Apakah ini permintaan paling akhir. */
  last: (n: number) => boolean;
  /** Sumbernya berganti (situs, rentang, mesin): semua jawaban yang masih di jalan tidak berlaku lagi. */
  drop: () => void;
}

export function newOrder(): Order {
  let sent = 0;
  let shown = 0;
  return {
    next: () => ++sent,
    take: (n) => {
      if (n <= shown) return false;
      shown = n;
      return true;
    },
    last: (n) => n === sent,
    drop: () => {
      shown = sent;
    },
  };
}
