import { useLayoutEffect, type RefObject } from "react";

/*
 * A read-only account (role "viewer") sees every button but cannot press the ones that change something, because the server refuses them (Wrap and
 * viewerSelfService in internal/core/session.go).
 *
 * Locked by default: a new button, field or switch is dead for a viewer until its author marks it, on the control itself or on a wrapper:
 *   data-read  it only reads or moves: open, filter, next page, reload, copy, close
 *   data-own   it changes only the own account or this browser, and the server allows that
 * readonly.guard.test.ts follows the handler of every marked control and fails when it reaches a route that the server refuses.
 *
 * This works on the document and not through a button component, so that no page can be left out. Admins and operators never get here.
 */
const CONTROLS = "button, input, select, textarea";
type Control = HTMLButtonElement | HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

/** Open for everybody without a mark: tabs, search fields, and the .seg switch that changes what a page shows (period, sort order). */
const FREE = '[role="tab"], input[type="search"], .seg > [aria-pressed]';
const LOCKED = "data-locked";
/** The banner above every page; a locked control points to it. */
export const NOTE_ID = "viewer-note";

const isFree = (el: Element) => el.matches(FREE) || el.closest("[data-read], [data-own]") !== null;

function open(el: Control, why: string) {
  el.disabled = false;
  el.removeAttribute(LOCKED);
  if (el.title === why) el.removeAttribute("title");
  if (el.getAttribute("aria-describedby") === NOTE_ID) el.removeAttribute("aria-describedby");
}

function sync(el: Control, why: string) {
  const locked = el.hasAttribute(LOCKED);
  if (isFree(el)) {
    if (locked) open(el, why); // React reused the element of a locked control for one that only reads
    return;
  }
  if (locked && el.disabled) return;
  el.disabled = true;
  el.setAttribute(LOCKED, "");
  if (!el.title) el.title = why;
  if (!el.hasAttribute("aria-describedby")) el.setAttribute("aria-describedby", NOTE_ID);
}

/** Locks everything inside `root` that is not marked, now and after every later render. Returns the function that stops it. */
export function lockControls(root: HTMLElement, why: string): () => void {
  const each = (at: Element) => {
    if (at.matches(CONTROLS)) sync(at as Control, why);
    at.querySelectorAll<Control>(CONTROLS).forEach((el) => sync(el, why));
  };
  each(root);
  // The callback runs before the browser paints, so a button that React enables again (its action ended) is never seen or pressed.
  const seen = new MutationObserver((records) => {
    for (const r of records) {
      if (r.type === "attributes") each(r.target as Element);
      else r.addedNodes.forEach((n) => n instanceof Element && each(n));
    }
  });
  seen.observe(root, { subtree: true, childList: true, attributes: true, attributeFilter: ["disabled", "data-read", "data-own", "role", "type", "aria-pressed"] });
  return () => {
    seen.disconnect();
    root.querySelectorAll<Control>(`[${LOCKED}]`).forEach((el) => open(el, why));
  };
}

export function useReadOnlyLock(root: RefObject<HTMLElement | null>, on: boolean, why: string) {
  useLayoutEffect(() => {
    if (on && root.current) return lockControls(root.current, why);
  }, [root, on, why]);
}
