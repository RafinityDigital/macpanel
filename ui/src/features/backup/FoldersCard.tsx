import { useEffect, useState } from "react";
import { ChevronRight, Folder, FolderPlus, FolderTree } from "lucide-react";
import { errText, get, getRole, post } from "../../api";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { errMsg } from "../../serverText";
import { Alert, Card, Chip, EmptyState, Modal, State, sentence, useLoad } from "../../ui";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { useNoteExpire } from "../ui/useExpire";
import { crumbsOf } from "./model";

interface Extra { path: string; kb: number; at: number; state: "ok" | "missing" | "link" | "denied" }
interface Level { path: string; folders: { name: string; path: string; why: string }[]; more: number }

/** Folders in the home folder that go into every backup besides MacPanel and Developer. `keep`: how many backups are kept, for what it costs on the backup disk. */
export default function FoldersCard({ keep }: { keep: number }) {
  const t = useT();
  const q = useLoad(() => get<{ folders: Extra[]; max: number }>("/api/backups/folders"));
  const viewer = getRole() === "viewer";
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const rows = q.data?.folders ?? [];
  const total = rows.reduce((n, r) => n + r.kb * 1024, 0);
  const remove = async (path: string) => {
    setBusy(path);
    setNote(null);
    try {
      await post("/api/backups/folders", { path, action: "remove" });
      setNote({ tone: "ok", text: t("ops.bkf.removed", { path }) });
      await q.reload();
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    } finally {
      setBusy("");
    }
  };
  const add = !viewer && rows.length > 0 && (
    <button type="button" className="btn" disabled={rows.length >= (q.data?.max ?? 0)} onClick={() => setAdding(true)}>
      <FolderPlus size={18} aria-hidden="true" /> {t("ops.bkf.add")}
    </button>
  );
  return (
    <Card title={t("ops.bkf.title")} action={add || undefined}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        <div className="stack">
          <p className="small muted">{t("ops.bkf.intro")}</p>
          {note && <Alert tone={note.tone}>{note.text}</Alert>}
          {rows.length === 0 ? (
            <EmptyState kind="start" compact icon={Folder} title={t("empty.bkf.t")} desc={t("empty.bkf.d")} action={viewer ? null : { label: t("ops.bkf.add"), icon: FolderPlus, onClick: () => setAdding(true) }} />
          ) : (
            <>
              <ul className="uplist">
                {rows.map((r) => (
                  <li key={r.path} className="uprow">
                    <div className="up-main">
                      <span className="mono up-name">~/{r.path}</span>
                      {r.state !== "ok" && <span className="small">{t(`ops.bkf.st.${r.state}`)}</span>}
                    </div>
                    <span className="up-ver">{r.state === "ok" ? (r.at ? fmtBytes(r.kb * 1024) : "") : <Chip tone="warn">{t("ops.bkf.out")}</Chip>}</span>
                    <div className="up-act">
                      {!viewer && (
                        <button type="button" className="btn" disabled={busy !== ""} onClick={() => void remove(r.path)}>
                          {t("ops.bkf.remove")}<span className="sr"> {r.path}</span>
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
              {total > 0 && <p className="small muted">{t("ops.bkf.cost", { one: fmtBytes(total), keep, all: fmtBytes(total * keep) })}</p>}
            </>
          )}
        </div>
      </State>
      {adding && (
        <Picker
          keep={keep}
          onClose={() => setAdding(false)}
          onAdded={(path) => {
            setAdding(false);
            setNote({ tone: "ok", text: t("ops.bkf.added", { path }) });
            void q.reload();
          }}
        />
      )}
    </Card>
  );
}

function Picker({ keep, onClose, onAdded }: { keep: number; onClose: () => void; onAdded: (path: string) => void }) {
  const t = useT();
  const [at, setAt] = useState("");
  const [tick, setTick] = useState(0);
  const [res, setRes] = useState<{ at: string; data?: Level; error?: string } | null>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => {
    let live = true;
    get<Level>(`/api/backups/folders/browse?path=${encodeURIComponent(at)}`)
      .then((data) => live && setRes({ at, data }))
      .catch((e) => live && setRes({ at, error: errText(e) }));
    return () => {
      live = false;
    };
  }, [at, tick]);
  const cur = res?.at === at ? res : null;
  const go = (p: string) => {
    setErr("");
    setAt(p);
  };
  const add = async (path: string) => {
    setBusy(path);
    setErr("");
    try {
      await post("/api/backups/folders", { path, action: "add" });
      onAdded(path);
    } catch (e) {
      setErr(errText(e));
      setBusy("");
    }
  };
  const crumbs = [{ label: t("ops.bkf.home"), path: "" }, ...crumbsOf(at)];
  return (
    <Modal title={t("ops.bkf.pick")} onClose={onClose} wide>
      <div className="stack bk-browse">
        <p className="small muted">{t("ops.bkf.pickNote", { keep })}</p>
        <nav aria-label={t("system.fold.crumbs")}>
          <ol className="bk-crumbs">
            {crumbs.map((c, i) => (
              <li key={c.path}>
                {i > 0 ? <ChevronRight size={16} className="bk-sep" aria-hidden="true" /> : <FolderTree size={16} aria-hidden="true" />}
                {i === crumbs.length - 1 ? (
                  <span className="bk-here" aria-current="page">{c.label}</span>
                ) : (
                  <button type="button" className="linklike bk-crumb" onClick={() => go(c.path)}>{c.label}</button>
                )}
              </li>
            ))}
          </ol>
        </nav>
        {err && <Alert>{err}</Alert>}
        <State loading={cur === null} error={cur?.error ?? ""} onRetry={() => { setRes(null); setTick((n) => n + 1); }}>
          {cur?.data && <Folders key={at} data={cur.data} busy={busy} onOpen={go} onAdd={(p) => void add(p)} />}
        </State>
      </div>
    </Modal>
  );
}

function Folders({ data, busy, onOpen, onAdd }: { data: Level; busy: string; onOpen: (p: string) => void; onAdd: (p: string) => void }) {
  const t = useT();
  const lv = useListView(data.folders, (f) => f.name, 10);
  if (data.folders.length === 0) return <EmptyState kind="start" compact icon={Folder} title={t("empty.bkf.none.t")} desc={t("empty.bkf.none.d")} />;
  return (
    <div className="stack">
      <ListSearch lv={lv} label={t("ops.bkf.search")} hint={t("ops.bkf.searchHint")} />
      {lv.filteredCount === 0 ? <ListEmpty lv={lv} compact /> : (
        <ul className="uplist">
          {lv.view.rows.map((f) => (
            <li key={f.path} className="pick-row">
              <div className="up-main">
                <button type="button" className="linklike bk-open" onClick={() => onOpen(f.path)}>
                  <Folder size={18} aria-hidden="true" />
                  <span className="mono">{f.name}</span>
                  <span className="sr"> {t("ops.bkf.open")}</span>
                </button>
                {f.why && <span className="small muted">{sentence(errMsg(f.why))}</span>}
              </div>
              {!f.why && (
                <button type="button" className="btn" disabled={busy !== ""} onClick={() => onAdd(f.path)}>
                  {t(busy === f.path ? "common.processing" : "ops.bkf.choose")}<span className="sr"> {f.name}</span>
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <Pager lv={lv} />
      {data.more > 0 && <p className="small muted">{t("ops.bkf.more", { n: data.more })}</p>}
    </div>
  );
}
