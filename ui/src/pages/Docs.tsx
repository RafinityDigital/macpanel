import { Fragment, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Activity, BookOpen, Boxes, Check, ChevronLeft, ChevronRight, Clock, Container, Copy, Database, DatabaseBackup, FileText, Globe, Languages, LifeBuoy, ListTree, Network, Plug, Search, Server, ShieldCheck, Terminal, type LucideIcon } from "lucide-react";
import { get } from "../api";
import { EmptySearch, PageHead, State, useLoad } from "../ui";
import { currentLang, useT } from "../i18n";
import { docIconKey, extractHeadings, makeSlugger, neighbors, plain, readMinutes, searchDocs } from "../features/docs/docsModel";
import { useCopy } from "../features/ui/CommandRow";
import { Fold } from "../features/ui/Fold";

interface Doc { name: string; title: string; content: string }

// ---------- Safe Markdown: only builds React elements, never inserts HTML ----------

const DOC_LINK = /^(?:\.\/)?(\d\d-[a-z0-9-]+)\.md(?:#.*)?$/;

function inline(text: string, key: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\[[^\]]+\]\([^)\s]+\))|(\*[^*\s][^*]*\*)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    const k = `${key}-${i++}`;
    if (m[1]) out.push(<code key={k} className="mono">{t.slice(1, -1)}</code>);
    else if (m[2]) out.push(<strong key={k}>{t.slice(2, -2)}</strong>);
    else if (m[4]) out.push(<em key={k}>{t.slice(1, -1)}</em>);
    else {
      const mm = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(t);
      const label = mm?.[1] ?? t;
      const href = mm?.[2] ?? "";
      const d = DOC_LINK.exec(href);
      if (d) out.push(<a key={k} href={`#/dokumen/${d[1]}`}>{label}</a>);
      else if (/^https?:\/\//i.test(href)) out.push(<a key={k} href={href} target="_blank" rel="noopener noreferrer">{label}</a>);
      else out.push(<Fragment key={k}>{label}</Fragment>);
    }
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const isSep = (s: string) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(s);
const cells = (s: string) => s.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
const blockStart = (s: string) => /^(#{1,4}\s|```|\s*[-*]\s+|\s*\d+\.\s+|>\s?|---+\s*$|\|)/.test(s);

function CodeBlock({ code }: { code: string }) {
  const t = useT();
  const { state, copy } = useCopy();
  return (
    <>
      <div className="docs-code">
        <pre className="mono docs-pre"><code>{code}</code></pre>
        <button data-read type="button" className="btn btn-sm docs-copy" onClick={() => void copy(code)}>
          {state === "ok" ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}
          <span>{t(state === "ok" ? "ops.dc.copied" : "ops.dc.copy")}</span>
        </button>
      </div>
      {state === "fail" && <p className="small" role="status">{t("system.clipFail")}</p>}
    </>
  );
}

const ITEM = /^(\s*)([-*]|\d+\.)\s+(.*)$/;

/** An item that is indented deeper becomes a child of the item above it. The first number is kept, because steps interrupted by a paragraph or a code block
 *  become a new list. */
function renderList(lines: string[], key: string): ReactNode {
  const [, indent, mark] = ITEM.exec(lines[0])!;
  const items: { text: string; kids: string[] }[] = [];
  for (const ln of lines) {
    const m = ITEM.exec(ln);
    const cur = items[items.length - 1];
    if (m && (!cur || m[1].length <= indent.length)) items.push({ text: m[3], kids: [] });
    else if (m || cur.kids.length > 0) cur.kids.push(ln);
    else cur.text += " " + ln.trim();
  }
  const li = items.map((it, j) => <li key={j}>{inline(it.text, `${key}l${j}`)}{it.kids.length > 0 && renderList(it.kids, `${key}l${j}s`)}</li>);
  return /\d/.test(mark) ? <ol key={key} className="docs-list" start={parseInt(mark, 10)}>{li}</ol> : <ul key={key} className="docs-list">{li}</ul>;
}

export function renderMarkdown(src: string): ReactNode[] {
  const lines = src.replace(/\r/g, "").split("\n");
  const out: ReactNode[] = [];
  const slug = makeSlugger();
  let i = 0;
  let n = 0;
  while (i < lines.length) {
    const ln = lines[i];
    const key = `b${n++}`;
    if (!ln.trim()) { i++; continue; }
    if (ln.startsWith("```")) {
      const buf: string[] = [];
      i++;
      while (i < lines.length && !lines[i].startsWith("```")) buf.push(lines[i++]);
      i++;
      out.push(<CodeBlock key={key} code={buf.join("\n")} />);
      continue;
    }
    const h = /^(#{1,4})\s+(.*)$/.exec(ln);
    if (h) {
      const L = h[1].length;
      const body = inline(h[2], key);
      const id = L >= 2 ? slug(h[2]) : undefined;
      out.push(L === 1 ? <h1 key={key} className="docs-h1">{body}</h1> : L === 2 ? <h2 key={key} id={id} tabIndex={-1} className="docs-h2">{body}</h2> : <h3 key={key} id={id} tabIndex={-1} className="docs-h3">{body}</h3>);
      i++;
      continue;
    }
    if (/^---+\s*$/.test(ln)) { out.push(<hr key={key} />); i++; continue; }
    if (ln.trim().startsWith("|") && i + 1 < lines.length && isSep(lines[i + 1])) {
      const head = cells(ln);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(cells(lines[i++]));
      out.push(
        <div key={key} className="tbl-wrap">
          <table className="tbl tbl-stack">
            <thead><tr>{head.map((c, j) => <th key={j} scope="col">{inline(c, `${key}h${j}`)}</th>)}</tr></thead>
            <tbody>{rows.map((r, a) => <tr key={a}>{r.map((c, j) => j === 0 ? <th key={j} scope="row">{inline(c, `${key}r${a}c${j}`)}</th> : <td key={j} data-label={c ? plain(head[j] ?? "") : undefined}>{inline(c, `${key}r${a}c${j}`)}</td>)}</tr>)}</tbody>
          </table>
        </div>,
      );
      continue;
    }
    const item = ITEM.exec(ln);
    if (item) {
      const ordered = /\d/.test(item[2]);
      const buf = [ln];
      i++;
      for (let m; i < lines.length; i++) {
        m = ITEM.exec(lines[i]);
        if (m ? m[1].length > item[1].length || /\d/.test(m[2]) === ordered : /^\s{2,}\S/.test(lines[i])) buf.push(lines[i]);
        else break;
      }
      out.push(renderList(buf, key));
      continue;
    }
    if (/^>\s?/.test(ln)) {
      const buf: string[] = [];
      while (i < lines.length && /^>\s?/.test(lines[i])) buf.push(lines[i++].replace(/^>\s?/, ""));
      out.push(<blockquote key={key} className="docs-quote">{inline(buf.join(" "), key)}</blockquote>);
      continue;
    }
    const para: string[] = [ln.trim()];
    i++;
    while (i < lines.length && lines[i].trim() && !blockStart(lines[i])) para.push(lines[i++].trim());
    out.push(<p key={key}>{inline(para.join(" "), key)}</p>);
  }
  return out;
}

// ---------- page ----------

const ICONS: Record<string, LucideIcon> = { intro: BookOpen, website: Globe, database: Database, runtime: Boxes, backup: DatabaseBackup, apps: Server, monitor: Activity, security: ShieldCheck, cli: Terminal, help: LifeBuoy, api: Plug, docker: Container, network: Network, doc: FileText };
const DocIcon = ({ name, size = 18 }: { name: string; size?: number }) => {
  const I = ICONS[docIconKey(name)] ?? FileText;
  return <I size={size} className="docs-ic" aria-hidden="true" />;
};

const reducedMotion = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

export default function Docs({ sub }: { sub: string }) {
  const t = useT();
  const lang = currentLang();
  const q = useLoad(() => get<{ docs: Doc[]; lang?: string }>(`/api/docs?lang=${encodeURIComponent(lang)}`), [lang]);
  const [term, setTerm] = useState("");
  const [active, setActive] = useState("");
  const article = useRef<HTMLElement>(null);
  const index = useRef<HTMLUListElement>(null);
  const docs = q.data?.docs ?? [];
  const needle = term.trim();
  const hits = useMemo(() => searchDocs(docs, needle), [docs, needle]);
  const cur = docs.find((d) => d.name === sub) ?? (needle ? hits[0]?.doc : docs[0]);
  const body = useMemo(() => (cur ? renderMarkdown(cur.content.replace(/^\s*#\s+[^\n]*\n/, "")) : []), [cur]);
  const heads = useMemo(() => (cur ? extractHeadings(cur.content) : []), [cur]);
  const nb = cur ? neighbors(docs, cur.name) : { prev: null, next: null };

  // Another document: back to the top and reset the active section.
  useEffect(() => {
    setActive("");
    document.querySelector(".main")?.scrollTo?.(0, 0);
    window.scrollTo?.(0, 0);
  }, [cur?.name]);

  // Narrow screen: the chapter list is one row that can be scrolled; the active chapter is brought to the center.
  useEffect(() => {
    const ul = index.current;
    if (!ul || ul.scrollWidth <= ul.clientWidth) return;
    ul.querySelector<HTMLElement>('[aria-current="page"]')?.scrollIntoView?.({ inline: "center", block: "nearest" });
  }, [cur?.name]);

  // Scrollspy: the section closest to the top edge.
  useEffect(() => {
    const el = article.current;
    if (!el || typeof IntersectionObserver === "undefined" || heads.length === 0) return;
    const seen = new Set<string>();
    const io = new IntersectionObserver(
      (es) => {
        for (const e of es) (e.isIntersecting ? seen.add(e.target.id) : seen.delete(e.target.id));
        const first = heads.find((h) => seen.has(h.id));
        if (first) setActive(first.id);
      },
      { rootMargin: "-72px 0px -70% 0px" },
    );
    for (const h of heads) {
      const n = document.getElementById(h.id);
      if (n) io.observe(n);
    }
    return () => io.disconnect();
  }, [heads, body]);

  const jump = (id: string) => {
    const n = document.getElementById(id);
    if (!n) return;
    n.scrollIntoView?.({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" });
    n.focus({ preventScroll: true });
    setActive(id);
  };

  const toc = (cls: string) => (
    <ul className={cls}>
      {heads.map((h) => (
        <li key={h.id} className={h.level === 3 ? "sub" : ""}>
          <button data-read type="button" aria-current={active === h.id ? "location" : undefined} onClick={() => jump(h.id)}>{h.text}</button>
        </li>
      ))}
    </ul>
  );

  return (
    <>
      <PageHead title={t("nav.docs")} desc={t("ops.dc.desc")} />
      {q.data && (q.data.lang ?? "id") !== lang && <p className="small muted docs-note"><Languages size={16} aria-hidden="true" /> {t("ops.dc.langNote")}</p>}
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} empty={!!q.data && docs.length === 0} emptyState={{ kind: "off", icon: BookOpen, title: t("empty.docs.t"), desc: t("empty.docs.d") }} onRetry={q.reload}>
        <div className="docs-layout">
          <nav className="docs-nav" aria-label={t("ops.dc.list")}>
            <label className="docs-search">
              <Search size={16} aria-hidden="true" />
              <span className="sr">{t("ops.dc.search")}</span>
              <input type="search" placeholder={t("ops.search")} value={term} onChange={(e) => setTerm(e.target.value)} maxLength={80} />
            </label>
            {needle && <p className="small muted docs-found" role="status">{t("ops.dc.results", { n: hits.length })}</p>}
            <ul ref={index} className={`docs-index${needle ? " searching" : ""}`}>
              {hits.map((h) => (
                <li key={h.doc.name}>
                  <a href={`#/dokumen/${h.doc.name}`} aria-current={cur?.name === h.doc.name ? "page" : undefined}>
                    <DocIcon name={h.doc.name} />
                    <span className="docs-item">
                      <span className="docs-item-title">{h.doc.title}</span>
                      {h.snippet && <span className="small muted docs-snip">{h.snippet.before}<mark>{h.snippet.match}</mark>{h.snippet.after}</span>}
                    </span>
                    {needle && h.count > 0 && <span className="docs-count" aria-label={t("ops.dc.matches", { n: h.count })}>{h.count}</span>}
                  </a>
                </li>
              ))}
              {hits.length === 0 && <li className="docs-none"><EmptySearch q={term} onClear={() => setTerm("")} compact /></li>}
            </ul>
          </nav>
          {cur && (
            <div className="docs-main">
              <article className="card docs-article" ref={article}>
                <header className="docs-head">
                  <span className="docs-tile"><DocIcon name={cur.name} size={24} /></span>
                  <div>
                    <h2 className="docs-title">{cur.title}</h2>
                    <p className="small muted docs-meta">
                      <span><Clock size={14} aria-hidden="true" /> {t("ops.dc.minutes", { n: readMinutes(cur.content) })}</span>
                      <span><ListTree size={14} aria-hidden="true" /> {t("ops.dc.sections", { n: heads.filter((h) => h.level === 2).length })}</span>
                    </p>
                  </div>
                </header>
                {heads.length > 1 && (
                  <Fold title={t("ops.dc.toc")} className="docs-toc-m">
                    {toc("docs-toc-list")}
                  </Fold>
                )}
                <div className="docs-body">{body}</div>
                {(nb.prev || nb.next) && (
                  <nav className="docs-pager" aria-label={t("ops.dc.pager")}>
                    {nb.prev ? (
                      <a className="docs-pg prev" href={`#/dokumen/${nb.prev.name}`}>
                        <ChevronLeft size={18} aria-hidden="true" />
                        <span><span className="small muted">{t("ops.dc.prev")}</span><strong><DocIcon name={nb.prev.name} size={16} /> {plain(nb.prev.title)}</strong></span>
                      </a>
                    ) : <span />}
                    {nb.next ? (
                      <a className="docs-pg next" href={`#/dokumen/${nb.next.name}`}>
                        <span><span className="small muted">{t("ops.dc.next")}</span><strong><DocIcon name={nb.next.name} size={16} /> {plain(nb.next.title)}</strong></span>
                        <ChevronRight size={18} aria-hidden="true" />
                      </a>
                    ) : <span />}
                  </nav>
                )}
              </article>
              {heads.length > 1 && (
                <aside className="docs-toc" aria-label={t("ops.dc.toc")}>
                  <p className="docs-toc-title"><ListTree size={16} aria-hidden="true" /> {t("ops.dc.toc")}</p>
                  {toc("docs-toc-list")}
                </aside>
              )}
            </div>
          )}
        </div>
      </State>
    </>
  );
}
