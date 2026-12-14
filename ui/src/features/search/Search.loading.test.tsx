// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

// Data dinamis (situs, layanan, ...) tidak pernah selesai dimuat: dialog harus tetap menampilkan halaman statis,
// dengan baris status pemuatan di bawahnya (bukan skeleton daftar), dan tidak boleh berkata "tidak ada hasil".
vi.mock("../../api", () => ({
  get: () => new Promise(() => {}),
  errText: (e: unknown) => String(e),
}));

import GlobalSearch from "./Search";

// jsdom tidak punya scrollIntoView (dipakai untuk menggulir ke opsi aktif).
Element.prototype.scrollIntoView = function () {};

describe("GlobalSearch saat indeks masih dimuat", () => {
  afterEach(cleanup);

  it("menampilkan halaman statis + baris pemuatan, tanpa skeleton", () => {
    render(<GlobalSearch role="admin" />);
    fireEvent.click(screen.getByRole("button", { name: /cari|search/i }));
    expect(screen.getAllByRole("option").length).toBeGreaterThan(3);
    expect(document.querySelector(".sk-wrap")).toBeNull();
    const status = document.querySelector(".search-loading");
    expect(status).not.toBeNull();
    // Baris pemuatan ada SETELAH daftar, bukan menggantikan item yang sudah ada.
    const list = document.querySelector(".search-list")!;
    expect(list.compareDocumentPosition(status!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("kueri tanpa hasil saat masih memuat berkata 'mencari', bukan 'tidak ada hasil'", () => {
    render(<GlobalSearch role="admin" />);
    fireEvent.click(screen.getByRole("button", { name: /cari|search/i }));
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "zzqqxx-tidak-ada" } });
    expect(screen.queryAllByRole("option")).toHaveLength(0);
    const st = screen.getByRole("status");
    expect(st.className).toContain("search-loading");
    expect(st.textContent).not.toMatch(/tidak ada hasil|no results/i);
  });
});
