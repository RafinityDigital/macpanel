import { useState } from "react";

/** Used as a `ref`: the focus moves to that element as soon as it is mounted. Scrolled only when it is off the screen or covered by the top bar. */
export const focusIn = (el: HTMLElement | null) => {
  if (!el) return;
  el.focus({ preventScroll: true });
  const { top } = el.getBoundingClientRect();
  if (top < 72 || top > window.innerHeight - 72) el.scrollIntoView?.({ block: "center" });
};

/** A field that replaces the button that opened it. That button is removed from the page, so without this the focus falls to <body>: put `ref={focusIn}` on
 *  the field, and `ref={step.back ? focusIn : undefined}` on the button so that the focus returns there after closing. */
export function useStep() {
  const [open, setOpen] = useState<boolean | null>(null); // null: never opened
  return { open: open === true, back: open === false, show: () => setOpen(true), hide: () => setOpen(false) };
}
