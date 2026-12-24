import { useState } from "react";

/** Penjaga dialog berisi rahasia yang hanya tampil sekali. Sentuhan di luar dialog dan Escape ikut menutupnya, dan di ponsel area itu separuh layar;
 *  jadi selama rahasianya belum disalin, percobaan pertama hanya memperingatkan dan yang kedua baru menutup. */
export function useOnceGuard(onClose: () => void) {
  const [copied, setCopied] = useState(false);
  const [asked, setAsked] = useState(false);
  return {
    warn: asked && !copied,
    onCopied: () => setCopied(true),
    tryClose: () => (copied || asked ? onClose() : setAsked(true)),
  };
}
