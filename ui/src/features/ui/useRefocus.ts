import { useEffect } from "react";

type Control = HTMLButtonElement | HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

const adrift = () => !document.activeElement || document.activeElement === document.body;

/** A control that is disabled while processing drops the focus to <body>, so keyboard users are thrown back to the start of the page. While this page is open,
 *  the focus returns to that control as soon as it is enabled again, or to the form field when the button stays disabled because the field was cleared. When
 *  the user is already somewhere else, nothing is moved. */
export function useRefocus() {
  useEffect(() => {
    let last: EventTarget | null = null;
    let lost: Control | null = null;
    const onFocus = (e: FocusEvent) => { last = e.target; };
    const seen = new MutationObserver((list) => {
      const changed = list.map((m) => m.target as Control);
      const off = changed.find((el) => el.disabled && el === last);
      if (off) lost = off;
      if (!lost || !changed.some((el) => !el.disabled)) return;
      const back = !lost.disabled ? lost : changed.find((el) => !el.disabled && el.tagName !== "BUTTON" && el.form && el.form === lost?.form);
      if (!back) return;
      lost = null;
      if (adrift()) back.focus({ preventScroll: true });
    });
    document.addEventListener("focusin", onFocus);
    seen.observe(document.body, { subtree: true, attributes: true, attributeFilter: ["disabled"] });
    return () => {
      document.removeEventListener("focusin", onFocus);
      seen.disconnect();
    };
  }, []);
}
