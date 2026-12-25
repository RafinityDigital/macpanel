// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FilterTabs, ListSearch, Pager, PagedList, useListView } from "./ListTools";

afterEach(cleanup);

const names = (n: number) => Array.from({ length: n }, (_, i) => `situs-${String(i + 1).padStart(2, "0")}`);

function Demo({ items, size = 10 }: { items: string[]; size?: number }) {
  const lv = useListView(items, (s) => s, size);
  return (
    <div>
      <ListSearch lv={lv} label="Cari situs" />
      <ul>
        {lv.view.rows.map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ul>
      <Pager lv={lv} />
    </div>
  );
}

const items = () => screen.queryAllByRole("listitem").map((li) => li.textContent);
const status = () => screen.queryByRole("status")?.textContent;

describe("ListSearch", () => {
  it("hidden when the list is small and nothing was searched yet", () => {
    render(<Demo items={names(5)} />);
    expect(screen.queryByLabelText("Cari situs")).toBeNull();
    expect(items()).toHaveLength(5);
  });
  it("shown when the list is large enough, with a visible label", () => {
    render(<Demo items={names(12)} />);
    expect(screen.getByLabelText("Cari situs")).toBeTruthy();
    expect(status()).toBe("1 sampai 10 dari 12");
  });
  it("typing filters, goes back to page 1 and states the number of matches", async () => {
    const u = userEvent.setup();
    render(<Demo items={names(30)} />);
    await u.click(screen.getByRole("button", { name: /Berikutnya/ }));
    expect(items()[0]).toBe("situs-11");
    await u.type(screen.getByLabelText("Cari situs"), "situs-2");
    expect(items()[0]).toBe("situs-20"); // back on page 1 of the filtered result
    expect(items()).toHaveLength(10); // items 20 to 29: exactly one full page
    expect(status()).toBe("10 dari 30 cocok.");
    expect(screen.queryByRole("navigation")).toBeNull();
  });
  it("no results: the search box stays so that it can be corrected, and the summary explains", async () => {
    const u = userEvent.setup();
    render(<Demo items={names(12)} />);
    await u.type(screen.getByLabelText("Cari situs"), "zzz");
    expect(items()).toHaveLength(0);
    expect(status()).toBe("Tidak ada yang cocok dari 12.");
    expect(screen.getByLabelText("Cari situs")).toBeTruthy();
    expect(screen.queryByRole("navigation")).toBeNull();
  });
  it("the summary has role status so that screen readers announce it", () => {
    render(<Demo items={names(12)} />);
    expect(screen.getByRole("status").getAttribute("aria-live")).toBe("polite");
  });
});

describe("Pager", () => {
  it("does not appear when there is only one page", () => {
    render(<Demo items={names(10)} />);
    expect(screen.queryByRole("navigation", { name: "Halaman daftar" })).toBeNull();
  });
  it("first page: the Previous button is disabled; last page: the Next button is disabled", async () => {
    const u = userEvent.setup();
    render(<Demo items={names(25)} />);
    const prev = () => screen.getByRole("button", { name: /Sebelumnya/ }) as HTMLButtonElement;
    const next = () => screen.getByRole("button", { name: /Berikutnya/ }) as HTMLButtonElement;
    expect([prev().disabled, next().disabled]).toEqual([true, false]);
    await u.click(next());
    await u.click(next());
    expect(screen.getByText("Halaman 3 dari 3")).toBeTruthy();
    expect([prev().disabled, next().disabled]).toEqual([false, true]);
    expect(items()).toHaveLength(5);
  });
  it("REGRESSION: on reaching the last page, the focus moves to Sebelumnya (it does not fall to body)", async () => {
    const u = userEvent.setup();
    render(<Demo items={names(25)} />);
    const next = screen.getByRole("button", { name: /Berikutnya/ });
    next.focus();
    await u.keyboard("{Enter}");
    await u.keyboard("{Enter}"); // now on page 3, so the Berikutnya button is disabled
    expect(screen.getByText("Halaman 3 dari 3")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: /Sebelumnya/ }));
  });
  it("REGRESSION: back on page 1, the focus moves to Berikutnya", async () => {
    const u = userEvent.setup();
    render(<Demo items={names(25)} />);
    await u.click(screen.getByRole("button", { name: /Berikutnya/ }));
    const prev = screen.getByRole("button", { name: /Sebelumnya/ });
    prev.focus();
    await u.keyboard("{Enter}");
    expect(screen.getByText("Halaman 1 dari 3")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: /Berikutnya/ }));
  });
  it("in the middle (not at an end) the focus stays on the pressed button", async () => {
    const u = userEvent.setup();
    render(<Demo items={names(45)} />);
    const next = screen.getByRole("button", { name: /Berikutnya/ });
    next.focus();
    await u.keyboard("{Enter}");
    expect(screen.getByText("Halaman 2 dari 5")).toBeTruthy();
    expect(document.activeElement).toBe(next);
  });
  it("marks the current page for assistive technology", () => {
    render(<Demo items={names(25)} />);
    const nav = screen.getByRole("navigation", { name: "Halaman daftar" });
    expect(within(nav).getByText("Halaman 1 dari 3").getAttribute("aria-current")).toBe("page");
  });
});

describe("useListView: items change", () => {
  it("the page is clamped when there are fewer items (e.g. after a delete) and no empty page is shown", async () => {
    const u = userEvent.setup();
    const { rerender } = render(<Demo items={names(25)} />);
    await u.click(screen.getByRole("button", { name: /Berikutnya/ }));
    await u.click(screen.getByRole("button", { name: /Berikutnya/ }));
    expect(items()).toHaveLength(5);
    rerender(<Demo items={names(12)} />);
    expect(items().length).toBeGreaterThan(0);
    expect(screen.getByText("Halaman 2 dari 2")).toBeTruthy();
  });
});

describe("PagedList", () => {
  it("renders the li from render() and uses search and pages", async () => {
    const u = userEvent.setup();
    render(<PagedList items={names(23)} text={(s) => s} label="Cari database" render={(s) => <li key={s}>{s}</li>} />);
    expect(items()).toHaveLength(10);
    await u.type(screen.getByLabelText("Cari database"), "-2");
    expect(items().every((t) => t?.includes("-2"))).toBe(true);
    expect(items()).toEqual(["situs-20", "situs-21", "situs-22", "situs-23"]);
  });
  it("small list: no search box and no pager", () => {
    render(<PagedList items={names(3)} text={(s) => s} render={(s) => <li key={s}>{s}</li>} />);
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(items()).toHaveLength(3);
  });
});

describe("tab filter", () => {
  const items = ["a-php", "b-php", "c-proxy", "d-proxy", "e-proxy", "f-kustom"];
  const facets = ["php", "proxy", "kustom", "statis"].map((k) => ({ id: k, label: k, test: (s: string) => s.endsWith(k) }));
  function F() {
    const lv = useListView(items, (s) => s, 2, facets);
    return (
      <div>
        <FilterTabs lv={lv} label="Filter jenis" />
        <ListSearch lv={lv} label="Cari" minItems={1} />
        <ul>{lv.view.rows.map((r) => <li key={r}>{r}</li>)}</ul>
        <Pager lv={lv} />
      </div>
    );
  }
  it("filters, keeps the tab counts and goes back to page 1", async () => {
    const u = userEvent.setup();
    render(<F />);
    const bar = screen.getByRole("group", { name: "Filter jenis" });
    expect(within(bar).getByRole("button", { name: /^proxy 3$/ })).toBeTruthy();
    expect(within(bar).queryByRole("button", { name: /statis/ })).toBeNull(); // a tab with 0 items is hidden
    await u.click(screen.getByRole("button", { name: "Berikutnya" })); // page 2 of All
    await u.click(within(bar).getByRole("button", { name: /^proxy/ }));
    expect(screen.getAllByRole("listitem").map((l) => l.textContent)).toEqual(["c-proxy", "d-proxy"]); // page 1 again
    expect(within(bar).getByRole("button", { name: /^proxy/ }).getAttribute("aria-pressed")).toBe("true");
    expect(within(bar).getByRole("button", { name: /^php 2$/ })).toBeTruthy(); // the count does not change
    await u.type(screen.getByRole("searchbox"), "e-");
    expect(screen.getAllByRole("listitem").map((l) => l.textContent)).toEqual(["e-proxy"]); // filter + search together
  });
});
