// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { ConfirmDialog, Modal } from "./ui";
import { setLang } from "./i18n";
import { setRole } from "./role";

afterEach(cleanup);

function Host({ rerenderTick = false }: { rerenderTick?: boolean }) {
  const [open, setOpen] = useState(false);
  const [n, setN] = useState(0);
  return (
    <div>
      <button id="opener" onClick={() => setOpen(true)}>buka</button>
      {rerenderTick && <button id="tick" onClick={() => setN(n + 1)}>tick {n}</button>}
      {open && (
        <Modal title="T" onClose={() => setOpen(false)}>
          <input id="first" placeholder="a" />
          <input id="second" placeholder="b" />
        </Modal>
      )}
    </div>
  );
}

describe("Modal", () => {
  it("render ulang induk (onClose baru) tidak mencuri fokus dari kolom yang sedang diisi", () => {
    const { container } = render(<Host rerenderTick />);
    (container.querySelector("#opener") as HTMLElement).focus();
    fireEvent.click(container.querySelector("#opener")!);
    const second = document.getElementById("second") as HTMLInputElement;
    second.focus();
    expect(document.activeElement).toBe(second);
    fireEvent.click(container.querySelector("#tick")!); // induk render ulang -> onClose baru
    expect(document.activeElement).toBe(second);
  });

  it("menutup lewat Esc mengembalikan fokus ke tombol pembuka", () => {
    const { container } = render(<Host />);
    const opener = container.querySelector("#opener") as HTMLElement;
    opener.focus();
    fireEvent.click(opener);
    expect(document.querySelector("[role=dialog]")).toBeTruthy();
    fireEvent.keyDown(document.querySelector("[role=dialog]")!, { key: "Escape" });
    expect(document.querySelector("[role=dialog]")).toBeNull();
    expect(document.activeElement).toBe(opener);
  });

  it("pembuka yang sudah tidak ada di DOM tidak membuat galat", () => {
    const { container, unmount } = render(<Host />);
    const opener = container.querySelector("#opener") as HTMLElement;
    opener.focus();
    fireEvent.click(opener);
    expect(() => unmount()).not.toThrow();
  });
});

describe("Modal: keyboard tidak pernah lepas", () => {
  const press = (key: string, shiftKey = false) => fireEvent.keyDown(document.activeElement!, { key, shiftKey });
  const dialog = () => document.querySelector("[role=dialog]") as HTMLElement;

  it("fokus jatuh ke body (tombol dimatikan saat memproses): Tab kembali ke dalam dan Esc tetap menutup", () => {
    const { container } = render(<Host />);
    fireEvent.click(container.querySelector("#opener")!);
    (document.activeElement as HTMLElement).blur();
    expect(document.activeElement).toBe(document.body);
    press("Tab");
    expect(dialog().contains(document.activeElement)).toBe(true);
    (document.activeElement as HTMLElement).blur();
    press("Escape");
    expect(dialog()).toBeNull();
  });

  it("dari kotak dialognya sendiri (habis mengeklik teks) Shift+Tab ke kontrol terakhir, bukan ke halaman di belakang", () => {
    const { container } = render(<Host />);
    fireEvent.click(container.querySelector("#opener")!);
    dialog().focus();
    press("Tab", true);
    expect(document.activeElement!.id).toBe("second");
    press("Tab");
    expect(document.activeElement!.getAttribute("aria-label")).toBe("Tutup dialog"); // yang pertama
    (container.querySelector("#opener") as HTMLElement).focus(); // lolos dengan cara lain apa pun
    expect(dialog().contains(document.activeElement)).toBe(true);
  });

  it("dua dialog bertumpuk: Esc hanya menutup yang teratas dan halaman tetap terkunci sampai semuanya tertutup", () => {
    function Two() {
      const [a, setA] = useState(true);
      const [b, setB] = useState(true);
      return <>{a && <Modal title="bawah" onClose={() => setA(false)}>a</Modal>}{b && <Modal title="atas" onClose={() => setB(false)}>b</Modal>}</>;
    }
    render(<Two />);
    press("Escape");
    expect([...document.querySelectorAll("[role=dialog] h2")].map((h) => h.textContent)).toEqual(["bawah"]);
    expect(document.body.classList.contains("modal-open")).toBe(true);
    press("Escape");
    expect(dialog()).toBeNull();
    expect(document.body.classList.contains("modal-open")).toBe(false);
  });

  it("pemicunya ikut terhapus: fokus ke isi halaman", () => {
    function Row() {
      const [gone, setGone] = useState(false);
      const [open, setOpen] = useState(false);
      return <main id="main" tabIndex={-1}>{!gone && <button id="hapus" onClick={() => setOpen(true)}>hapus</button>}{open && <Modal title="T" onClose={() => { setGone(true); setOpen(false); }}>x</Modal>}</main>;
    }
    render(<Row />);
    document.getElementById("hapus")!.focus();
    fireEvent.click(document.getElementById("hapus")!);
    press("Escape");
    expect(document.activeElement!.id).toBe("main");
  });

  it("konfirmasi yang ditolak server: fokus kembali ke tombolnya supaya bisa langsung diulang", async () => {
    setLang("id");
    render(<ConfirmDialog title="Hapus" body="" word="toko" verb="Hapus situs" onConfirm={() => Promise.reject(new Error("mock"))} onClose={() => {}} />);
    fireEvent.change(document.querySelector("input")!, { target: { value: "toko" } });
    const go = screen.getByRole("button", { name: "Hapus situs" });
    go.focus();
    fireEvent.click(go);
    act(() => (document.activeElement as HTMLElement).blur()); // yang dilakukan browser pada tombol yang dimatikan
    await screen.findByRole("alert");
    await waitFor(() => expect(document.activeElement).toBe(go)); // fokus dikembalikan oleh efek sesudah pesannya terpasang
  });

  it("pemicu yang sedang dimatikan (aksinya masih berjalan): fokus ke isi halaman, bukan ke awal dokumen", () => {
    function Busy() {
      const [open, setOpen] = useState(false);
      const [busy, setBusy] = useState(false);
      return (
        <main id="main" tabIndex={-1}>
          <button id="opener" disabled={busy} onClick={() => setOpen(true)}>buka</button>
          {open && <Modal title="T" onClose={() => { setBusy(true); setOpen(false); }}><input placeholder="a" /></Modal>}
        </main>
      );
    }
    render(<Busy />);
    const opener = document.getElementById("opener")!;
    opener.focus();
    fireEvent.click(opener);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(document.activeElement).toBe(document.getElementById("main"));
  });
});

describe("ConfirmDialog for a read-only account", () => {
  afterEach(() => setRole("admin"));

  it("says that the action would be refused, and asks for nothing", () => {
    setLang("en");
    setRole("viewer");
    render(<ConfirmDialog title="Delete" body="The site goes." word="shop" verb="Delete site" onConfirm={() => Promise.reject(new Error("never called"))} onClose={() => {}} />);
    expect(screen.getByText(/This account is read-only/)).toBeTruthy();
    expect(screen.getByText("The site goes.")).toBeTruthy();
    expect(document.querySelector("input")).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete site" })).toBeNull();
    expect(screen.getByRole("button", { name: "Close" })).toBeTruthy();
  });
});
