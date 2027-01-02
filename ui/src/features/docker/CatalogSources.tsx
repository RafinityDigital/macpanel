import { useState } from "react";
import { GitBranch, Plus, RefreshCw, Trash2 } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, ConfirmDialog, EmptyState, Field, Form, FormEnd, Send, State, unless, usePoll, useReply } from "../../ui";
import { errMsg } from "../../serverText";
import { useNoteExpire } from "../ui/useExpire";
import { validSourceUrl, type CatalogSource } from "./appModel";

type Note = { tone: "ok" | "bad"; text: string } | null;

// Icons: GitBranch = catalog source (Git repo), Plus = add, RefreshCw = sync again, Trash2 = remove.

/** Extra catalog sources from Git repos. Their apps are not verified: the contents are reviewed and approved during the installation. */
export function CatalogSources({ onChanged }: { onChanged: () => void }) {
  const t = useT();
  const q = usePoll(() => get<{ sources: CatalogSource[] }>("/api/docker/catalog/sources"), 30000);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const [del, setDel] = useState<CatalogSource | null>(null);
  const sources = q.data?.sources ?? [];
  const said = useReply<"url">({ url: ["err.docker.invalid_url_https_required"] });

  const run = async (key: string, call: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    setNote(null);
    said.clear();
    try {
      await call();
      await q.reload();
      onChanged();
      setNote({ tone: "ok", text: ok });
    } catch (e) {
      if (!said.fail(e)) setNote({ tone: "bad", text: errText(e) });
    } finally {
      setBusy("");
    }
  };

  return (
    <Card title={t("dev.docker.src.title")}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload} skeleton="cards">
        <div className="stack">
          <p className="small muted">{t("dev.docker.src.intro")}</p>
          {note && <Alert tone={note.tone}>{note.text}</Alert>}
          {sources.length === 0 && <EmptyState kind="start" compact icon={GitBranch} title={t("empty.src.t")} desc={t("empty.src.d")} />}
          <ul className="list">
            {sources.map((s) => (
              <li key={s.id} className="list-row">
                <span className="stack">
                  <strong>{s.id}</strong>
                  <span className="small muted mono">{s.url}</span>
                  <span className="small muted">{t("dev.docker.src.apps", { n: s.apps.length })}{s.rejected.length > 0 && ` · ${t("dev.docker.src.rejected", { n: s.rejected.length })}`}</span>
                  {s.rejected.map((r) => <span key={r.file} className="small muted">{r.file}: {errMsg(r.why)}</span>)}
                </span>
                <span className="row">
                  <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => void run(`sync-${s.id}`, () => post(`/api/docker/catalog/sources/${s.id}/sync`, {}), t("dev.docker.src.synced"))}>
                    <RefreshCw size={16} aria-hidden="true" /> {busy === `sync-${s.id}` ? t("dev.docker.src.syncing") : t("dev.docker.src.sync")}
                  </button>
                  <button type="button" className="btn btn-sm btn-danger-ghost" disabled={!!busy} onClick={() => setDel(s)}>
                    <Trash2 size={16} aria-hidden="true" /> {t("dev.docker.src.remove")}
                  </button>
                </span>
              </li>
            ))}
          </ul>
          <Form
            className="stack"
            onSubmit={() => {
              if (!busy) void run("add", async () => { await post("/api/docker/catalog/sources", { url: url.trim() }); setUrl(""); }, t("dev.docker.src.added"));
            }}
          >
            <Field label={t("dev.docker.src.url")} hint={t("dev.docker.src.urlHint")} need={!url.trim()} err={unless(url.trim(), validSourceUrl(url.trim()), t("dev.docker.src.urlBad"))} late reply={said.at("url")}>
              {(id, h, bad) => <input id={id} aria-describedby={h} aria-invalid={bad} type="url" required inputMode="url" autoComplete="off" spellCheck={false} placeholder={t("dev.docker.src.urlPh")} value={url} disabled={!!busy} onChange={(e) => setUrl(e.target.value)} />}
            </Field>
            <FormEnd className="form-end form-end-start">
              <Send busy={!!busy}>
                <Plus size={18} aria-hidden="true" /> {busy === "add" ? t("dev.docker.src.adding") : t("dev.docker.src.add")}
              </Send>
            </FormEnd>
          </Form>
        </div>
      </State>
      {del && (
        <ConfirmDialog
          title={t("dev.docker.src.removeTitle", { id: del.id })}
          body={t("dev.docker.src.removeBody")}
          word={del.id}
          verb={t("dev.docker.src.remove")}
          onClose={() => setDel(null)}
          onConfirm={async () => {
            const id = del.id;
            setDel(null);
            await run(`rm-${id}`, () => post(`/api/docker/catalog/sources/${id}/remove`, {}), t("dev.docker.src.removed"));
          }}
        />
      )}
    </Card>
  );
}
