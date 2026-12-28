// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useRef, useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useReadOnlyLock } from "./readonly";

afterEach(cleanup);
const WHY = "Hanya baca";
const pressed = vi.fn();

function Box({ on = true }: { on?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useReadOnlyLock(ref, on, WHY);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState(false);
  return (
    <div ref={ref}>
      <button onClick={pressed} disabled={busy}>Hapus</button>
      <button data-read onClick={() => setBusy((b) => !b)}>Muat ulang</button>
      <button data-read onClick={() => setOpen(true)}>Buka</button>
      <button data-read onClick={() => setMode((m) => !m)}>Ganti</button>
      {mode ? <button data-read>Salin</button> : <button title="Simpan sekarang">Simpan</button>}
      <button role="tab" aria-selected="true">Log</button>
      <input type="search" aria-label="Cari" />
      <div data-own><input aria-label="Nama saya" placeholder="Budi" /></div>
      {open && <form aria-label="baru"><input aria-label="Nama" placeholder="toko" /><select aria-label="Jenis" /><textarea aria-label="Isi" placeholder="isi" /><button>Kirim</button></form>}
    </div>
  );
}
const b = (name: string) => screen.getByRole<HTMLButtonElement>("button", { name });

describe("read-only lock", () => {
  it("locks what is not marked, says why, and leaves reading alone", () => {
    render(<Box />);
    expect(b("Hapus").disabled).toBe(true);
    expect(b("Hapus").title).toBe(WHY);
    expect(b("Hapus").getAttribute("aria-describedby")).toBe("viewer-note");
    expect(b("Simpan").title).toBe("Simpan sekarang"); // its own title stays
    b("Hapus").click(); // like a real press: fireEvent would go past `disabled`
    expect(pressed).not.toHaveBeenCalled();
    for (const el of [b("Muat ulang"), screen.getByRole("tab"), screen.getByLabelText("Cari"), screen.getByLabelText("Nama saya")]) expect((el as HTMLInputElement).disabled).toBe(false);
  });

  it("stays locked when React enables the button again, and locks a form that appears later", async () => {
    render(<Box />);
    await act(async () => fireEvent.click(b("Muat ulang")));
    await act(async () => fireEvent.click(b("Muat ulang")));
    expect(b("Hapus").disabled).toBe(true);
    await act(async () => fireEvent.click(b("Buka")));
    for (const n of ["Nama", "Jenis", "Isi"]) expect(screen.getByLabelText<HTMLInputElement>(n).disabled, n).toBe(true);
    expect(b("Kirim").disabled).toBe(true);
  });

  it("follows an element that React reuses for another button", async () => {
    render(<Box />);
    await act(async () => fireEvent.click(b("Ganti")));
    await waitFor(() => expect(b("Salin").disabled).toBe(false));
    expect(b("Salin").title).toBe("");
    await act(async () => fireEvent.click(b("Ganti")));
    await waitFor(() => expect(b("Simpan").disabled).toBe(true));
  });

  it("does nothing for the other roles", () => {
    const { container } = render(<Box on={false} />);
    expect(container.querySelectorAll(":disabled, [data-locked]")).toHaveLength(0);
  });
});
