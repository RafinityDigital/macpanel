import { useState, type KeyboardEvent, type SyntheticEvent } from "react";

/**
 * The name of a menu item while the sidebar shows icons only. It is drawn next to the sidebar and not inside it, because the list scrolls and would cut it off.
 * Only for the eye: the name stays in the link itself for screen readers.
 */
export function useSideTip(on: boolean) {
  const [tip, setTip] = useState<{ text: string; top: number } | null>(null);
  const hide = () => setTip(null);
  const show = (e: SyntheticEvent) => {
    const el = (e.target as Element).closest<HTMLElement>("li a, .side-collapse");
    // A click also gives focus; the name is then only in the way of the page that opens.
    if (!on || !el || (e.type === "focus" && !el.matches(":focus-visible"))) return hide();
    const r = el.getBoundingClientRect();
    setTip({ text: el.getAttribute("aria-label") ?? el.querySelector(".side-text")?.textContent ?? "", top: r.top + r.height / 2 });
  };
  return {
    handlers: { onMouseOver: show, onFocus: show, onMouseLeave: hide, onBlur: hide, onClick: hide, onScrollCapture: hide, onKeyDown: (e: KeyboardEvent) => { if (e.key === "Escape") hide(); } },
    tip: on && tip ? <span className="side-tip" aria-hidden="true" style={{ top: tip.top }}>{tip.text}</span> : null,
  };
}

/** Scrolls only the menu, never the page: on a phone the menu is off the screen while it is closed. */
export function showCurrent(nav: HTMLElement | null) {
  const box = nav?.querySelector(".side-scroll");
  const at = box?.querySelector("[aria-current]");
  if (!box || !at) return;
  const b = box.getBoundingClientRect();
  const a = at.getBoundingClientRect();
  if (a.top < b.top) box.scrollTop -= b.top - a.top + 8;
  else if (a.bottom > b.bottom) box.scrollTop += a.bottom - b.bottom + 8;
}
