import { useState } from "react";

/** Dipakai sebagai `ref`: fokus pindah ke elemen itu begitu dipasang. Digulirkan hanya bila ia di luar layar atau tertutup bilah atas. */
export const focusIn = (el: HTMLElement | null) => {
  if (!el) return;
  el.focus({ preventScroll: true });
  const { top } = el.getBoundingClientRect();
  if (top < 72 || top > window.innerHeight - 72) el.scrollIntoView?.({ block: "center" });
};

/** Isian yang menggantikan tombol pembukanya. Tombol itu dilepas dari halaman, jadi tanpa ini fokus jatuh ke <body>: beri `ref={focusIn}` pada isiannya,
 *  dan `ref={step.back ? focusIn : undefined}` pada tombolnya supaya fokus kembali ke sana sesudah ditutup. */
export function useStep() {
  const [open, setOpen] = useState<boolean | null>(null); // null: belum pernah dibuka
  return { open: open === true, back: open === false, show: () => setOpen(true), hide: () => setOpen(false) };
}
