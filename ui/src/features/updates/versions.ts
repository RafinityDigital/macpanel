import { localeTag } from "../../i18n";

/** GET /api/updates/versions (internal/updates/history.go). All texts are plain text with only **bold** and `code` in it. */
export interface Release {
  version: string;
  /** YYYY-MM-DD, or "" with whatever the file has instead in `label`. */
  date: string;
  label: string;
  /** Language of the text; "" = this version has no notes. */
  lang: string;
  intro: string[];
  sections: { kind: string; title: string; items: string[] }[];
}

export interface Attempt {
  at: number;
  to: string;
  result: string;
  error: string;
}

export interface Entry extends Release {
  /** "" = older than the first version that was recorded, so nobody knows whether it ran here. */
  state: "now" | "installed" | "skipped" | "";
  installs: { at: number; version: string }[];
  attempts: Attempt[];
}

export interface Versions {
  version: string;
  since: number;
  status: "latest" | "new" | "unknown" | "nogit";
  latest: string;
  url: string;
  checked: number;
  first: number;
  news: Entry[];
  history: Entry[];
}

export const TAB = "#/pembaruan/macpanel";

/** The day of a release, without a time zone in between: 29 December is 29 December everywhere. */
export function releaseDay(r: Release): string {
  const [y, m, d] = r.date.split("-").map(Number);
  return y ? new Date(y, m - 1, d).toLocaleDateString(localeTag(), { dateStyle: "medium" }) : r.label;
}

export interface Piece {
  as: "text" | "bold" | "code";
  text: string;
}

/** Splits a text at **bold** and `code`; everything else stays as it is, also HTML and links. */
export function pieces(text: string): Piece[] {
  // split() puts what matched at the odd places.
  return text
    .split(/(`[^`]+`|\*\*(?!\s)[^*]+\*\*)/)
    .map((s, i): Piece => (i % 2 === 0 ? { as: "text", text: s } : s[0] === "`" ? { as: "code", text: s.slice(1, -1) } : { as: "bold", text: s.slice(2, -2) }))
    .filter((p) => p.text);
}

/** What the search field looks through. */
export const searchText = (e: Entry): string =>
  [e.version, releaseDay(e), ...e.installs.map((i) => i.version), ...e.attempts.map((a) => a.to), ...e.intro, ...e.sections.flatMap((s) => s.items)].join(" ").replace(/\*\*|`/g, "");
