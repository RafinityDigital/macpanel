// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { Volume } from "./model";
import type { VolScan } from "./volscan";

let jobDone: ((j: { status: string }) => void) | null = null as ((j: { status: string }) => void) | null;
let posted = 0;
vi.mock("../../api", () => ({ post: async () => { posted += 1; return { job: 5 }; }, errText: (e: unknown) => String(e), fmtTime: String }));
vi.mock("../../jobs", () => ({ trackJob: (_id: number, _l: string, cb: (j: { status: string }) => void) => { jobDone = cb; } }));

import ExtScanCard from "./ExtScanCard";

const vol: Volume = { name: "Arsip", mount: "/Volumes/Arsip", device: "/dev/disk9s1", fs: "exfat", kind: "external", bus: "USB", ssd: false, removable: true, readonly: false, total: 1e12, free: 4e11, used: 6e11 };
const scan: VolScan = { at: Math.floor(Date.now() / 1000), mount: vol.mount, name: vol.name, dirs: [{ name: "Foto", bytes: 5e11 }], large: [], large_total: 0, complete: true, unreadable: [], truncated: false };

describe("ExtScanCard", () => {
  beforeEach(() => {
    setLang("id");
    jobDone = null;
  });
  afterEach(cleanup);

  it("jenis disk, format, dan sambungannya memakai label biasa, bukan tanda status", () => {
    render(<ExtScanCard vol={vol} scan={scan} onDone={() => {}} />);
    for (const s of ["HDD", "exfat", "USB"]) expect(screen.getByText(s).className).toBe("fs-tag");
    expect(document.querySelector(".chip")).toBeNull();
  });

  it("analisis yang gagal dikatakan; hasil lama tetap tampil", async () => {
    const done = vi.fn();
    posted = 0;
    render(<ExtScanCard vol={vol} scan={scan} onDone={done} />);
    const again = screen.getByRole<HTMLButtonElement>("button", { name: /Analisis ulang/ });
    fireEvent.click(again);
    expect(again.disabled).toBe(false); // fokusnya tidak boleh hilang saat memproses
    expect(again.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(again);
    await waitFor(() => expect(jobDone).toBeTruthy());
    expect(posted).toBe(1);
    act(() => jobDone!({ status: "timeout" }));
    expect(screen.getByText(/^Analisis tidak selesai/)).toBeTruthy();
    expect(screen.getByText("Foto")).toBeTruthy();
    expect(done).toHaveBeenCalledTimes(1);
  });

  it("analisis yang berhasil tidak memberi peringatan", async () => {
    render(<ExtScanCard vol={vol} onDone={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: /Analisis sekarang/ }));
    await waitFor(() => expect(jobDone).toBeTruthy());
    act(() => jobDone!({ status: "ok" }));
    expect(screen.queryByText(/Analisis tidak selesai/)).toBeNull();
    expect(screen.getByRole<HTMLButtonElement>("button", { name: /Analisis sekarang/ }).disabled).toBe(false);
  });
});
