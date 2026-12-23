import type { ReactNode } from "react";

/** Bagian kartu yang tertutup: judul dan ringkasannya terlihat, isinya dibuka bila perlu. */
export function Fold({ title, meta, children }: { title: string; meta?: string; children: ReactNode }) {
  return (
    <details className="px-more fold">
      <summary>
        <span>{title}</span>
        {meta && <span className="small muted fold-meta">{meta}</span>}
      </summary>
      <div className="stack">{children}</div>
    </details>
  );
}
