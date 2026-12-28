import { useT } from "../../i18n";
import { useCallback, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { ScrollRow, TabIcon } from "../../tabicons";
import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import { EmptySearch } from "../ui/EmptyState";
import { applyFacet, countFacets, filterItems, pageOf, summary, PAGE_SIZE, type Facet, type FacetCount, type PageView } from "./paging";

// Icons: Search for the search field, ChevronLeft/Right for the previous/next page. The arrow shows the direction, so it fits.

export interface ListView<T> {
  q: string;
  setQ: (s: string) => void;
  view: PageView<T>;
  /** All results after filter and search (not only this page), for "select all". */
  filtered: readonly T[];
  setPage: (p: number) => void;
  filteredCount: number;
  allCount: number;
  searching: boolean;
  facets: FacetCount[];
  facet: string;
  setFacet: (id: string) => void;
  /** Clears the query AND the filter (the "Clear search"/"Reset filter" button in the empty state). */
  clear: () => void;
}

/**
 * Search + pages for a list that is already fully loaded in the browser (sites, databases, workers, backups).
 * The page goes back to 1 when the query changes; when there are fewer items (e.g. after a delete) pageOf clamps the page by itself.
 * `init` is read only on the first render: the default filter, or the query from a link on another page.
 */
export function useListView<T>(items: readonly T[], text: (t: T) => string, size: number = PAGE_SIZE, facetDefs: readonly Facet<T>[] = [], init: { facet?: string; q?: string } = {}): ListView<T> {
  const [q, setQ] = useState(init.q ?? "");
  const [page, setPage] = useState(1);
  const [facet, setFacet] = useState(init.facet ?? "all");
  const facets = useMemo(() => countFacets(items, facetDefs), [items]); // eslint-disable-line react-hooks/exhaustive-deps
  const active = facets.some((f) => f.id === facet) ? facet : "all";
  const filtered = useMemo(() => filterItems(applyFacet(items, facetDefs, active), q, text), [items, q, active]); // eslint-disable-line react-hooks/exhaustive-deps
  const view = pageOf(filtered, page, size);
  useEffect(() => {
    setPage(1);
  }, [q, active]);
  const clear = useCallback(() => {
    setQ("");
    setFacet("all");
  }, []);
  return { q, setQ, view, filtered, setPage, filteredCount: filtered.length, allCount: items.length, searching: q.trim() !== "" || active !== "all", facets, facet: active, setFacet, clear };
}

/** No results for the query/filter of this list, with a button that clears both. */
export function ListEmpty<T>({ lv, compact, what }: { lv: ListView<T>; compact?: boolean; what?: string }) {
  return <EmptySearch q={lv.q} onClear={lv.clear} compact={compact} what={what} />;
}

/** Presentational filter tabs. Uses aria-pressed (this is a filter, not a tab panel). A tab with 0 items is hidden, except "All" and the selected one. */
export function FacetBar({ facets, value, onChange, label, counts = true }: { facets: readonly FacetCount[]; value: string; onChange: (id: string) => void; label: string; counts?: boolean }) {
  const t = useT();
  const shown = counts ? facets.filter((f) => f.id === "all" || f.count > 0 || f.id === value) : facets;
  if (shown.length <= 2) return null;
  return (
    <ScrollRow className="ftabs" role="group" aria-label={label} activeKey={value} prevLabel={t("common.scrollPrev")} nextLabel={t("common.scrollNext")}>
      {shown.map((f) => (
        <button data-read key={f.id} type="button" className={`ftab ${value === f.id ? "on" : ""}`} aria-pressed={value === f.id} onClick={() => onChange(f.id)}>
          <TabIcon id={f.id} />
          {f.label}{counts && <> <span className="ftab-n">{f.count}</span></>}
        </button>
      ))}
    </ScrollRow>
  );
}

export function FilterTabs<T>({ lv, label }: { lv: ListView<T>; label: string }) {
  return <FacetBar facets={lv.facets} value={lv.facet} onChange={lv.setFacet} label={label} />;
}

/** Search field with a visible label and a result summary that screen readers announce. Hidden when the list is small and nothing was searched yet. */
export function ListSearch<T>({ lv, label, hint, minItems = 8 }: { lv: ListView<T>; label?: string; hint?: string; minItems?: number }) {
  const id = useId();
  const t = useT();
  if (lv.allCount < minItems && !lv.searching) return null;
  return (
    <div className="list-tools">
      <div className="field list-search">
        <label htmlFor={id}>{label ?? t("list.search")}</label>
        <div className="search-wrap">
          <Search size={18} className="icon" aria-hidden="true" />
          <input id={id} type="search" value={lv.q} onChange={(e) => lv.setQ(e.target.value)} maxLength={80} autoComplete="off" placeholder={hint ?? t("list.hint")} />
        </div>
      </div>
      {/* 0 results: the empty state below already explains it; the summary is still announced to screen readers, but not shown twice. */}
      <p className={lv.filteredCount === 0 ? "sr" : "small muted"} role="status" aria-live="polite">
        {summary(lv.view, lv.allCount, lv.searching)}
      </p>
    </div>
  );
}

/**
 * Page buttons. Hidden when there is only one page.
 * When the focused button becomes disabled (on reaching the first/last page), the focus moves to the opposite button; without this the keyboard focus falls to
 * <body> and keyboard users lose their place.
 */
export function Pager<T>({ lv }: { lv: ListView<T> }) {
  const { page, pages } = lv.view;
  const t = useT();
  const prev = useRef<HTMLButtonElement>(null);
  const next = useRef<HTMLButtonElement>(null);
  const refocus = useRef<typeof prev | null>(null);
  // After the render: when the button that was just pressed is now disabled, move the focus to the opposite button.
  useEffect(() => {
    if (refocus.current) {
      refocus.current.current?.focus();
      refocus.current = null;
    }
  }, [page]);
  if (pages <= 1) return null;
  const go = (to: number, other: typeof prev) => {
    if (to <= 1 || to >= pages) refocus.current = other;
    lv.setPage(to);
  };
  return (
    <nav className="pager" aria-label={t("list.nav")}>
      <button data-read type="button" ref={prev} className="btn btn-sm" disabled={page <= 1} onClick={() => go(page - 1, next)}>
        <ChevronLeft size={16} aria-hidden="true" /> {t("list.prev")}
      </button>
      <span className="small muted" aria-current="page">
        {t("list.pages", { page, pages })}
      </span>
      <button data-read type="button" ref={next} className="btn btn-sm" disabled={page >= pages} onClick={() => go(page + 1, prev)}>
        {t("list.next")} <ChevronRight size={16} aria-hidden="true" />
      </button>
    </nav>
  );
}

/** A `<ul className="list">` list with search + pages. `render` returns the `<li>`. */
export function PagedList<T>({ items, text, render, label, hint, size, facets, facetLabel }: { items: readonly T[]; text: (t: T) => string; render: (t: T) => ReactNode; label?: string; hint?: string; size?: number; facets?: readonly Facet<T>[]; facetLabel?: string }) {
  const lv = useListView(items, text, size, facets);
  const t = useT();
  return (
    <>
      <FilterTabs lv={lv} label={facetLabel ?? t("list.filter")} />
      <ListSearch lv={lv} label={label} hint={hint} />
      {lv.filteredCount === 0 && lv.searching ? <ListEmpty lv={lv} compact /> : <ul className="list">{lv.view.rows.map(render)}</ul>}
      <Pager lv={lv} />
    </>
  );
}
