import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { BookOpen, Compass, Cog, Database, Globe, Loader2, Search as SearchIcon, Server, CornerDownLeft } from "lucide-react";
import { get } from "../../api";
import { can, isOperator, mayOpen, roleKey } from "../../role";
import { peekMe } from "../profile/avatar";
import { Modal } from "../../ui";
import { currentLang, useLang, useT } from "../../i18n";
import ErrorBoundary from "../../ErrorBoundary";
import { fromDatabases, fromDocs, fromServices, fromSites, fromTasks, GROUP_ORDER, GROUP_PAGE, PAGES, rank, type Group, type Item } from "./model";

// Icon per kind of result, chosen to match the content: Compass = page, Globe = site, Server = service, Database, Cog = task, BookOpen = document.
const ICON: Record<Group, typeof Globe> = { Halaman: Compass, Website: Globe, Layanan: Server, Database: Database, Tugas: Cog, Dokumen: BookOpen };

const TTL = 60_000;
let cache: { at: number; lang: string; who: string; items: Item[]; failed: number } | null = null;
/** What was found for one account is not shown to the next one that signs in here. */
const who = () => `${peekMe().user} ${roleKey()}`;
const cached = () => (cache?.who === who() ? cache : null);

async function loadIndex(): Promise<{ items: Item[]; failed: number }> {
  // A partly failed result is not reused (open again = try again), and the description of each row follows the language at load time.
  const had = cached();
  if (had && had.failed === 0 && had.lang === currentLang() && Date.now() - had.at < TTL) return had;
  const asker = who();
  const src = await Promise.allSettled([
    !can("view") ? [] : get<{ sites: Parameters<typeof fromSites>[0] }>("/api/sites").then((d) => fromSites(d.sites)),
    isOperator() ? [] : get<{ services: Parameters<typeof fromServices>[0] }>("/api/services").then((d) => fromServices(d.services)),
    !can("dbBackup", "dbUsers") ? [] : get<{ databases: Record<string, string[]> }>("/api/db").then((d) => fromDatabases(d.databases)),
    isOperator() ? [] : get<{ tasks: Parameters<typeof fromTasks>[1] }>("/api/tasks/worker").then((d) => fromTasks("worker", d.tasks)),
    isOperator() ? [] : get<{ tasks: Parameters<typeof fromTasks>[1] }>("/api/tasks/job").then((d) => fromTasks("job", d.tasks)),
    get<{ docs: Parameters<typeof fromDocs>[0] }>(`/api/docs?lang=${encodeURIComponent(currentLang())}`).then((d) => fromDocs(d.docs)),
  ]);
  const items = src.flatMap((r) => (r.status === "fulfilled" ? r.value : []));
  cache = { at: Date.now(), lang: currentLang(), who: asker, items, failed: src.filter((r) => r.status === "rejected").length };
  return cache;
}

const typing = (t: EventTarget | null) => t instanceof HTMLElement && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName));

/** Button in the top bar + the search dialog. Ctrl/Cmd+K opens it from anywhere; "/" opens it when not typing. */
export default function GlobalSearch({ role }: { role: string }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((o) => !o && !document.body.classList.contains("modal-open")); // does not stack on top of another dialog (confirmation, password prompt)
      } else if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !typing(e.target) && !document.body.classList.contains("modal-open")) {
        e.preventDefault();
        setOpen(true);
      }
    };
    addEventListener("keydown", k);
    return () => removeEventListener("keydown", k);
  }, []);
  const t = useT();
  const key = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘K" : "Ctrl K";
  return (
    <>
      <button data-read className="top-search" onClick={() => setOpen(true)} aria-label={t("common.search.aria", { key })} aria-haspopup="dialog">
        <SearchIcon size={18} aria-hidden="true" />
        <span className="top-search-text">{t(role === "operator" ? "dev.search.phRole" : "common.search.short")}</span>
        <kbd className="kbd" aria-hidden="true">{key}</kbd>
      </button>
      {open && (
        <ErrorBoundary resetKey={String(open)}>
          <SearchDialog role={role} onClose={() => setOpen(false)} />
        </ErrorBoundary>
      )}
    </>
  );
}

function SearchDialog({ role, onClose }: { role: string; onClose: () => void }) {
  const t = useT();
  const lang = useLang();
  const [q, setQ] = useState("");
  const [data, setData] = useState<{ items: Item[]; failed: number } | null>(cached);
  const [active, setActive] = useState(0);
  const listId = useId();
  const list = useRef<HTMLUListElement>(null);
  useEffect(() => {
    let alive = true;
    void loadIndex().then((d) => alive && setData(d));
    return () => void (alive = false);
  }, []);
  const hits = useMemo(() => rank([...PAGES, ...(data?.items ?? [])], q, role), [q, data, role, lang]);
  useEffect(() => {
    setActive(0);
  }, [q]);
  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [active]);
  const go = useCallback((h: Item) => {
    onClose();
    location.hash = h.hash;
  }, [onClose]);
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") (e.preventDefault(), setActive((a) => Math.min(a + 1, hits.length - 1)));
    else if (e.key === "ArrowUp") (e.preventDefault(), setActive((a) => Math.max(a - 1, 0)));
    else if (e.key === "Home") (e.preventDefault(), setActive(0));
    else if (e.key === "End") (e.preventDefault(), setActive(hits.length - 1));
    else if (e.key === "Enter" && hits[active]) (e.preventDefault(), go(hits[active].item));
  };
  let last: Group | null = null;
  return (
    <Modal title={t("list.search")} onClose={onClose} wide>
      <div className="stack">
        <div className="search-box">
          <SearchIcon size={18} aria-hidden="true" />
          <input
            data-autofocus
            type="search"
            role="combobox"
            aria-expanded="true"
            aria-controls={listId}
            aria-activedescendant={hits[active] ? `${listId}-${active}` : undefined}
            aria-label={t(role === "operator" ? "dev.search.phRole" : "dev.search.aria")}
            placeholder={t(role === "operator" ? "dev.search.phRole" : "dev.search.ph")}
            autoComplete="off"
            spellCheck={false}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={onKey}
          />
        </div>
        <ul id={listId} ref={list} className="search-list" role="listbox" aria-label={t("dev.search.results")}>
          {hits.map((h, i) => {
            const Ic = ICON[h.item.group];
            const head = h.item.group !== last ? ((last = h.item.group), t(`dev.search.group.${h.item.group}`)) : null;
            return (
              <li key={h.item.id} role="presentation">
                {head && <p className="search-head" aria-hidden="true">{head}</p>}
                <div id={`${listId}-${i}`} role="option" aria-selected={i === active} className={`search-opt ${i === active ? "on" : ""}`} onMouseMove={() => i !== active && setActive(i)} onClick={() => go(h.item)}>
                  <Ic size={18} aria-hidden="true" className="icon" />
                  <span className="search-label">{h.item.label}</span>
                  {h.item.hint && <span className="small muted search-hint">{h.item.hint}</span>}
                  {i === active && <CornerDownLeft size={16} aria-hidden="true" className="icon search-enter" />}
                </div>
              </li>
            );
          })}
        </ul>
        {hits.length === 0 && (data ? <p className="state muted" role="status">{t(role === "operator" ? "dev.search.noneRole" : "dev.search.none", { q })}</p> : <p className="search-loading small muted" role="status"><Loader2 size={16} aria-hidden="true" className="spin" />{t("dev.search.searching")}</p>)}
        {!data && hits.length > 0 && (
          <p className="search-loading small muted" role="status">
            <Loader2 size={16} aria-hidden="true" className="spin" />
            {t("dev.search.loadingMore")}
          </p>
        )}
        {data && data.failed > 0 && <p className="small muted" role="status">{t("dev.search.failed", { n: data.failed })}</p>}
        <p className="small muted">{t("dev.search.keys", { groups: GROUP_ORDER.filter((g) => !GROUP_PAGE[g] || mayOpen(GROUP_PAGE[g], role)).map((g) => t(`dev.search.group.${g}`)).join(", ") })}</p>
      </div>
    </Modal>
  );
}
