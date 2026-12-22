// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { CommandRow } from "./CommandRow";

const write = vi.fn<(s: string) => Promise<void>>();
beforeEach(() => {
  vi.useFakeTimers();
  write.mockReset().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: write } });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
const press = (i = 0) => act(async () => void fireEvent.click(screen.getAllByRole("button")[i]));

describe("CommandRow", () => {
  it("menyalin perintah utuh dan menandai tombolnya sendiri, bukan tombol lain", async () => {
    render(<><CommandRow label="Langkah 1" cmd="lab a" /><CommandRow label="Langkah 2" cmd="lab b --apply" /></>);
    const [a, b] = screen.getAllByRole("button");
    expect(b.textContent).toMatch(/^Salin.*Langkah 2/); // nama tombol menyebut langkahnya
    await press(1);
    expect(write).toHaveBeenCalledWith("lab b --apply");
    expect(b.textContent).toMatch(/^Tersalin/);
    expect(a.textContent).toMatch(/^Salin/);
    act(() => void vi.advanceTimersByTime(2100));
    expect(b.textContent).toMatch(/^Salin/);
  });

  it("clipboard ditolak: pesan tampil di baris itu dan perintah tetap terbaca", async () => {
    write.mockRejectedValue(new Error("x"));
    render(<CommandRow cmd="lab a" />);
    await press();
    expect(screen.getByRole("status").textContent).toMatch(/salin manual/);
    expect(screen.getByRole("status").className).not.toContain("sr");
    expect(screen.getByText("lab a", { selector: "code" })).toBeTruthy();
  });
});
