// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { Fold } from "./Fold";

describe("Fold", () => {
  it("judul, ringkasan, dan isi berada dalam satu details; penanda panah tidak dibacakan", () => {
    const { container } = render(
      <Fold title="Cara kerja" meta="3 butir">
        <p>Isi lipatan</p>
      </Fold>,
    );
    const d = container.querySelector("details.fold")!;
    expect(d.querySelector("summary .fold-title")!.textContent).toBe("Cara kerja");
    expect(d.querySelector("summary .fold-meta")!.textContent).toBe("3 butir");
    expect(d.querySelector("summary svg")!.getAttribute("aria-hidden")).toBe("true");
    expect(d.querySelector(".fold-body")!.textContent).toBe("Isi lipatan");
    expect((d as HTMLDetailsElement).open).toBe(false);
  });

  it("tanpa open dari pemanggil, browser yang mengurus buka-tutup", () => {
    const { container } = render(
      <Fold title="Rincian">
        <p>x</p>
      </Fold>,
    );
    const d = container.querySelector("details")!;
    d.open = true;
    fireEvent(d, new Event("toggle"));
    expect(d.open).toBe(true);
  });

  it("pemanggil yang memegang keadaan diberi tahu saat dibuka dan ditutup", () => {
    function Host() {
      const [open, setOpen] = useState(false);
      return (
        <>
          <span data-testid="state">{open ? "buka" : "tutup"}</span>
          <Fold title="Swap" open={open} onToggle={setOpen}>
            <p>x</p>
          </Fold>
        </>
      );
    }
    const { container } = render(<Host />);
    const d = container.querySelector("details")!;
    d.open = true;
    fireEvent(d, new Event("toggle"));
    expect(screen.getByTestId("state").textContent).toBe("buka");
    expect(d.open).toBe(true);
    d.open = false;
    fireEvent(d, new Event("toggle"));
    expect(screen.getByTestId("state").textContent).toBe("tutup");
  });

  it("kelas tambahan dari pemanggil tidak menghapus kelas dasar", () => {
    const { container } = render(
      <Fold title="Daftar isi" className="docs-toc-m">
        <p>x</p>
      </Fold>,
    );
    expect(container.querySelector("details")!.className).toBe("fold docs-toc-m");
  });
});
