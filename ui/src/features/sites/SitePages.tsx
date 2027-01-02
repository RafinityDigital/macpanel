import { useLayoutEffect, useRef, useState } from "react";
import { ExternalLink } from "lucide-react";
import { errText, get, post } from "../../api";
import { t as tt, useT } from "../../i18n";
import { Alert, Card, Chip, Field, FieldGroup, FormEnd, Modal, Send, State, useLoad, useReply } from "../../ui";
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
export function SitePages({ name, host, onDirty }: { name: string; host: string; onDirty?: (d: boolean) => void }) {
  const q = useLoad(() => get<Pages>(`/api/sites/${name}/pages`), [name]);
  const d = q.data;
  return (
    <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
      {d && (
        <>
          <Maintenance name={name} host={host} d={d} reload={q.reload} onDirty={onDirty} />
          <Own name={name} host={host} d={d} reload={q.reload} />
        </>
      )}
    </State>
  );
}

function Maintenance({ name, host, d, reload, onDirty }: { name: string; host: string; d: Pages; reload: () => void; onDirty?: (d: boolean) => void }) {
  const t = useT();
  const [text, setText] = useState(d.note);
  const [base, setBase] = useState(d.note);
  // The server has another text (just saved, or changed on another device): take it over, unless something else is being written here.
  if (d.note !== base) {
    setBase(d.note);
    if (text === base || text.trim() === d.note) setText(d.note);
  }
  const dirty = text.trim() !== d.note;
  useLayoutEffect(() => {
    onDirty?.(dirty);
    return () => onDirty?.(false);
  }, [dirty, onDirty]);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const said = useReply<"note">({ note: ["err.sites.page_note"] });
  const save = async (on: boolean, ok: string) => {
    setBusy(true);
    setNote(null);
    said.clear();
    try {
      await post(`/api/sites/${name}/maintenance`, { on, note: text });
      setNote({ tone: "ok", text: ok });
      reload();
    } catch (x) {
      if (!said.fail(x)) setNote({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title={t("sp.maint")} action={<Chip tone={d.maint ? "warn" : "mute"}>{t(d.maint ? "sp.on" : "sp.off")}</Chip>}>
      <div className="stack">
        <p className="small muted">{t("sp.maintHelp")}</p>
        {!d.public && <p className="small">{t("sp.notPublic")}</p>}
        <Field label={t("sp.note")} hint={t(d.html["503"] ? "sp.noteOwn" : "sp.noteHint", { n: d.note_max })} reply={said.at("note")}>
          {(id, dd, bad) => <textarea id={id} aria-describedby={dd} aria-invalid={bad} rows={3} maxLength={d.note_max} placeholder={t("sp.notePh")} value={text} disabled={busy} onChange={(e) => setText(e.target.value)} />}
        </Field>
        <div className="row">
          {d.maint ? (
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void save(false, t("sp.nowOff"))}>{busy ? t("common.processing") : t("sp.turnOff")}</button>
          ) : (
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void save(true, t("sp.nowOn"))}>{busy ? t("common.processing") : t("sp.turnOn")}</button>
          )}
          {dirty && <button type="button" className="btn" disabled={busy} onClick={() => void save(d.maint, t("sp.noteSaved"))}>{t("sp.saveNote")}</button>}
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
            <li key={c} className="list-row sp-row">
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
  const said = useReply<"html">({ html: ["err.sites.page_large", "err.sites.page_not_html"] });
  const [ask, setAsk] = useState<"" | "close" | "reset">("");
  const close = () => (text === html ? onClose() : setAsk("close"));
  const file = useRef<HTMLInputElement>(null);
  const large = new TextEncoder().encode(text.trim()).length > max;
  const send = async (value: string, ok: string) => {
    setBusy(true);
    said.clear();
    try {
      await post(`/api/sites/${name}/pages`, { code, html: value });
      onDone(ok);
    } catch (x) {
      said.fail(x);
      setBusy(false);
    }
  };
  return (
    <>
      <Modal wide title={t("sp.edit", { page: t(`sp.t${code}`) })} onClose={close}>
        <FieldGroup>
        <div className="stack">
          <Field label={t("sp.html")} hint={t("sp.htmlHint", { places: PLACES, n: Math.round(max / 1024) })} need={!text.trim()} err={large ? t("sp.large", { n: Math.round(max / 1024) }) : ""} reply={said.at("html")}>
            {(id, dd, bad) => <textarea id={id} aria-describedby={dd} aria-invalid={bad} className="mono" rows={14} spellCheck={false} placeholder="<!doctype html>" value={text} disabled={busy} onChange={(e) => setText(e.target.value)} />}
          </Field>
          <div className="row">
            <input ref={file} type="file" accept=".html,.htm,text/html" className="sr" tabIndex={-1} aria-hidden="true" onChange={async (e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (!f) return;
              if (f.size > max) said.say("html", t("sp.large", { n: Math.round(max / 1024) }));
              else { said.clear(); setText(await f.text()); }
            }} />
            <button type="button" className="btn" disabled={busy} onClick={() => file.current?.click()}>{t("sp.file")}</button>
          </div>
          {said.rest && <Alert>{said.rest}</Alert>}
          <FormEnd why={text === html && t("form.clean")} ready={t("form.unsaved")}>
            {html && <button type="button" className="btn btn-danger" disabled={busy} onClick={() => setAsk("reset")}>{t("sp.reset")}</button>}
            <button type="button" className="btn" disabled={busy} onClick={close}>{t("common.cancel")}</button>
            <Send type="button" busy={busy} onClick={() => void send(text, t("sp.isMine", { code }))}>{busy ? t("dev.php.saving") : t("common.save")}</Send>
          </FormEnd>
        </div>
        </FieldGroup>
      </Modal>
      {ask && (
        <Modal title={ask === "close" ? t("dev.sd.unsaved") : t("sp.resetTitle", { code })} onClose={() => setAsk("")}>
          <div className="stack">
            <p>{t(ask === "close" ? "sp.unsaved" : "sp.resetBody")}</p>
            <div className="row-end">
              <button type="button" className="btn" data-autofocus onClick={() => setAsk("")}>{t(ask === "close" ? "dev.sd.stay" : "common.cancel")}</button>
              {ask === "close" ? (
                <button type="button" className="btn btn-danger" onClick={onClose}>{t("dev.sd.discard")}</button>
              ) : (
                <button type="button" className="btn btn-danger" onClick={() => { setAsk(""); void send("", t("sp.isBuiltin", { code })); }}>{t("sp.reset")}</button>
              )}
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}
