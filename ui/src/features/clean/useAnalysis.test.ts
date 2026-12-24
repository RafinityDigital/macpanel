// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";

const posts: string[] = [];
let refuse = "";
let cbs: ((j: { status: string }) => void)[] = [];
vi.mock("../../api", () => ({
  post: async (u: string) => {
    posts.push(u);
    if (u === refuse) throw new Error("sibuk");
    return { job: posts.length };
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));
vi.mock("../../jobs", () => ({ trackJob: (_id: number, _l: string, cb: (j: { status: string }) => void) => { cbs.push(cb); } }));

import { useAnalysis } from "./useAnalysis";

describe("useAnalysis", () => {
  beforeEach(() => {
    setLang("id");
    posts.length = 0;
    refuse = "";
    cbs = [];
  });
  afterEach(cleanup);

  it("klik kedua saat masih berjalan tidak memulai pemindaian lagi; round naik sekali setelah semuanya selesai", async () => {
    const { result } = renderHook(() => useAnalysis());
    act(() => {
      result.current.all();
      result.current.all();
    });
    expect(result.current.busy).toBe(true);
    await waitFor(() => expect(cbs).toHaveLength(5));
    expect(posts).toHaveLength(5);
    act(() => cbs.slice(0, 4).forEach((cb) => cb({ status: "ok" })));
    expect([result.current.tick, result.current.round, result.current.busy]).toEqual([4, 0, true]);
    act(() => cbs[4]({ status: "ok" }));
    expect([result.current.tick, result.current.round, result.current.busy]).toEqual([5, 1, false]);
    expect(result.current.error).toBe("");
  });

  it("pemindaian yang ditolak atau gagal disebut namanya dan tidak menghentikan yang lain", async () => {
    refuse = "/api/clean/scan";
    const { result } = renderHook(() => useAnalysis());
    act(() => result.current.all());
    await waitFor(() => expect(cbs).toHaveLength(4));
    act(() => cbs.forEach((cb, i) => cb({ status: i === 3 ? "timeout" : "ok" })));
    expect(result.current.busy).toBe(false);
    expect(result.current.error).toContain("Analisis disk (sibuk); Mencari file besar.");
  });
});
