import { useRef, useState } from "react";
import { ExternalLink } from "lucide-react";
import { errText, get, post } from "../../api";
import { t as tt, useT } from "../../i18n";
import { Alert, Card, Chip, Field, Modal, State, useLoad } from "../../ui";
import { useNoteExpire } from "../ui/useExpire";

// Icon: ExternalLink = the page opens in a new tab.

interface Pages { maint: boolean; note: string; html: Record<string, string>; public: boolean; max: number; note_max: number }
type Note = { tone: "ok" | "bad"; text: string } | null;
type Code = "403" | "404" | "502" | "503";

const CODES: readonly Code[] = ["404", "403", "502", "503"];
const WHEN: Record<Code, () => string> = { "404": () => tt("sp.w404"), "403": () => tt("sp.w403"), "502": () => tt("sp.w502"), "503": () => tt("sp.w503") };
const PLACES = "{site}, {code}, {request}";

/** nginx shows the page the way a visitor gets it, only to devices of the owner (PEEK in cli/labcli/pages.py). */
function Look({ host, page, what }: { host: string; page: Code | "maint"; what: string }) {
  const t = useT();
  return (
    <a className="btn btn-sm" href={`https://${host}/.macpanel-page/${page}`} target="_blank" rel="noopener noreferrer">
      <ExternalLink size={16} aria-hidden="true" /> {t("sp.look")}<span className="sr"> {what} {t("dev.sd.newTab")}</span>
    </a>
  );
}

/** What visitors see when the site itself does not answer: maintenance mode, and pages of one's own for the errors of nginx. */
export function SitePages({ name, host }: { name: string; host: string }) {
  const q = useLoad(() => get<Pages>(`/api/sites/${name}/pages`), [name]);
  const d = q.data;
  return (
    <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
      {d && (
        <>
          <Maintenance key={d.note} name={name} host={host} d={d} reload={q.reload} />
          <Own name={name} host={host} d={d} reload={q.reload} />
        </>
      )}
    </State>
  );
}

function Maintenance({ name, host, d, reload }: { name: string; host: string; d: Pages; reload: () => void }) {
  const t = useT();
  const [text, setText] = useState(d.note);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const save = async (on: boolean, ok: string) => {
    setBusy(true);
    setNote(null);
    try {
      await post(`/api/sites/${name}/maintenance`, { on, note: text });
      setNote({ tone: "ok", text: ok });
      reload();
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title={t("sp.maint")} action={<Chip tone={d.maint ? "warn" : "mute"}>{t(d.maint ? "sp.on" : "sp.off")}</Chip>}>
      <div className="stack">
        <p className="small muted">{t("sp.maintHelp")}</p>
        {!d.public && <p className="small">{t("sp.notPublic")}</p>}
        <Field label={t("sp.note")} hint={t(d.html["503"] ? "sp.noteOwn" : "sp.noteHint", { n: d.note_max })}>
          {(id, dd) => <textarea id={id} aria-describedby={dd} rows={3} maxLength={d.note_max} placeholder={t("sp.notePh")} value={text} disabled={busy} onChange={(e) => setText(e.target.value)} />}
        </Field>
        <div className="row">
          {d.maint ? (
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void save(false, t("sp.nowOff"))}>{busy ? t("common.processing") : t("sp.turnOff")}</button>
          ) : (
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void save(true, t("sp.nowOn"))}>{busy ? t("common.processing") : t("sp.turnOn")}</button>
          )}
          {text.trim() !== d.note && <button type="button" className="btn" disabled={busy} onClick={() => void save(d.maint, t("sp.noteSaved"))}>{t("sp.saveNote")}</button>}
          <Look host={host} page="maint" what={t("sp.maint")} />
        </div>
        {note && <Alert tone={note.tone}>{note.text}</Alert>}
      </div>
    </Card>
  );
}

function Own({ name, host, d, reload }: { name: string; host: string; d: Pages; reload: () => void }) {
  const t = useT();
  const [open, setOpen] = useState<Code | null>(null);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  return (
    <Card title={t("sp.own")}>
      <div className="stack">
        <p className="small muted">{t("sp.ownHelp")}</p>
        {note && <Alert tone={note.tone}>{note.text}</Alert>}
        <ul className="list">
          {CODES.map((c) => (
            <li key={c} className="list-row waf-hit">
              <span className="stack-tight">
                <span className="row"><b>{t(`sp.t${c}`)}</b><Chip tone={d.html[c] ? "ok" : "mute"}>{t(d.html[c] ? "sp.mine" : "sp.builtin")}</Chip></span>
                <span className="small muted">{WHEN[c]()}</span>
              </span>
              <span className="row">
                <Look host={host} page={c} what={c} />
                <button type="button" className="btn btn-sm" onClick={() => setOpen(c)}>{t("sp.replace")}<span className="sr"> {c}</span></button>
              </span>
            </li>
          ))}
        </ul>
      </div>
      {open && <Editor name={name} code={open} html={d.html[open] ?? ""} max={d.max} onClose={() => setOpen(null)} onDone={(text) => { setOpen(null); setNote({ tone: "ok", text }); reload(); }} />}
    </Card>
  );
}

function Editor({ name, code, html, max, onClose, onDone }: { name: string; code: Code; html: string; max: number; onClose: () => void; onDone: (text: string) => void }) {
  const t = useT();
  const [text, setText] = useState(html);
  const [busy, setBusy] = useState(false);
  const [bad, setBad] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const large = new TextEncoder().encode(text.trim()).length > max;
  const send = async (value: string, ok: string) => {
    setBusy(true);
    setBad("");
    try {
      await post(`/api/sites/${name}/pages`, { code, html: value });
      onDone(ok);
    } catch (x) {
      setBad(errText(x));
      setBusy(false);
    }
  };
  return (
    <Modal wide title={t("sp.edit", { page: t(`sp.t${code}`) })} onClose={onClose}>
      <div className="stack">
        <Field label={t("sp.html")} hint={t("sp.htmlHint", { places: PLACES, n: Math.round(max / 1024) })}>
          {(id, dd) => <textarea id={id} aria-describedby={dd} className="mono" rows={14} spellCheck={false} placeholder="<!doctype html>" value={text} disabled={busy} onChange={(e) => setText(e.target.value)} />}
        </Field>
        <div className="row">
          <input ref={file} type="file" accept=".html,.htm,text/html" className="sr" tabIndex={-1} aria-hidden="true" onChange={async (e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            if (f.size > max) setBad(t("sp.large", { n: Math.round(max / 1024) }));
            else { setBad(""); setText(await f.text()); }
          }} />
          <button type="button" className="btn" disabled={busy} onClick={() => file.current?.click()}>{t("sp.file")}</button>
        </div>
        {large && <Alert tone="warn">{t("sp.large", { n: Math.round(max / 1024) })}</Alert>}
        {bad && <Alert tone="bad">{bad}</Alert>}
        <div className="row-end">
          {html && <button type="button" className="btn btn-danger" disabled={busy} onClick={() => void send("", t("sp.isBuiltin", { code }))}>{t("sp.reset")}</button>}
          <button type="button" className="btn" disabled={busy} onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-primary" disabled={busy || large || !text.trim() || text === html} onClick={() => void send(text, t("sp.isMine", { code }))}>{busy ? t("dev.php.saving") : t("common.save")}</button>
        </div>
      </div>
    </Modal>
  );
}
