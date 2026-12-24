import { useEffect, useRef } from "react";
import { Alert } from "../../ui";

/** Hasil satu aksi di kartu panjang. Menempel di bawah bilah atas selama kartunya terlihat, karena tombolnya bisa jauh di bawah: di ponsel, pesan
 *  di awal kartu Koneksi berada lebih dari satu layar di atas tombol yang ditekan, lalu hilang sebelum sempat terlihat.
 *  `focus`: tombol yang ditekan ikut hilang (barisnya dihapus, keadaannya berganti), jadi fokus pindah ke pesan ini, bukan jatuh ke <body>.
 *  Tiap hasil baru memindahkannya lagi, juga saat pesan sebelumnya masih tampil; karena itu `note` harus objek dari state, bukan dibuat saat render. */
export function ActionNote({ note, focus = false }: { note: { tone: "ok" | "bad" | "warn"; text: string } | null; focus?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { if (focus) box.current?.focus({ preventScroll: true }); }, [note, focus]);
  return note ? <div className="act-note" ref={box} tabIndex={focus ? -1 : undefined}><Alert tone={note.tone}>{note.text}</Alert></div> : null;
}
