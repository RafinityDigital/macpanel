import type { ReactNode } from "react";
import { ChevronDown } from "lucide-react";

interface Props {
  title: string;
  /** Ringkasan isi yang terlihat selama tertutup, misalnya jumlah dan ukuran. */
  meta?: string;
  className?: string;
  /** Hanya bila pemanggil perlu tahu keadaannya; selain itu browser yang mengurus. */
  open?: boolean;
  onToggle?: (open: boolean) => void;
  children: ReactNode;
}

/** Satu-satunya bagian lipat di panel: bilah judul yang bisa ditekan, isinya di dalam bingkai yang sama. */
export function Fold({ title, meta, className = "", open, onToggle, children }: Props) {
  return (
    <details className={`fold ${className}`.trim()} open={open} onToggle={onToggle && ((e) => onToggle(e.currentTarget.open))}>
      <summary>
        <span className="fold-title">{title}</span>
        {meta && <span className="small muted fold-meta">{meta}</span>}
        <ChevronDown className="icon fold-mark" size={18} aria-hidden="true" />
      </summary>
      <div className="stack fold-body">{children}</div>
    </details>
  );
}
