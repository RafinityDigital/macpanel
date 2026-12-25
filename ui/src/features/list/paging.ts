import { t } from "../../i18n";
// List logic: search and pages for data that is already in the browser, and merging cursor pages from the server.
// Pure (without React) so that it can be tested directly.

export const PAGE_SIZE = 10;

/** Lowercase, spaces tidied up. Shared by the search and the comparisons. */
export function norm(s: string): string {
  return s.toLowerCase().replace(/\s+/g, " ").trim();
}

/** Every word in the query must occur (AND). An empty query returns everything. No wildcards/regex: any character is searched literally. */
export function filterItems<T>(items: readonly T[], query: string, text: (t: T) => string): T[] {
  const words = norm(query).split(" ").filter(Boolean);
  if (words.length === 0) return items.slice();
  return items.filter((it) => {
    const hay = norm(text(it));
    return words.every((w) => hay.includes(w));
  });
}

export interface Facet<T> {
  id: string;
  label: string;
  test: (t: T) => boolean;
}

export interface FacetCount {
  id: string;
  label: string;
  count: number;
}

/** Number of items per facet, counted over the WHOLE list (not the search result) so the tab counts do not jump while typing. "All" always comes first. */
export function countFacets<T>(items: readonly T[], facets: readonly Facet<T>[]): FacetCount[] {
  return [{ id: "all", label: t("list.all"), count: items.length }, ...facets.map((f) => ({ id: f.id, label: f.label, count: items.filter(f.test).length }))];
}

/** Applies the selected facet. An unknown id (e.g. the facet is gone after the data changed) is treated as "All", not as an empty list. */
export function applyFacet<T>(items: readonly T[], facets: readonly Facet<T>[], id: string): T[] {
  const f = facets.find((x) => x.id === id);
  return f ? items.filter(f.test) : items.slice();
}

export interface PageView<T> {
  rows: T[];
  page: number; // 1-based, already clamped to the valid range
  pages: number; // minimal 1
  total: number;
  from: number; // 1-based; 0 when empty
  to: number;
}

/** Slices one page. A page number out of range is clamped (e.g. after items were deleted) and never produces a false empty page. */
export function pageOf<T>(items: readonly T[], page: number, size: number = PAGE_SIZE): PageView<T> {
  const sz = size >= 1 ? Math.floor(size) : PAGE_SIZE; // NaN, 0 and negative fall back to the default
  const total = items.length;
  const pages = Math.max(1, Math.ceil(total / sz));
  const p = Math.min(Math.max(1, Math.floor(page) || 1), pages);
  const start = (p - 1) * sz;
  const rows = items.slice(start, start + sz);
  return { rows, page: p, pages, total, from: total === 0 ? 0 : start + 1, to: start + rows.length };
}

/** Short sentence for screen readers and eyes: "11 to 20 of 47" / "3 of 47 match". */
export function summary(v: { from: number; to: number; total: number }, allCount: number, searching: boolean): string {
  if (v.total === 0) return searching ? t("list.none", { all: allCount }) : t("list.empty");
  if (v.total <= v.to - v.from + 1) return searching ? t("list.matchOf", { total: v.total, all: allCount }) : t("list.items", { total: v.total });
  const base = t("list.range", { from: v.from, to: v.to, total: v.total });
  return searching ? t("list.rangeSearch", { base, all: allCount }) : base;
}

// ---- cursor from the server ----

export interface CursorPage<T> {
  rows: T[];
  next: number; // 0 = no more
  total: number;
}

export interface CursorState<T extends { id: number }> {
  rows: T[];
  next: number;
  total: number;
}

export const emptyCursor = <T extends { id: number }>(): CursorState<T> => ({ rows: [], next: 0, total: 0 });

/** Merges in the next page. Rows with an id that is already there are dropped (safe when pages overlap because new data came in). */
export function appendPage<T extends { id: number }>(cur: CursorState<T>, pg: CursorPage<T>): CursorState<T> {
  const seen = new Set(cur.rows.map((r) => r.id));
  const fresh = (pg.rows ?? []).filter((r) => !seen.has(r.id));
  return { rows: [...cur.rows, ...fresh], next: pg.next ?? 0, total: pg.total ?? cur.total };
}

/** Refreshes the first page without dropping the pages already loaded: new rows in front, the same rows updated, the rest unchanged. */
export function refreshHead<T extends { id: number }>(cur: CursorState<T>, pg: CursorPage<T>): CursorState<T> {
  const head = pg.rows ?? [];
  const last = head[head.length - 1];
  const older = last && pg.next > 0 ? cur.rows.filter((r) => r.id < last.id) : [];
  return older.length === 0 ? appendPage(emptyCursor<T>(), pg) : { rows: [...head, ...older], next: cur.next, total: pg.total ?? cur.total };
}

/** Builds the path with limit/cursor/q. q is trimmed; an empty one is not sent. */
export function pagePath<B extends string>(base: B, o: { limit: number; cursor?: number; q?: string }): `${B}?${string}` {
  const p = new URLSearchParams();
  p.set("limit", String(o.limit));
  if (o.cursor && o.cursor > 0) p.set("cursor", String(o.cursor));
  const q = (o.q ?? "").trim();
  if (q) p.set("q", q);
  return `${base}?${p.toString()}`;
}
