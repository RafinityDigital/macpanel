import { useState } from "react";
import { Plus } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Chip, EmptyState, State, usePoll } from "../../ui";
import { count } from "../analytics/model";
import { ActionNote } from "../ui/ActionNote";
import { useNoteExpire } from "../ui/useExpire";
import { useLanding } from "../ui/useLanding";
import { FreeDialog, TimeDialog } from "./AttackDialogs";
import { ATTACK_PART, endText, heldText, type Attack, type Time } from "./attack";

const ID = "sedang-diserang";

/** For a site that is flooded: whether visitors are checked first, until when, and where they are not. Only there while the site is on the internet, or when something
 *  was filled in before. */
export function AttackCard({ name, open }: { name: string; /** the site is on the internet now */ open: boolean }) {
  const t = useT();
  const q = usePoll(() => get<Attack>(`/api/sites/${name}/attack`), 15000, [name, open]);
  const d = q.data;
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string; gone?: boolean } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const [asking, setAsking] = useState(false);
  const [adding, setAdding] = useState(false);
  const [linked] = useState(() => location.hash.endsWith(`/${ATTACK_PART}`));
  useLanding(ID, linked && !!d);
  const send = async (path: "" | "/free", body: object, ok: string, onFail?: (why: string) => void) => {
    setBusy(true);
    setNote(null);
    try {
      await post(`/api/sites/${name}/attack${path}`, body);
      await q.reload();
      setNote({ tone: "ok", text: ok, gone: true });
      return true;
    } catch (e) {
      await q.reload();
      if (onFail) onFail(errText(e));
      else setNote({ tone: "bad", text: errText(e) });
      return false;
    } finally {
      setBusy(false);
    }
  };
  const turnOn = (time: Time, more: boolean) => {
    setAsking(false);
    void send("", { on: true, for: time }, t(more ? "attack.done.more" : "attack.done.on"));
  };
  if (d ? !d.public && d.free.length === 0 : !open) return null;
  const old = d?.why === "missing"; // a program of an older version, which no restart can help
  return (
    <div id={ID} className="swap-anchor">
      <Card title={t("attack.title")} action={d?.public && <Chip tone={d.on ? "warn" : "mute"}>{t(d.on ? "attack.chip.on" : "attack.chip.off")}</Chip>}>
        <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
          {d && (
            <>
              {d.on && d.down > 0 ? <Alert tone="warn">{t(old ? "attack.down.missing" : "attack.down")} <a href={old ? "#/pembaruan" : "#/waf"}>{t(old ? "nav.updates" : "guard.pub.waf")}</a></Alert>
                : d.on && !d.page ? <Alert tone="warn">{t("attack.nopage")}</Alert>
                : <p className="small muted">{t(!d.public ? "attack.shut" : d.on ? "attack.now" : "attack.off")}</p>}
              {d.on && (
                <dl className="kv pub-kv">
                  <div><dt>{t("attack.row.end")}</dt><dd>{endText(d)}</dd></div>
                  {(d.page || d.down > 0) && <div><dt>{t("attack.row.passed")}</dt><dd>{d.passed === null ? t("attack.unread") : t("attack.passed", { n: count(d.passed) })}</dd></div>}
                  {(d.page || d.down > 0) && <div><dt>{t("attack.row.held")}</dt><dd>{heldText(d.held)}</dd></div>}
                </dl>
              )}
              <ActionNote note={note} focus={!!note?.gone} />
              {d.public && !d.on && <div className="row"><button type="button" className="btn btn-primary" disabled={busy} onClick={() => setAsking(true)}>{busy ? t("common.processing") : t("guard.chk.turnOn")}</button></div>}
              {d.on && (
                <div className="row">
                  <button type="button" className="btn" disabled={busy} onClick={() => setAsking(true)}>{t(d.until ? "attack.extend" : "attack.limit")}</button>
                  <button type="button" className="btn btn-danger" disabled={busy} onClick={() => void send("", { on: false }, t("attack.done.off"))}>{busy ? t("common.processing") : t("guard.auto.turnOff")}</button>
                </div>
              )}
              <Free list={d.free} busy={busy} onAdd={() => setAdding(true)} onRemove={(page) => void send("/free", { pages: d.free.filter((x) => x !== page) }, t("attack.free.removed", { page }))} />
            </>
          )}
        </State>
        {asking && d && <TimeDialog name={name} on={d.on} free={d.free} onGo={(time) => turnOn(time, d.on)} onClose={() => setAsking(false)} />}
        {adding && d && <FreeDialog have={d.free} onAdd={(page, onFail) => send("/free", { pages: [...d.free, page] }, t("attack.free.added", { page }), onFail)} onClose={() => setAdding(false)} />}
      </Card>
    </div>
  );
}

/** Where nobody sees the check page. It can be filled in before the mode is on, so that nothing breaks once it is. */
function Free({ list, busy, onAdd, onRemove }: { list: string[]; busy: boolean; onAdd: () => void; onRemove: (page: string) => void }) {
  const t = useT();
  return (
    <div className="stack part">
      <div className="row sp-row">
        <div className="stack-tight">
          <h3 className="h3">{t("attack.free")}</h3>
          <p className="small muted">{t("attack.free.d")}</p>
        </div>
        {list.length > 0 && <button type="button" className="btn" disabled={busy} onClick={onAdd}><Plus size={18} aria-hidden="true" />{t("attack.free.add")}</button>}
      </div>
      {list.length === 0 ? <EmptyState kind="start" compact title={t("attack.free.empty")} action={{ label: t("attack.free.add"), icon: Plus, onClick: onAdd, disabled: busy, primary: false }} /> : (
        <ul className="list">
          {list.map((page) => (
            <li key={page} className="list-row">
              <span className="small mono wrap-any">{page}</span>
              <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onRemove(page)}>{t("attack.free.remove")}<span className="sr"> {page}</span></button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
