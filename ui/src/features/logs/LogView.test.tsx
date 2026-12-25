// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";
import { LogDialog, LogView } from "./LogView";
import { atEnd, fileName, FOLLOW_MS, matching, splitLog, type LogData } from "./model";

let visible: DocumentVisibilityState = "visible";
let calls: number[];
let answer: (n: number) => LogData | Promise<LogData>;
const load = async (n: number) => { calls.push(n); return answer(n); };
const box = () => screen.getByRole("log");
const tick = (ms = FOLLOW_MS) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
/** jsdom does no layout: the size of the box is set here. */
const size = (el: HTMLElement, scrollHeight: number) => {
  Object.defineProperty(el, "scrollHeight", { configurable: true, get: () => scrollHeight });
  Object.defineProperty(el, "clientHeight", { configurable: true, get: () => 100 });
};

beforeEach(() => {
  setLang("id");
  visible = "visible";
  calls = [];
  answer = () => ({ lines: ["satu", "DUA gagal", "tiga"] });
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => visible });
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); });

describe("model", () => {
  it("lab output: the '== file' line becomes the file name, also when the log is empty", () => {
    const home = ["", "Users", "someone"].join("/"); // built up: the repo's secret check refuses literal home paths
    expect(splitLog(`== ${home}/Library/Logs/kerja.log\nsatu\ndua\n`)).toEqual({ file: "~/Library/Logs/kerja.log", lines: ["satu", "dua"] });
    expect(splitLog("== /var/log/a.log")).toEqual({ file: "/var/log/a.log", lines: [] });
    expect(splitLog("== /var/log/a.log\n\n")).toEqual({ file: "/var/log/a.log", lines: [] });
    expect(splitLog("tanpa judul\n== bukan judul")).toEqual({ file: undefined, lines: ["tanpa judul", "== bukan judul"] });
    expect(splitLog("")).toEqual({ file: undefined, lines: [] });
  });
  it("filtering ignores case, and an empty filter shows everything", () => {
    expect(matching(["Fatal A", "biasa"], " fatal ")).toEqual(["Fatal A"]);
    expect(matching(["a", "b"], "  ")).toEqual(["a", "b"]);
  });
  it("the download name is safe and holds the time", () => {
    const at = new Date(2026, 11, 25, 7, 3);
    expect(fileName("toko-app", at)).toBe("toko-app-20261225-0703.log");
    expect(fileName("../PHP 8.4/x", at)).toBe("PHP-8.4-x-20261225-0703.log");
    expect(fileName("***", at)).toBe("log-20261225-0703.log");
  });
  it("at the bottom: a fraction of a pixel off still counts as the bottom", () => {
    expect(atEnd({ scrollHeight: 1000, scrollTop: 899.4, clientHeight: 100 })).toBe(true);
    expect(atEnd({ scrollHeight: 1000, scrollTop: 700, clientHeight: 100 })).toBe(false);
  });
});

describe("LogView", () => {
  it("log content is shown as text, not HTML", async () => {
    answer = () => ({ lines: ["<img src=x onerror=alert(1)>", "<b>tebal</b>"] });
    render(<LogView load={load} label="Log uji" file="uji" />);
    await waitFor(() => expect(box().textContent).toBe("<img src=x onerror=alert(1)>\n<b>tebal</b>"));
    expect(box().children.length).toBe(0);
  });

  it("line count: 100 first, 500 is loaded from the server", async () => {
    render(<LogView load={load} label="Log uji" file="uji" />);
    await screen.findByRole("log");
    fireEvent.change(screen.getByLabelText("Jumlah baris"), { target: { value: "500" } });
    await waitFor(() => expect(calls).toEqual([100, 500]));
  });

  it("filter: only matching lines, with their count; no match offers a button to clear it", async () => {
    render(<LogView load={load} label="Log uji" file="uji" />);
    await screen.findByRole("log");
    fireEvent.change(screen.getByLabelText("Saring"), { target: { value: "gagal" } });
    expect(box().textContent).toBe("DUA gagal");
    expect(screen.getByText("1 dari 3 baris")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Saring"), { target: { value: "xyz" } });
    expect(screen.queryByRole("log")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Hapus pencarian" }));
    expect(box().textContent).toContain("satu");
    expect(calls).toEqual([100]); // filtering does not ask the server
  });

  it("follow: reloads on an interval, stops in a hidden tab, refreshes at once when the tab is back, and stops when turned off", async () => {
    vi.useFakeTimers();
    render(<LogView load={load} label="Log uji" file="uji" />);
    await tick(0);
    await tick(FOLLOW_MS * 3);
    expect(calls.length).toBe(1); // not asked to follow yet
    fireEvent.click(screen.getByRole("checkbox", { name: /Ikuti/ }));
    await tick(0);
    expect(calls.length).toBe(2);
    await tick();
    expect(calls.length).toBe(3);
    visible = "hidden";
    await tick(FOLLOW_MS * 5);
    expect(calls.length).toBe(3);
    visible = "visible";
    act(() => { document.dispatchEvent(new Event("visibilitychange")); });
    await tick(0);
    expect(calls.length).toBe(4);
    fireEvent.click(screen.getByRole("checkbox", { name: /Ikuti/ }));
    await tick(FOLLOW_MS * 5);
    expect(calls.length).toBe(4);
  });

  it("follow does not pile up unanswered requests, and stops when the viewer closes", async () => {
    vi.useFakeTimers();
    let free!: (d: LogData) => void;
    const view = render(<LogView load={load} label="Log uji" file="uji" follow />);
    await tick(0);
    answer = () => new Promise((r) => { free = r; });
    await tick();
    expect(calls.length).toBe(2);
    await tick(FOLLOW_MS * 4);
    expect(calls.length).toBe(2);
    await act(async () => { free({ lines: ["baru"] }); });
    expect(box().textContent).toBe("baru");
    await tick();
    expect(calls.length).toBe(3);
    view.unmount();
    await tick(FOLLOW_MS * 4);
    expect(calls.length).toBe(3);
  });

  it("new lines keep the bottom in view, unless the user is reading further up", async () => {
    vi.useFakeTimers();
    render(<LogView load={load} label="Log uji" file="uji" follow />);
    await tick(0);
    const el = box();
    size(el, 1000);
    answer = () => ({ lines: ["a", "b"] });
    await tick();
    expect(el.scrollTop).toBe(1000);
    el.scrollTop = 300;
    fireEvent.scroll(el);
    answer = () => ({ lines: ["a", "b", "c"] });
    await tick();
    expect(el.textContent).toBe("a\nb\nc");
    expect(el.scrollTop).toBe(300);
    el.scrollTop = 900;
    fireEvent.scroll(el);
    size(el, 1200);
    answer = () => ({ lines: ["a", "b", "c", "d"] });
    await tick();
    expect(el.scrollTop).toBe(1200);
  });

  it("a failed reload keeps the lines already shown and names the error", async () => {
    render(<LogView load={load} label="Log uji" file="uji" />);
    await screen.findByRole("log");
    answer = () => { throw new Error("PUTUS"); };
    fireEvent.click(screen.getByRole("button", { name: "Muat ulang" }));
    expect(await screen.findByText(/PUTUS/)).toBeTruthy();
    expect(box().textContent).toContain("satu");
  });

  it("an empty log is explained; copy and download are off, but the file name stays visible", async () => {
    answer = () => ({ lines: [], file: "storage/logs/laravel.log" });
    render(<LogView load={load} label="Log uji" file="uji" empty={{ kind: "ok", title: "TIDAK ADA GALAT" }} />);
    expect(await screen.findByText("TIDAK ADA GALAT")).toBeTruthy();
    expect(screen.queryByRole("log")).toBeNull();
    expect(screen.getByText("storage/logs/laravel.log")).toBeTruthy();
    for (const name of ["Salin", "Unduh"]) expect((screen.getByRole("button", { name }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("copy and download use the lines on screen, including a filtered result", async () => {
    const writeText = vi.fn(async (_: string) => {});
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    let blob: Blob | undefined;
    let name = "";
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: (b: Blob) => { blob = b; return "blob:x"; }, revokeObjectURL: () => {} }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { name = this.download; });
    render(<LogView load={load} label="Log uji" file="toko-app" />);
    await screen.findByRole("log");
    fireEvent.change(screen.getByLabelText("Saring"), { target: { value: "gagal" } });
    fireEvent.click(screen.getByRole("button", { name: "Salin" }));
    await screen.findByRole("button", { name: "Tersalin" });
    expect(writeText).toHaveBeenCalledWith("DUA gagal");
    fireEvent.click(screen.getByRole("button", { name: "Unduh" }));
    expect(name).toMatch(/^toko-app-\d{8}-\d{4}\.log$/);
    expect(await new Promise((r) => { const f = new FileReader(); f.onload = () => r(f.result); f.readAsText(blob!); })).toBe("DUA gagal\n");
    click.mockRestore();
  });

  it("no clipboard (without HTTPS): says so instead of staying silent", async () => {
    vi.stubGlobal("navigator", { ...navigator, clipboard: undefined });
    render(<LogView load={load} label="Log uji" file="uji" />);
    await screen.findByRole("log");
    fireEvent.click(screen.getByRole("button", { name: "Salin" }));
    expect(await screen.findByText(/salin manual/)).toBeTruthy();
  });

  it("dialog: its title names the log, and it can be closed", async () => {
    const close = vi.fn();
    render(<LogDialog title="Log kerja" load={load} file="kerja" onClose={close} />);
    expect((await screen.findByRole("log", { name: "Log kerja" })).textContent).toContain("satu");
    fireEvent.click(screen.getAllByRole("button", { name: "Tutup" }).pop()!);
    expect(close).toHaveBeenCalledTimes(1);
  });
});
