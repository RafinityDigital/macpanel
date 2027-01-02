import type { ReactNode } from "react";

/** One thing that can be done with an account or a role: what it means on the left, its button on the right. */
export function Part({ title, desc, children }: { title: string; desc: string; children: ReactNode }) {
  return (
    <div className="set-row part">
      <div>
        <h3 className="h3">{title}</h3>
        <p className="small muted">{desc}</p>
      </div>
      {children}
    </div>
  );
}
