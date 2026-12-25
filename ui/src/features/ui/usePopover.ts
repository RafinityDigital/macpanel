import { useEffect, useRef } from "react";

/**
 * One behavior for all popovers of the top bar (Alerts, Jobs, Profile).
 * Closes when the user clicks outside, moves the focus out (Tab) or presses Esc (the focus returns to its button).
 * When the control that was just pressed disappears from the screen (e.g. "Mark as read"), the focus moves to the `[data-autofocus]` that replaces it or to
 * the popover, instead of falling to <body>: the popover element gets `data-pop` and `tabIndex={-1}`.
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
