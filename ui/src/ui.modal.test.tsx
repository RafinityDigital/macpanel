// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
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
  it("gives its scrollbar the room of the margin once it appears, and does not take that back while it is open", () => {
    const wide = vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(275);
    const inner = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(275);
    let resized = () => {};
    const stop = vi.fn();
    vi.stubGlobal("ResizeObserver", class { constructor(f: () => void) { resized = f; } observe() {} disconnect = stop; });
    render(<Modal title="T" onClose={() => {}}><p>isi</p></Modal>);
    const { style } = document.querySelector<HTMLElement>(".modal-body")!;
    const now = () => [style.getPropertyValue("--bar"), style.overflowY];
    resized();
    expect(now()).toEqual(["", ""]); // it fits, or the scrollbar lies over the text: nothing changes
    inner.mockReturnValue(264);
    resized();
    expect(now()).toEqual(["11px", "scroll"]);
    expect(stop).toHaveBeenCalled();
    inner.mockReturnValue(275);
    resized();
    expect(now()).toEqual(["11px", "scroll"]);
    wide.mockRestore();
    inner.mockRestore();
    vi.unstubAllGlobals();
  });

  it("a rerender of the parent (new onClose) does not steal the focus from the field being filled in", () => {
    const { container } = render(<Host rerenderTick />);
    (container.querySelector("#opener") as HTMLElement).focus();
    fireEvent.click(container.querySelector("#opener")!);
    const second = document.getElementById("second") as HTMLInputElement;
    second.focus();
    expect(document.activeElement).toBe(second);
    fireEvent.click(container.querySelector("#tick")!); // the parent rerenders -> new onClose
    expect(document.activeElement).toBe(second);
  });

  it("closing with Esc returns the focus to the button that opened it", () => {
    const { container } = render(<Host />);
    const opener = container.querySelector("#opener") as HTMLElement;
    opener.focus();
    fireEvent.click(opener);
    expect(document.querySelector("[role=dialog]")).toBeTruthy();
    fireEvent.keyDown(document.querySelector("[role=dialog]")!, { key: "Escape" });
    expect(document.querySelector("[role=dialog]")).toBeNull();
    expect(document.activeElement).toBe(opener);
  });

  it("an opener that is no longer in the DOM does not cause an error", () => {
    const { container, unmount } = render(<Host />);
    const opener = container.querySelector("#opener") as HTMLElement;
    opener.focus();
    fireEvent.click(opener);
    expect(() => unmount()).not.toThrow();
  });
});

describe("Modal: the keyboard never escapes", () => {
  const press = (key: string, shiftKey = false) => fireEvent.keyDown(document.activeElement!, { key, shiftKey });
  const dialog = () => document.querySelector("[role=dialog]") as HTMLElement;

  it("the focus falls to body (the button is disabled while processing): Tab goes back inside and Esc still closes", () => {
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

  it("from the dialog box itself (after clicking text) Shift+Tab goes to the last control, not to the page behind it", () => {
    const { container } = render(<Host />);
    fireEvent.click(container.querySelector("#opener")!);
    dialog().focus();
    press("Tab", true);
    expect(document.activeElement!.id).toBe("second");
    press("Tab");
    expect(document.activeElement!.getAttribute("aria-label")).toBe("Tutup dialog"); // the first one
    (container.querySelector("#opener") as HTMLElement).focus(); // escapes in any other way
    expect(dialog().contains(document.activeElement)).toBe(true);
  });

  it("two stacked dialogs: Esc only closes the top one, and the page stays locked until all are closed", () => {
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

  it("the trigger is deleted too: the focus goes to the page content", () => {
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

  it("a confirmation the server refuses: the focus returns to its button so that it can be repeated right away", async () => {
    setLang("id");
    render(<ConfirmDialog title="Hapus" body="" word="toko" verb="Hapus situs" onConfirm={() => Promise.reject(new Error("mock"))} onClose={() => {}} />);
    fireEvent.change(document.querySelector("input")!, { target: { value: "toko" } });
    const go = screen.getByRole("button", { name: "Hapus situs" });
    go.focus();
    fireEvent.click(go);
    act(() => (document.activeElement as HTMLElement).blur()); // what a browser does with a button that gets disabled
    await screen.findByRole("alert");
    await waitFor(() => expect(document.activeElement).toBe(go)); // an effect returns the focus once the message is mounted
  });

  it("a trigger that is disabled (its action is still running): the focus goes to the page content, not to the start of the document", () => {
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
