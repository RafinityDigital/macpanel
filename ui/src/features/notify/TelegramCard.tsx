import { useState } from "react";
import { Send as Plane } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { errMsg } from "../../serverText";
import { Alert, Card, Chip, ConfirmDialog, Field, Form, FormEnd, Send, unless, useLoad, useReply } from "../../ui";
import { ActionNote } from "../ui/ActionNote";
import { useNoteExpire } from "../ui/useExpire";
import { chatType, lastText, TG_TOKEN_RE, type NotifyCfg, type TelegramCfg, type TelegramChat } from "./model";

// Send icon: the paper plane that Telegram itself uses. The token goes to the server once and is never read back.

type Note = { tone: "ok" | "bad"; text: string } | null;

export default function TelegramCard() {
  const t = useT();
  const q = useLoad(() => get<NotifyCfg>("/api/notify"));
  const c = q.data?.telegram;
  const [token, setToken] = useState("");
  const [chats, setChats] = useState<TelegramChat[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const [clearing, setClearing] = useState(false);
  const said = useReply<"token">({ token: ["err.overview.telegram_token_invalid", "err.overview.telegram_refused_token"] });
  if (!c) return null; // loading, not an admin, or an old server: the card above says so

  const run = async (f: () => Promise<Note>) => {
    setBusy(true);
    setNote(null);
    said.clear();
    try {
      const n = await f();
      await q.reload();
      setNote(n);
      return true;
    } catch (e) {
      if (!said.fail(e)) setNote({ tone: "bad", text: errText(e) });
      return false;
    } finally {
      setBusy(false);
    }
  };
  const save = (body: object, done: string) => run(async () => {
    await post<TelegramCfg>("/api/notify/telegram", body);
    return { tone: "ok", text: t(done) };
  });
  const find = () => run(async () => {
    setChats((await post<{ chats: TelegramChat[] }>("/api/notify/telegram/chats", {})).chats);
    return null;
  });
  const test = () => run(async () => {
    const r = await post<{ ok: boolean; error?: string }>("/api/notify/telegram/test", {});
    return r.ok ? { tone: "ok", text: t("settings.tg.testOk") } : { tone: "bad", text: t("settings.notify.testFail", { reason: r.error ? errMsg(r.error) : t("settings.notify.unknown") }) };
  });

  return (
    <Card title={<><Plane size={18} className="icon" aria-hidden="true" /> {t("settings.tg.title")}</>}>
      <div className="stack">
        <ActionNote note={note} />
        <p>
          <Chip tone={c.enabled ? "ok" : "mute"}>{t(c.enabled ? "settings.enabled" : "settings.disabled")}</Chip>{" "}
          <span className="small muted">{c.chat && `${t("settings.tg.chosen", { name: c.chat_name || c.chat })}. `}{lastText(c.last, Math.floor(Date.now() / 1000))}</span>
        </p>
        <p className="small muted">{t("settings.tg.help")}</p>
        <Form className="stack" onSubmit={async () => { if (await save({ token: token.trim() }, "settings.tg.tokenSaved")) { setToken(""); setChats(null); } }}>
          {!c.token_set && <p>{t("settings.tg.step1")}</p>}
          <Field label={t("settings.tg.token")} hint={c.token_set ? t("settings.tg.tokenSet", { bot: c.bot }) : t("settings.tg.tokenHint")} need={c.token_set ? undefined : !token} err={unless(token, TG_TOKEN_RE.test(token.trim()), t("settings.tg.tokenErr"))} room={t("settings.tg.tokenErr")} late reply={said.at("token")}>
            {(id, dd, bad) => <input id={id} type="password" className="mono" aria-describedby={dd} aria-invalid={bad} value={token} onChange={(e) => setToken(e.target.value)} placeholder="123456789:AA..." autoComplete="off" spellCheck={false} />}
          </Field>
          <FormEnd why={!token && t("form.clean")}>
            <Send busy={busy}>{t("settings.tg.saveToken")}</Send>
          </FormEnd>
        </Form>
        {c.token_set && (
          <>
            <p>{t("settings.tg.step2", { bot: c.bot })}</p>
            <div className="row-end">
              <button type="button" className="btn" disabled={busy} onClick={() => void find()}>{t("settings.tg.find")}</button>
            </div>
            {chats?.length === 0 && <Alert tone="warn">{t("settings.tg.none")}</Alert>}
            {!!chats?.length && (
              <ul className="tg-chats">
                {chats.map((x) => (
                  <li key={x.id}>
                    <span className="wrap-any"><b>{x.name || x.id}</b> <span className="small muted">{chatType(x.type)}</span></span>
                    <button type="button" className="btn btn-sm" disabled={busy || x.id === c.chat} onClick={() => void save({ chat: x.id, chat_name: x.name }, "settings.tg.chatSaved")}>
                      {t("settings.tg.choose")}<span className="sr"> {x.name}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <div className="row-end">
              {c.chat && (
                <>
                  <button type="button" className="btn" disabled={busy} onClick={() => void save({ enabled: !c.enabled }, c.enabled ? "settings.tg.off" : "settings.tg.on")}>{t(c.enabled ? "settings.notify.disable" : "settings.notify.enable")}</button>
                  <button type="button" className="btn" disabled={busy} onClick={() => void test()}>{t("settings.notify.sendTest")}</button>
                </>
              )}
              <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => setClearing(true)}>{t("settings.tg.clear")}</button>
            </div>
          </>
        )}
      </div>
      {clearing && (
        <ConfirmDialog
          title={t("settings.tg.clearTitle")}
          body={t("settings.tg.clearBody")}
          word={t("settings.notify.clearWord")}
          verb={t("settings.tg.clear")}
          onConfirm={async () => {
            await post("/api/notify/telegram", { clear: true });
            setClearing(false);
            setChats(null);
            setNote({ tone: "ok", text: t("settings.tg.cleared") });
            await q.reload();
          }}
          onClose={() => setClearing(false)}
        />
      )}
    </Card>
  );
}
