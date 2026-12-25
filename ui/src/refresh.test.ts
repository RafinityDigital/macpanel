import { describe, expect, it, vi } from "vitest";
import { LIMIT_MS, refreshAll, refreshCount, registerRefresh } from "./refresh";
import { typingTarget } from "./features/refresh/RefreshButton";

describe("reloading the page data", () => {
  it("calls all registered sources, an error in one does not stop the others", async () => {
    const hits: string[] = [];
    const a = registerRefresh(async () => void hits.push("a"));
    const b = registerRefresh(async () => {
      throw new Error("x");
    });
    const c = registerRefresh(async () => void hits.push("c"));
    expect(await refreshAll()).toBe(3);
    expect(hits.sort()).toEqual(["a", "c"]);
    a();
    b();
    c();
    expect(refreshCount()).toBe(0);
  });
  it("a second call while the first is still running is ignored", async () => {
    let n = 0;
    let done!: () => void;
    const un = registerRefresh(
      () =>
        new Promise<void>((r) => {
          n++;
          done = r;
        }),
    );
    const p1 = refreshAll();
    expect(await refreshAll()).toBe(0);
    done();
    await p1;
    expect(n).toBe(1);
    un();
  });
  it("the shortcut is not active while typing", () => {
    const el = (tagName: string, isContentEditable = false) =>
      ({ tagName, isContentEditable }) as unknown as EventTarget;
    expect(typingTarget(el("INPUT"))).toBe(true);
    expect(typingTarget(el("TEXTAREA"))).toBe(true);
    expect(typingTarget(el("DIV", true))).toBe(true);
    expect(typingTarget(el("BUTTON"))).toBe(false);
    expect(typingTarget(null)).toBe(false);
  });
  it("a stuck source does not make the reload hang", async () => {
    vi.useFakeTimers();
    const un = registerRefresh(() => new Promise(() => {}));
    const p = refreshAll();
    await vi.advanceTimersByTimeAsync(LIMIT_MS + 1);
    expect(await p).toBe(1);
    un();
    vi.useRealTimers();
  });
});
