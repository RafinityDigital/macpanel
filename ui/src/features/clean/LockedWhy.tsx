import type { ReactNode } from "react";
import { Lock } from "lucide-react";

/** Why a row cannot be cleaned. The padlock marks the row as locked, the text says why. */
export function LockedWhy({ warn, children }: { warn?: boolean; children: ReactNode }) {
  return (
    <span className={`small block ${warn ? "warn-text" : "muted"}`}>
      <Lock aria-hidden="true" size={12} /> {children}
    </span>
  );
}
