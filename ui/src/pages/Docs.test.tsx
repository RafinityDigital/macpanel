// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, waitFor } from "@testing-library/react";

let payload: { docs: { name: string; title: string; content: string }[]; lang?: string };
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), get: vi.fn(async () => payload) }));

import Docs from "./Docs";

const D = (name: string, title: string, content: string) => ({ name, title, content });

describe("Docs", () => {
  beforeEach(() => {
    payload = {
      lang: "id",
      docs: [
        D("01-pengenalan", "Pengenalan", "# Pengenalan\nIsi awal.\n## Cara mengakses\nBuka panel.\n```\nmacpanel status\n```\n## Peta menu\nDaftar.\n"),
        D("02-website", "Website", "# Website\nTambah situs docker.\n## Tambah\nx\n### Detail\ny\n"),
        D("03-database", "Database", "# Database\nIsi database.\n"),
      ],
    };
  });
  afterEach(cleanup);

  const wait = () => waitFor(() => expect(document.querySelector(".docs-index")).toBeTruthy());

  it("the chapter list has an icon in every row and marks the active chapter", async () => {
    render(<Docs sub="02-website" />);
    await wait();
    const links = [...document.querySelectorAll(".docs-index a")];
    expect(links).toHaveLength(3);
    expect(links.every((a) => a.querySelector("svg"))).toBe(true);
    expect(links.filter((a) => a.getAttribute("aria-current") === "page").map((a) => a.textContent)).toEqual(["Website"]);
  });

  it("an unknown sub falls back to the first chapter; the h1 title is removed from the content and shown in the header", async () => {
    render(<Docs sub="tidak-ada" />);
    await wait();
    expect(document.querySelector(".docs-title")?.textContent).toBe("Pengenalan");
    expect(document.querySelector(".docs-body h1")).toBeNull();
  });

  it("the table of contents has the level 2/3 headings with ids that exist in the content, and code blocks have a copy button", async () => {
    render(<Docs sub="01-pengenalan" />);
    await wait();
    const btns = [...document.querySelectorAll(".docs-toc button")];
    expect(btns.map((b) => b.textContent)).toEqual(["Cara mengakses", "Peta menu"]);
    expect(document.getElementById("cara-mengakses")).toBeTruthy();
    expect(document.getElementById("peta-menu")?.textContent).toBe("Peta menu");
    expect(document.querySelectorAll(".docs-copy")).toHaveLength(1);
  });

  it("nested lists stay nested, and a step after a code block continues the numbering", async () => {
    payload.docs = [D("01-pengenalan", "Pengenalan", "# Pengenalan\n- Gaya:\n  - Studio\n    lanjutan\n  - Terakota\n- Logo\n  baris kedua\n\n1. Satu\n2. Dua\n```\nmacpanel status\n```\n3. Tiga\n   - rincian\n4. Empat\n")];
    render(<Docs sub="01-pengenalan" />);
    await wait();
    const [ul, ...rest] = [...document.querySelectorAll<HTMLElement>(".docs-body > .docs-list")];
    expect([...ul.children].map((li) => li.firstChild?.textContent)).toEqual(["Gaya:", "Logo baris kedua"]);
    expect([...ul.querySelectorAll(":scope > li > ul > li")].map((li) => li.textContent)).toEqual(["Studio lanjutan", "Terakota"]);
    const ols = rest as HTMLOListElement[];
    expect(ols.map((o) => [o.tagName, o.start, o.children.length])).toEqual([["OL", 1, 2], ["OL", 3, 2]]);
    expect(ols[1].querySelector("li > ul > li")?.textContent).toBe("rincian");
  });

  it("tables can be stacked on phones: the first cell becomes the row title, other cells carry their column title, empty cells have no title", async () => {
    payload.docs = [D("01-pengenalan", "Pengenalan", "# Pengenalan\n| Bagian | `lab` | Anda |\n|---|---|---|\n| Situs | ya | |\n")];
    render(<Docs sub="01-pengenalan" />);
    await wait();
    const row = document.querySelector(".docs-body .tbl-stack tbody tr")!;
    expect(row.querySelector("th[scope=row]")?.textContent).toBe("Situs");
    expect([...row.querySelectorAll("td")].map((c) => [c.dataset.label, c.textContent])).toEqual([["lab", "ya"], [undefined, ""]]);
  });

  it("code block: the copy result is shown on its button, and a failure is reported", async () => {
    const write = vi.fn(async (_: string) => {});
    Object.defineProperty(navigator, "clipboard", { value: { writeText: write }, configurable: true });
    render(<Docs sub="01-pengenalan" />);
    await wait();
    const btn = document.querySelector(".docs-copy") as HTMLButtonElement;
    const before = btn.textContent;
    fireEvent.click(btn);
    await waitFor(() => expect(btn.textContent).not.toBe(before));
    expect(write).toHaveBeenCalledWith("macpanel status");
    write.mockRejectedValueOnce(new Error("diblokir"));
    fireEvent.click(btn);
    await waitFor(() => expect(document.querySelector(".docs-body [role=status]")).toBeTruthy());
  });

  it("the pager points to the previous and next chapter; the first chapter has no Previous", async () => {
    render(<Docs sub="02-website" />);
    await wait();
    expect([...document.querySelectorAll(".docs-pg")].map((a) => a.getAttribute("href"))).toEqual(["#/dokumen/01-pengenalan", "#/dokumen/03-database"]);
    cleanup();
    render(<Docs sub="01-pengenalan" />);
    await wait();
    expect([...document.querySelectorAll(".docs-pg")].map((a) => a.getAttribute("href"))).toEqual(["#/dokumen/02-website"]);
  });

  it("the search filters, shows the count and highlighted snippets, and gives a message when there are no results", async () => {
    render(<Docs sub="01-pengenalan" />);
    await wait();
    const input = document.querySelector(".docs-search input") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "docker" } });
    expect(document.querySelectorAll(".docs-index a")).toHaveLength(1);
    expect(document.querySelector(".docs-snip mark")?.textContent).toBe("docker");
    expect(document.querySelector(".docs-count")?.textContent).toBe("1");
    fireEvent.change(input, { target: { value: "zzzz" } });
    expect(document.querySelectorAll(".docs-index a")).toHaveLength(0);
    expect(document.querySelector(".docs-none")).toBeTruthy();
  });

  it("says so when the language served differs from the interface language", async () => {
    payload.lang = "xx";
    render(<Docs sub="01-pengenalan" />);
    await wait();
    expect(document.querySelector(".docs-note")).toBeTruthy();
    cleanup();
    payload.lang = "id";
    render(<Docs sub="01-pengenalan" />);
    await wait();
    expect(document.querySelector(".docs-note")).toBeNull();
  });
});
