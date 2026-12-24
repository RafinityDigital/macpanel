import { useEffect } from "react";

type Control = HTMLButtonElement | HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

const adrift = () => !document.activeElement || document.activeElement === document.body;

/** Kontrol yang dimatikan selama memproses melepas fokus ke <body>, jadi pengguna keyboard terlempar ke awal halaman. Selama halaman ini terbuka,
 *  fokus kembali ke kontrol itu begitu ia hidup lagi, atau ke kolom formulirnya bila tombolnya tetap mati karena kolomnya dikosongkan. Bila
 *  pengguna sudah berada di tempat lain, tidak ada yang dipindahkan. */
export function useRefocus() {
  useEffect(() => {
    let last: EventTarget | null = null;
    let lost: Control | null = null;
    const onFocus = (e: FocusEvent) => { last = e.target; };
    const seen = new MutationObserver((list) => {
      const changed = list.map((m) => m.target as Control);
      const off = changed.find((el) => el.disabled && el === last);
      if (off) lost = off;
      if (!lost || !changed.some((el) => !el.disabled)) return;
      const back = !lost.disabled ? lost : changed.find((el) => !el.disabled && el.tagName !== "BUTTON" && el.form && el.form === lost?.form);
      if (!back) return;
      lost = null;
      if (adrift()) back.focus({ preventScroll: true });
    });
    document.addEventListener("focusin", onFocus);
    seen.observe(document.body, { subtree: true, attributes: true, attributeFilter: ["disabled"] });
    return () => {
      document.removeEventListener("focusin", onFocus);
      seen.disconnect();
    };
  }, []);
}
