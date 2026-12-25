import { useEffect } from "react";

/**
 * Landing on a section from a link. The cards above it are still loading and push that section down, so its position is followed briefly, stopping as soon as
 * the user scrolls.
 */
export function useLanding(id: string, active: boolean) {
  useEffect(() => {
    if (!active) return;
    const go = () => document.getElementById(id)?.scrollIntoView?.({ block: "start" });
    go();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(go);
    ro.observe(document.body);
    const stop = () => ro.disconnect();
    const timer = window.setTimeout(stop, 2000);
    const evs = ["wheel", "touchstart", "keydown", "pointerdown"] as const;
    evs.forEach((e) => addEventListener(e, stop, { once: true, passive: true }));
    return () => {
      stop();
      window.clearTimeout(timer);
      evs.forEach((e) => removeEventListener(e, stop));
    };
  }, [id, active]);
}
