// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render } from "@testing-library/react";

vi.mock("./api", () => ({ errText: (e: unknown) => (e instanceof Error ? e.message : String(e)) }));
import { useLoad, usePoll } from "./ui";

/** Jawaban yang dilepas satu per satu, supaya urutan tibanya bisa dibalik. */
let calls: { key: string; ok: (v: unknown) => void; fail: (m: string) => void }[] = [];
const fetcher = (key: string) => new Promise<unknown>((res, rej) => calls.push({ key, ok: res, fail: (m) => rej(new Error(m)) }));
type Q = { data: unknown; error: string; loading: boolean; reload: () => Promise<void> };
let q: Q;
function Load({ k }: { k: string }) {
  q = useLoad(() => fetcher(k), [k]) as Q;
  return null;
}
function Poll({ k, every = 1000 }: { k: string; every?: number }) {
  q = usePoll(() => fetcher(k), every, [k]) as Q;
  return null;
}
const settle = (f: () => void) => act(async () => { f(); await Promise.resolve(); await Promise.resolve(); });

beforeEach(() => { calls = []; vi.useFakeTimers(); });
afterEach(() => { cleanup(); vi.useRealTimers(); });

for (const [name, C] of [["useLoad", Load], ["usePoll", Poll]] as const) {
  describe(`${name}: jawaban yang tiba terbalik`, () => {
    it("jawaban lama yang lambat tidak menimpa yang lebih baru", async () => {
      render(<C k="a" />);
      await settle(() => void q.reload());
      expect(calls.length).toBe(2);
      await settle(() => calls[1].ok("baru"));
      await settle(() => calls[0].ok("lama"));
      expect(q.data).toBe("baru");
      expect(q.loading).toBe(false);
    });

    it("kegagalan lama yang lambat tidak menampilkan galat di atas data baru", async () => {
      render(<C k="a" />);
      await settle(() => void q.reload());
      await settle(() => calls[1].ok("baru"));
      await settle(() => calls[0].fail("putus"));
      expect(q.data).toBe("baru");
      expect(q.error).toBe("");
    });

    it("sumber berganti: jawaban sumber lama dibuang walau tiba lebih dulu", async () => {
      const r = render(<C k="1h" />);
      r.rerender(<C k="7d" />);
      await settle(() => calls[0].ok("data 1h"));
      expect(q.data).toBeNull();
      expect(q.loading).toBe(true);
      await settle(() => calls[1].ok("data 7d"));
      expect(q.data).toBe("data 7d");
      expect(q.loading).toBe(false);
    });

    it("muat ulang yang gagal mempertahankan data terakhir", async () => {
      render(<C k="a" />);
      await settle(() => calls[0].ok("isi"));
      await settle(() => void q.reload());
      await settle(() => calls[1].fail("putus"));
      expect(q.data).toBe("isi");
      expect(q.error).toBe("putus");
      expect(q.loading).toBe(false);
    });
  });
}

describe("usePoll dengan server yang selalu lebih lambat dari jedanya", () => {
  it("tetap menampilkan data: jawaban yang berurutan diterima walau sudah ada permintaan berikutnya", async () => {
    render(<Poll k="a" every={1000} />);
    await act(async () => { await vi.advanceTimersByTimeAsync(2500); });
    expect(calls.length).toBe(3);
    await settle(() => calls[0].ok("satu"));
    expect(q.data).toBe("satu");
    expect(q.loading).toBe(false);
    await settle(() => calls[1].ok("dua"));
    expect(q.data).toBe("dua");
  });
});
