import { useState } from "react";
import { Trash2 } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { getRole } from "../../role";
import { Card, ConfirmDialog, Field, Form, FormEnd, Send, State, useLoad } from "../../ui";
import { ActionNote } from "../ui/ActionNote";
import { useNoteExpire } from "../ui/useExpire";
import { useRefocus } from "../ui/useRefocus";
import { dateOf, num, type Storage } from "./model";

type Note = { tone: "ok" | "bad"; text: string } | null;

/** How long visits are kept, and deleting them. `onChanged` lets the page read its numbers again. */
export function StorageCard({ onChanged }: { onChanged: () => void }) {
  const t = useT();
  const q = useLoad(() => get<Storage>("/api/traffic/storage"));
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  useRefocus();
  const done = async (text: string) => { setNote({ tone: "ok", text }); onChanged(); await q.reload(); };
  return (
    <Card title={t("an.st.title")}>
      <div className="stack">
        <ActionNote note={note} />
        <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
          {q.data && <Body d={q.data} onDone={done} onError={(e) => setNote({ tone: "bad", text: errText(e) })} />}
        </State>
      </div>
    </Card>
  );
}

function Body({ d, onDone, onError }: { d: Storage; onDone: (text: string) => Promise<void>; onError: (e: unknown) => void }) {
  const t = useT();
  const admin = getRole() === "admin";
  const [newKeep, setKeep] = useState<number | null>(null); // null = not changed here
  const [newRaw, setRaw] = useState<number | null>(null);
  const keep = newKeep ?? d.keep;
  const raw = newRaw ?? d.raw;
  const [picked, setSite] = useState("");
  const site = d.sites.includes(picked) ? picked : ""; // a site whose visits were just deleted is no longer in the list
  const [ask, setAsk] = useState<"keep" | "clear" | "">("");
  const [busy, setBusy] = useState(false);
  const less = keep < d.keep || raw < d.raw;
  const save = async () => {
    setBusy(true);
    try {
      await post("/api/traffic/storage", { keep, raw });
      await onDone(t("an.st.saved"));
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  };
  const days = (n: number) => t("an.st.days", { n });
  return (
    <div className="stack">
      <p className="small muted">{t("an.st.now", { rows: num(d.rows), raw: fmtBytes(d.raw_bytes) })}{d.oldest > 0 && <> {t("an.st.oldest", { date: dateOf(d.oldest) })}</>}</p>
      <Form className="stack" onSubmit={() => { if (less) setAsk("keep"); else void save(); }}>
        <div className="grid2">
          <Field label={t("an.st.keep")} hint={t("an.st.keepHint", { n: Math.round(d.numbers / 30) })}>
            {(id, h) => <select id={id} aria-describedby={h} value={keep} disabled={!admin || busy} onChange={(e) => setKeep(Number(e.target.value))}>{d.keep_choices.map((n) => <option key={n} value={n}>{days(n)}</option>)}</select>}
          </Field>
          <Field label={t("an.st.raw")} hint={t("an.st.rawHint")}>
            {(id, h) => <select id={id} aria-describedby={h} value={raw} disabled={!admin || busy} onChange={(e) => setRaw(Number(e.target.value))}>{d.raw_choices.map((n) => <option key={n} value={n}>{days(n)}</option>)}</select>}
          </Field>
        </div>
        <FormEnd why={keep === d.keep && raw === d.raw && t("form.clean")} ready={t("form.unsaved")}><Send busy={busy}>{busy ? t("common.processing") : t("common.save")}</Send></FormEnd>
      </Form>
      <div className="stack-tight an-clear">
        <div className="an-clear-row">
          <Field label={t("an.st.clear")}>
            {(id) => <select id={id} aria-describedby="an-clear-hint" value={site} onChange={(e) => setSite(e.target.value)}><option value="">{t("an.allSites")}</option>{d.sites.map((s) => <option key={s} value={s}>{s}</option>)}</select>}
          </Field>
          <button type="button" className="btn btn-danger" aria-describedby="an-clear-hint" disabled={d.rows === 0 && d.raw_bytes === 0} onClick={() => setAsk("clear")}><Trash2 size={16} aria-hidden="true" /> {t("an.st.clearBtn")}</button>
        </div>
        <p id="an-clear-hint" className="small muted">{d.rows === 0 && d.raw_bytes === 0 && `${t("an.st.nothing")} `}{t("an.st.clearHint")}</p>
      </div>
      {!admin && <p className="small muted">{t("an.st.admin")}</p>}
      {ask === "keep" && (
        <ConfirmDialog title={t("an.st.lessTitle")} body={<p>{t("an.st.lessBody", { keep: days(keep), raw: days(raw) })}</p>} word={t("an.st.word")} verb={t("an.st.lessVerb")} onClose={() => setAsk("")} onConfirm={async () => { await post("/api/traffic/storage", { keep, raw }); await onDone(t("an.st.saved")); }} />
      )}
      {ask === "clear" && (
        <ConfirmDialog
          title={site ? t("an.st.clearSite", { site }) : t("an.st.clearAll")}
          body={<p>{t("an.st.clearBody")}</p>}
          word={site || t("an.st.word")}
          verb={t("an.st.clearBtn")}
          onClose={() => setAsk("")}
          onConfirm={async () => { await post("/api/traffic/clear", site ? { site } : { all: true }); await onDone(t("an.st.cleared")); }}
        />
      )}
    </div>
  );
}
