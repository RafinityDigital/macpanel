import { useEffect, useRef } from "react";

/**
 * Satu perilaku untuk semua popover bilah atas (Peringatan, Pekerjaan, Profil).
 * Menutup saat pengguna mengeklik di luar, memindahkan fokus keluar (Tab), atau menekan Esc (fokus kembali ke tombolnya).
 * Bila kontrol yang baru ditekan hilang dari layar (mis. "Tandai dibaca"), fokus pindah ke `[data-autofocus]` yang menggantikannya
 * atau ke popover, bukan jatuh ke <body>: elemen popover diberi `data-pop` dan `tabIndex={-1}`.
 */
export function usePopover(open: boolean, close: () => void) {
  const box = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const closeRef = useRef(close);
  closeRef.current = close;
  useEffect(() => {
    const root = box.current;
    if (!open || !root) return;
    let last: Node | null = null;
    const track = (e: Event) => {
      if (root.contains(e.target as Node)) last = e.target as Node;
      else closeRef.current();
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      closeRef.current();
      btn.current?.focus();
    };
    const gone = new MutationObserver(() => {
      if (last && !last.isConnected && document.activeElement === document.body) (root.querySelector<HTMLElement>("[data-autofocus]") ?? root.querySelector<HTMLElement>("[data-pop]"))?.focus();
    });
    document.addEventListener("mousedown", track);
    document.addEventListener("focusin", track);
    document.addEventListener("keydown", esc);
    gone.observe(root, { childList: true, subtree: true });
    return () => {
      document.removeEventListener("mousedown", track);
      document.removeEventListener("focusin", track);
      document.removeEventListener("keydown", esc);
      gone.disconnect();
    };
  }, [open]);
  return { box, btn };
}
