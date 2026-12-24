import type { ReactNode } from "react";
import { Lock } from "lucide-react";

/** Sebab sebuah baris tidak bisa dibersihkan. Gemboknya menandai baris terkunci, teksnya menyebut kenapa. */
export function LockedWhy({ warn, children }: { warn?: boolean; children: ReactNode }) {
  return (
    <span className={`small block ${warn ? "warn-text" : "muted"}`}>
      <Lock aria-hidden="true" size={12} /> {children}
    </span>
  );
}
