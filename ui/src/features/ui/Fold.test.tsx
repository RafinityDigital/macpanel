// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { Fold } from "./Fold";

describe("Fold", () => {
  it("title, summary and content are in one details element; the arrow marker is not read out", () => {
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

  it("without open from the caller, the browser handles opening and closing", () => {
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

  it("a caller that holds the state is told when it opens and closes", () => {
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

  it("an extra class from the caller does not remove the base class", () => {
    const { container } = render(
      <Fold title="Daftar isi" className="docs-toc-m">
        <p>x</p>
      </Fold>,
    );
    expect(container.querySelector("details")!.className).toBe("fold docs-toc-m");
  });
});
