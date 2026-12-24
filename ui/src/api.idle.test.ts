import { afterEach, expect, it, vi } from "vitest";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("menyebut lamanya halaman tidak disentuh pada tiap permintaan, supaya penyegaran otomatis tidak dianggap pemakaian", async () => {
  vi.useFakeTimers();
  const page = new EventTarget();
  const fetchMock = vi.fn(async (_path: string, _init?: RequestInit) => new Response("{}", { status: 200 }));
  vi.stubGlobal("window", page);
  vi.stubGlobal("fetch", fetchMock);
  const { api, upload } = await import("./api");
  const sent = () => fetchMock.mock.calls.at(-1)![1]!.headers as Record<string, string>;

  await api("GET", "/api/jobs/active");
  expect(sent()["X-Idle"]).toBe("0");
  vi.advanceTimersByTime(31 * 60_000);
  await api("GET", "/api/jobs/active");
  expect(sent()["X-Idle"]).toBe("1860");
  page.dispatchEvent(new Event("pointerdown"));
  await api("POST", "/api/settings", { name: "x" });
  expect(sent()).toMatchObject({ "X-Idle": "0", "Content-Type": "application/json" });
  vi.advanceTimersByTime(5000);
  await upload("/api/db/mysql/x/import", new File(["x"], "x.sql"));
  expect(sent()).toMatchObject({ "X-Idle": "5", "Content-Type": "application/octet-stream" });
});
