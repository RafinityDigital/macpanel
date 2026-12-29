export interface DocLike { name: string; title: string; content: string }
export interface Heading { level: 2 | 3; text: string; id: string }
export interface Snippet { before: string; match: string; after: string }
export interface Hit { doc: DocLike; titleHit: boolean; count: number; snippet: Snippet | null }

/** Strips inline markdown marks so that title/snippet texts are clean. */
export function plain(s: string): string {
  return s.replace(/`([^`]+)`/g, "$1").replace(/\*\*([^*]+)\*\*/g, "$1").replace(/\*([^*\s][^*]*)\*/g, "$1").replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").trim();
}

export function slugify(s: string): string {
  const base = plain(s).toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return base || "bagian";
}

/** Generator of unique ids, in order; shared by the table of contents and the renderer so that the ids always match. */
export function makeSlugger(): (text: string) => string {
  const used = new Map<string, number>();
  return (text) => {
    const b = slugify(text);
    const n = used.get(b) ?? 0;
    used.set(b, n + 1);
    return n === 0 ? b : `${b}-${n + 1}`;
  };
}

/** Headings of level 2 and 3 (outside code blocks). All levels >=2 count for the ids, so that the slug order is the same as in the renderer. */
export function extractHeadings(md: string): Heading[] {
  const slug = makeSlugger();
  const out: Heading[] = [];
  let fence = false;
  for (const ln of md.replace(/\r/g, "").split("\n")) {
    if (ln.startsWith("```")) { fence = !fence; continue; }
    if (fence) continue;
    const h = /^(#{2,4})\s+(.*)$/.exec(ln);
    if (!h) continue;
    const id = slug(h[2]);
    if (h[1].length <= 3) out.push({ level: h[1].length as 2 | 3, text: plain(h[2]), id });
  }
  return out;
}

export function readMinutes(md: string): number {
  const words = md.replace(/```[\s\S]*?```/g, " ").split(/\s+/).filter(Boolean).length;
  return Math.max(1, Math.round(words / 200));
}

const ICONS: Array<[RegExp, string]> = [
  [/pengenalan|intro/, "intro"],
  [/website|situs/, "website"],
  [/database|basis/, "database"],
  [/runtime|php/, "runtime"],
  [/backup|cadang/, "backup"],
  [/aplikasi|layanan/, "apps"],
  [/pemantauan|monitor/, "monitor"],
  [/keamanan|akun/, "security"],
  [/perintah|macpanel|cli/, "cli"],
  [/pemecahan|masalah|trouble/, "help"],
  [/api|agen/, "api"],
  [/docker/, "docker"],
  [/proxy|warp|jaringan/, "network"],
];

/** Icon key from the file name (without the sequence number); unknown -> "doc". */
export function docIconKey(name: string): string {
  const base = name.replace(/^\d+-/, "");
  for (const [re, k] of ICONS) if (re.test(base)) return k;
  return "doc";
}

/** Plain text for search and snippets: without heading/list/quote marks, table separator rows, and table marks. */
export function searchText(md: string): string {
  return md
    .replace(/```\w*\n?/g, "")
    .split("\n")
    .filter((l) => !/^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(l))
    .map((l) => plain(l.replace(/^\s*(#{1,6}\s+|>\s?|[-*]\s+|\d+\.\s+)/, "").replace(/^\s*\||\|\s*$/g, "").replace(/\s*\|\s*/g, " · ")))
    .join(" ")
    .replace(/\s+/g, " ")
    .trim();
}

/** Searches titles and contents; titles come first, then the number of hits. The snippet comes from the first match in the contents. */
export function searchDocs(docs: readonly DocLike[], term: string): Hit[] {
  const q = term.trim().toLowerCase();
  if (!q) return docs.map((doc) => ({ doc, titleHit: false, count: 0, snippet: null }));
  const hits: Hit[] = [];
  for (const doc of docs) {
    const text = searchText(doc.content);
    const low = text.toLowerCase();
    let count = 0;
    let first = -1;
    for (let i = low.indexOf(q); i !== -1; i = low.indexOf(q, i + q.length)) {
      if (first < 0) first = i;
      count++;
    }
    const titleHit = doc.title.toLowerCase().includes(q);
    if (!titleHit && count === 0) continue;
    let snippet: Snippet | null = null;
    if (first >= 0) {
      const a = Math.max(0, first - 40);
      const b = Math.min(text.length, first + q.length + 70);
      const clip = (s: string) => s.replace(/\s+/g, " ");
      snippet = { before: (a > 0 ? "…" : "") + clip(text.slice(a, first)), match: text.slice(first, first + q.length), after: clip(text.slice(first + q.length, b)) + (b < text.length ? "…" : "") };
    }
    hits.push({ doc, titleHit, count, snippet });
  }
  return hits.sort((x, y) => Number(y.titleHit) - Number(x.titleHit) || y.count - x.count || x.doc.name.localeCompare(y.doc.name));
}

export function neighbors<T extends { name: string }>(docs: readonly T[], name: string): { prev: T | null; next: T | null } {
  const i = docs.findIndex((d) => d.name === name);
  if (i < 0) return { prev: null, next: null };
  return { prev: docs[i - 1] ?? null, next: docs[i + 1] ?? null };
}
