import { useState } from "react";
import { BellRing } from "lucide-react";
import { errText, get, post } from "../../api";
import { Alert, Card, Chip, ConfirmDialog, Field, Form, FormEnd, Send, State, useLoad, useReply } from "../../ui";
import { LOCALES, currentLang, useT } from "../../i18n";
import { errMsg } from "../../serverText";
import { ActionNote } from "../ui/ActionNote";
import { useNoteExpire } from "../ui/useExpire";
import { focusIn } from "../ui/useStep";
import { genTopic, lastText, serverError, topicError, type NotifyCfg } from "./model";

// BellRing icon: this card is about messages to the phone, so a bell matches the content.
// The topic is a secret: it is sent to the server once and never read back; all that shows is "Already set".

type Note = { tone: "ok" | "bad" | "warn"; text: string } | null;

export default function NotifyCard() {
  const t = useT();
  const q = useLoad(() => get<NotifyCfg>("/api/notify"));
  const c = q.data;
  const [server, setServer] = useState<string | null>(null);
  const [topic, setTopic] = useState("");
  const [min, setMin] = useState<"bad" | "warn" | null>(null);
  const [lang, setMsgLang] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const [shown, setShown] = useState("");
  const [clearing, setClearing] = useState(false);
  const adminOnly = !!q.error && /admin/i.test(q.error);

  const srv = server ?? c?.server ?? "";
  const lvl = min ?? c?.min ?? "bad";
  const msgLang = lang ?? (c?.lang || currentLang());
  const said = useReply<"server" | "topic">({
    server: ["err.overview.server_address_start_https", "err.overview.server_address_not_internal", "err.overview.server_address_not_contain", "err.overview.server_address_not_contain_query", "err.overview.server_address_not_internal_name", "err.overview.invalid_server_address"],
    topic: ["err.overview.topic_1664_characters_letters"],
  });
  const dirty = server !== null || topic !== "" || min !== null || lang !== null;

  const save = async (extra: Record<string, unknown>, done: string) => {
    setBusy(true);
    setNote(null);
    said.clear();
    try {
      await post<NotifyCfg>("/api/notify", extra);
      if (typeof extra.topic === "string") setShown(extra.topic);
      // Only the fields that were sent are cleared: turning it on or off does not discard what is being typed.
      if ("server" in extra) setServer(null);
      if ("topic" in extra) setTopic("");
      if ("min" in extra) setMin(null);
      if ("lang" in extra) setMsgLang(null);
      await q.reload();
      setNote({ tone: "ok", text: done });
    } catch (e) {
      if (!said.fail(e)) setNote({ tone: "bad", text: errText(e) });
    } finally {
      setBusy(false);
    }
  };

  const onSave = () => {
    const body: Record<string, unknown> = {};
    if (server !== null) body.server = srv.trim();
    if (topic !== "") body.topic = topic;
    if (min !== null) body.min = min;
    // The first setup saves the offered language, even when the choice was not touched.
    if (lang !== null || c?.lang === "") body.lang = msgLang;
    save(body, topic !== "" ? t("settings.notify.savedTopic") : t("settings.notify.saved"));
  };

  const test = async () => {
    setBusy(true);
    setNote(null);
    try {
      const r = await post<{ ok: boolean; error?: string }>("/api/notify/test", {});
      setNote(r.ok ? { tone: "ok", text: t("settings.notify.testOk") } : { tone: "bad", text: t("settings.notify.testFail", { reason: r.error ? errMsg(r.error) : t("settings.notify.unknown") }) });
      await q.reload();
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    } finally {
      setBusy(false);
    }
  };

  if (adminOnly)
    return (
      <Card title={<><BellRing size={18} className="icon" aria-hidden="true" /> {t("settings.notify.title")}</>}>
        <p className="small muted">{t("settings.notify.adminOnly")}</p>
      </Card>
    );

  return (
    <Card title={<><BellRing size={18} className="icon" aria-hidden="true" /> {t("settings.notify.title")}</>}>
      <State loading={q.loading && !c} error={q.error} stale={!!c} onRetry={q.reload}>
        {c && (
          <div className="stack">
            <ActionNote note={note} />
            {shown && (
              <div ref={focusIn} tabIndex={-1} className="stack">
                <Alert tone="warn">{t("settings.notify.yourTopic", { topic: shown })}{!c.enabled && ` ${t("settings.notify.thenEnable")}`}</Alert>
                <div className="row">
                  <button type="button" className="btn btn-sm" onClick={() => navigator.clipboard.writeText(shown).then(() => setNote({ tone: "ok", text: t("settings.notify.topicCopied") }), () => setNote({ tone: "bad", text: t("settings.copyFail") }))}>
                    {t("settings.notify.copyTopic")}
                  </button>
                  <button type="button" className="btn btn-sm btn-ghost" onClick={() => setShown("")}>
                    {t("settings.notify.copiedIt")}
                  </button>
                </div>
              </div>
            )}
            <p>
              <Chip tone={c.enabled ? "ok" : "mute"}>{c.enabled ? t("settings.enabled") : t("settings.disabled")}</Chip> <span className="small muted">{lastText(c.last, Math.floor(Date.now() / 1000))}</span>
            </p>
            <p className="small muted">
              {t("settings.notify.help")}
            </p>
            <Form className="stack" onSubmit={onSave}>
              <Field label={t("settings.notify.server")} hint={t("settings.notify.serverHint")} need={!srv.trim()} err={server !== null && srv.trim() ? serverError(srv) : ""} late reply={said.at("server")}>
                {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} value={srv} onChange={(e) => setServer(e.target.value)} placeholder={c.default_server} autoComplete="off" spellCheck={false} />}
              </Field>
              <Field label={t("settings.notify.topic")} hint={c.topic_set ? t("settings.notify.topicSetHint") : t("settings.notify.topicHint")} err={topic ? topicError(topic) : ""} room={t("settings.notify.topicErr")} late={/^[A-Za-z0-9_-]{0,15}$/.test(topic)} reply={said.at("topic")}>
                {(id, dd, bad) => <input id={id} className="mono" aria-describedby={dd} aria-invalid={bad} value={topic} onChange={(e) => setTopic(e.target.value)} placeholder={c.topic_set ? t("settings.notify.topicUnchanged") : t("settings.notify.topicFill")} autoComplete="off" spellCheck={false} />}
              </Field>
              <div className="row-end">
                <button type="button" className="btn btn-sm" onClick={() => setTopic(genTopic())}>
                  {t("settings.notify.genTopic")}
                </button>
              </div>
              <Field label={t("settings.notify.level")} hint={t("settings.notify.levelHint")}>
                {(id, dd) => (
                  <select id={id} aria-describedby={dd} value={lvl} onChange={(e) => setMin(e.target.value as "bad" | "warn")}>
                    <option value="bad">{t("settings.notify.levelBad")}</option>
                    <option value="warn">{t("settings.notify.levelWarn")}</option>
                  </select>
                )}
              </Field>
              {c.lang !== undefined && (
                <Field label={t("settings.notify.lang")} hint={t("settings.notify.langHint")}>
                  {(id, dd) => (
                    <select id={id} aria-describedby={dd} value={msgLang} onChange={(e) => setMsgLang(e.target.value)}>
                      {Object.entries(LOCALES).map(([code, l]) => <option key={code} value={code}>{l.native}</option>)}
                    </select>
                  )}
                </Field>
              )}
              <FormEnd why={!dirty && t("form.clean")} ready={t("form.unsaved")}>
                <Send busy={busy}>{busy ? t("settings.saving") : t("common.save")}</Send>
              </FormEnd>
            </Form>
            <div className="row-end">
              {c.topic_set && (
                <>
                  <button type="button" className="btn" disabled={busy} onClick={() => save({ enabled: !c.enabled }, c.enabled ? t("settings.notify.disabledDone") : t("settings.notify.enabledDone"))}>
                    {c.enabled ? t("settings.notify.disable") : t("settings.notify.enable")}
                  </button>
                  <button type="button" className="btn" disabled={busy} onClick={test}>
                    {t("settings.notify.sendTest")}
                  </button>
                  <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => setClearing(true)}>
                    {t("settings.notify.clear")}
                  </button>
                </>
              )}
            </div>
          </div>
        )}
      </State>
      {clearing && (
        <ConfirmDialog
          title={t("settings.notify.clearTitle")}
          body={t("settings.notify.clearBody")}
          word={t("settings.notify.clearWord")}
          verb={t("settings.notify.clear")}
          onConfirm={async () => {
            await post("/api/notify", { clear_topic: true });
            setClearing(false);
            setNote({ tone: "ok", text: t("settings.notify.clearDone") });
            await q.reload();
          }}
          onClose={() => setClearing(false)}
        />
      )}
    </Card>
  );
}
