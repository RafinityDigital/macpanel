// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render } from "@testing-library/react";

vi.mock("./api", () => ({ errText: (e: unknown) => (e instanceof Error ? e.message : String(e)) }));
import { FRESH_MS, clearSharedPolls, useSharedPoll } from "./sharedPoll";

let calls = 0;
let reply: () => Promise<unknown> = async () => ({ n: calls });
const fetcher = async () => {
  calls++;
  return reply();
};
const seen: Record<string, unknown> = {};
function Probe({ id, every = 1000, k = "k" }: { id: string; every?: number; k?: string }) {
  const q = useSharedPoll(k, fetcher, every);
  seen[id] = q;
  return <p data-testid={id}>{q.loading ? "memuat" : q.error ? `galat:${q.error}` : JSON.stringify(q.data)}</p>;
}
const text = (id: string) => document.querySelector(`[data-testid=${id}]`)!.textContent;
const flush = async () => { await act(async () => { await Promise.resolve(); await Promise.resolve(); }); };

describe("useSharedPoll", () => {
  beforeEach(() => { vi.useFakeTimers(); calls = 0; reply = async () => ({ n: calls }); clearSharedPolls(); });
  afterEach(() => { cleanup(); vi.useRealTimers(); });

  it("two components with the same key = ONE request and the same data", async () => {
    render(<><Probe id="a" /><Probe id="b" /></>);
    await flush();
    expect(calls).toBe(1);
    expect(text("a")).toBe('{"n":1}');
    expect(text("b")).toBe('{"n":1}');
  });

  it("one timer for all subscribers: only one request per interval", async () => {
    render(<><Probe id="a" /><Probe id="b" /></>);
    await flush();
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    expect(calls).toBe(2);
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    expect(calls).toBe(3);
  });

  it("different keys do not share data", async () => {
    render(<><Probe id="a" k="x" /><Probe id="b" k="y" /></>);
    await flush();
    expect(calls).toBe(2);
  });

  it("changing pages: old data is shown at once; a new request only when it is older than FRESH_MS", async () => {
    const first = render(<Probe id="a" />);
    await flush();
    first.unmount();
    expect(calls).toBe(1);
    render(<Probe id="a2" />);
    expect(text("a2")).toBe('{"n":1}'); // no 'loading': stored data
    await flush();
    expect(calls).toBe(1); // still fresh
    cleanup();
    await act(async () => { await vi.advanceTimersByTimeAsync(FRESH_MS + 100); });
    render(<Probe id="a3" />);
    expect(text("a3")).toBe('{"n":1}'); // stale but shown first
    await flush();
    expect(calls).toBe(2);
    expect(text("a3")).toBe('{"n":2}');
  });

  it("the timer stops when there are no subscribers, and does not pile up on remount", async () => {
    const r = render(<Probe id="a" />);
    await flush();
    r.unmount();
    expect(vi.getTimerCount()).toBe(0); // the interval is really stopped, not merely not firing
    await act(async () => { await vi.advanceTimersByTimeAsync(10000); });
    expect(calls).toBe(1);
    render(<Probe id="a" />);
    await flush();
    const before = calls;
    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
    expect(calls - before).toBe(3);
  });

  it("a hidden tab does not send requests", async () => {
    render(<Probe id="a" />);
    await flush();
    Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
    await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
    expect(calls).toBe(1);
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
  });

  it("an error is reported; the old data is kept until it succeeds again", async () => {
    render(<Probe id="a" />);
    await flush();
    expect(text("a")).toBe('{"n":1}');
    reply = async () => { throw new Error("putus"); };
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    expect(text("a")).toBe("galat:putus");
    expect((seen.a as { data: unknown }).data).toEqual({ n: 1 });
    reply = async () => ({ ok: 1 });
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    expect(text("a")).toBe('{"ok":1}');
  });

  it("simultaneous reload() calls do not duplicate the request that is running", async () => {
    let release: (v: unknown) => void = () => {};
    reply = () => new Promise((r) => { release = r; });
    render(<Probe id="a" />);
    await flush();
    const q = seen.a as { reload: () => Promise<void> };
    void q.reload();
    void q.reload();
    expect(calls).toBe(1);
    await act(async () => { release({ done: true }); });
    expect(text("a")).toBe('{"done":true}');
  });

  it("reload() after an action: a response already on its way is from before the action, so one more request follows", async () => {
    const release: ((v: unknown) => void)[] = [];
    reply = () => new Promise((r) => { release.push(r); });
    render(<Probe id="a" />);
    await flush();
    let done = false;
    const q = seen.a as { reload: () => Promise<void> };
    void q.reload().then(() => { done = true; });
    void q.reload();
    await act(async () => { release[0]({ n: "sebelum" }); });
    await flush();
    expect(done).toBe(false);
    expect(calls).toBe(2); // two reload() calls share one follow-up request
    await act(async () => { release[1]({ n: "sesudah" }); });
    await flush();
    expect(text("a")).toBe('{"n":"sesudah"}');
    expect(done).toBe(true);
  });

  it("clearSharedPolls (sign-out) drops the data so that another account does not see it", async () => {
    const r = render(<Probe id="a" />);
    await flush();
    r.unmount();
    clearSharedPolls();
    render(<Probe id="b" />);
    expect(text("b")).toBe("memuat");
  });
});
