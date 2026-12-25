// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render } from "@testing-library/react";

vi.mock("./api", () => ({ errText: (e: unknown) => (e instanceof Error ? e.message : String(e)) }));
import { useLoad, usePoll } from "./ui";

/** Responses that are released one by one, so that their order of arrival can be reversed. */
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
  describe(`${name}: answers that arrive in the wrong order`, () => {
    it("a slow old response does not overwrite a newer one", async () => {
      render(<C k="a" />);
      await settle(() => void q.reload());
      expect(calls.length).toBe(2);
      await settle(() => calls[1].ok("baru"));
      await settle(() => calls[0].ok("lama"));
      expect(q.data).toBe("baru");
      expect(q.loading).toBe(false);
    });

    it("a slow old failure does not show an error above new data", async () => {
      render(<C k="a" />);
      await settle(() => void q.reload());
      await settle(() => calls[1].ok("baru"));
      await settle(() => calls[0].fail("putus"));
      expect(q.data).toBe("baru");
      expect(q.error).toBe("");
    });

    it("the source changes: the response of the old source is dropped even if it arrives first", async () => {
      const r = render(<C k="1h" />);
      r.rerender(<C k="7d" />);
      await settle(() => calls[0].ok("data 1h"));
      expect(q.data).toBeNull();
      expect(q.loading).toBe(true);
      await settle(() => calls[1].ok("data 7d"));
      expect(q.data).toBe("data 7d");
      expect(q.loading).toBe(false);
    });

    it("a failed reload keeps the last data", async () => {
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

describe("usePoll with a server that is always slower than its interval", () => {
  it("still shows data: responses in order are accepted even when the next request is already out", async () => {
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
