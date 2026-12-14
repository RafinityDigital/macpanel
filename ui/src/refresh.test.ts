import { describe, expect, it, vi } from "vitest";
import { LIMIT_MS, refreshAll, refreshCount, registerRefresh } from "./refresh";
import { typingTarget } from "./features/refresh/RefreshButton";

describe("muat ulang data halaman", () => {
  it("memanggil semua sumber terdaftar, galat satu tidak menghentikan yang lain", async () => {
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
  it("panggilan ganda saat masih berjalan diabaikan", async () => {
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
  it("pintasan tidak aktif saat mengetik", () => {
    const el = (tagName: string, isContentEditable = false) =>
      ({ tagName, isContentEditable }) as unknown as EventTarget;
    expect(typingTarget(el("INPUT"))).toBe(true);
    expect(typingTarget(el("TEXTAREA"))).toBe(true);
    expect(typingTarget(el("DIV", true))).toBe(true);
    expect(typingTarget(el("BUTTON"))).toBe(false);
    expect(typingTarget(null)).toBe(false);
  });
  it("sumber yang macet tidak membuat muat ulang menggantung", async () => {
    vi.useFakeTimers();
    const un = registerRefresh(() => new Promise(() => {}));
    const p = refreshAll();
    await vi.advanceTimersByTimeAsync(LIMIT_MS + 1);
    expect(await p).toBe(1);
    un();
    vi.useRealTimers();
  });
});
