import type { ReactNode } from "react";
import { ChevronDown } from "lucide-react";

interface Props {
  title: string;
  /** Summary of the content, visible while closed, for example a count and a size. */
  meta?: string;
  className?: string;
  /** Only when the caller needs to know the state; otherwise the browser handles it. */
  open?: boolean;
  onToggle?: (open: boolean) => void;
  children: ReactNode;
}

/** The only collapsible section in the panel: a title bar that can be pressed, with the content inside the same frame. */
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
