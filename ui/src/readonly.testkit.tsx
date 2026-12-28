import { useRef, type ReactNode } from "react";
import { useReadOnlyLock } from "./readonly";

/** Draws a page or card the way the shell does for a read-only account. */
export function AsViewer({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useReadOnlyLock(ref, true, "Akun hanya-baca");
  return <div ref={ref}>{children}</div>;
}
