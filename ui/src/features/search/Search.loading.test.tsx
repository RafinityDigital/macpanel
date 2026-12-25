// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

// The dynamic data (sites, services, ...) never finishes loading: the dialog must still show the static pages, with a loading status line below them (not a
// list skeleton), and must not say "no results".
vi.mock("../../api", () => ({
  get: () => new Promise(() => {}),
  errText: (e: unknown) => String(e),
}));

import GlobalSearch from "./Search";

// jsdom has no scrollIntoView (used to scroll to the active option).
Element.prototype.scrollIntoView = function () {};

describe("GlobalSearch while the index is still loading", () => {
  afterEach(cleanup);

  it("shows the static pages + a loading line, without a skeleton", () => {
    render(<GlobalSearch role="admin" />);
    fireEvent.click(screen.getByRole("button", { name: /cari|search/i }));
    expect(screen.getAllByRole("option").length).toBeGreaterThan(3);
    expect(document.querySelector(".sk-wrap")).toBeNull();
    const status = document.querySelector(".search-loading");
    expect(status).not.toBeNull();
    // The loading line comes AFTER the list, it does not replace the items that are already there.
    const list = document.querySelector(".search-list")!;
    expect(list.compareDocumentPosition(status!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("a query without results while still loading says 'searching', not 'no results'", () => {
    render(<GlobalSearch role="admin" />);
    fireEvent.click(screen.getByRole("button", { name: /cari|search/i }));
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "zzqqxx-tidak-ada" } });
    expect(screen.queryAllByRole("option")).toHaveLength(0);
    const st = screen.getByRole("status");
    expect(st.className).toContain("search-loading");
    expect(st.textContent).not.toMatch(/tidak ada hasil|no results/i);
  });
});
