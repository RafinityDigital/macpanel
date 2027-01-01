import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { errText, fmtTime, get, post } from "../../api";
import { useT } from "../../i18n";
import { jobLabel, serverNow, trackJob } from "../../jobs";
import { fmtAgo } from "../../lib";
import { errMsg } from "../../serverText";
import { Alert, Card, Chip, Modal, State, usePoll } from "../../ui";
import { count } from "../analytics/model";
import { jobFail } from "../manage/text";
import { ActionNote } from "../ui/ActionNote";
import { useNoteExpire } from "../ui/useExpire";
import { SOURCES, sourceName, type Lists, type ListSource } from "./lists";

/** Addresses that others know as bad are refused before they try anything. A download takes a while, so every change runs as a job. */
export function ListsCard() {
  const t = useT();
  const q = usePoll(() => get<Lists>("/api/waf/lists"), 60000);
  const d = q.data;
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const [asking, setAsking] = useState<"on" | "off" | null>(null);
  const run = async (path: "/api/waf/lists" | "/api/waf/lists/update", body: object, action: string, ok: string) => {
    setAsking(null);
    setBusy(true);
    setNote(null);
    const end = async (n: typeof note) => {
      await q.reload();
      setNote(n);
      setBusy(false);
    };
    try {
      const { job } = await post<{ job: number }>(path, body);
      trackJob(job, jobLabel(action), (j) => void end(j.status === "ok" ? { tone: "ok", text: ok } : { tone: "bad", text: jobFail(j.output, t("lists.fail")) }));
    } catch (e) {
      await end({ tone: "bad", text: errText(e) });
    }
  };
  const used = d?.sources.filter((s) => s.used).map((s) => s.id) ?? [];
  const flip = (s: ListSource) => {
    const sources = s.used ? used.filter((x) => x !== s.id) : [...used, s.id];
    void run("/api/waf/lists", { sources }, `waf_lists sources ${sources.join(",")}`, t(s.used ? "lists.done.leave" : "lists.done.use", { name: sourceName(s.id) }));
  };
  return (
    <Card
      title={<span id="waf-lists">{t("lists.title")}</span>}
      action={d && (
        <button type="button" role="switch" aria-checked={d.on} aria-labelledby="waf-lists" aria-describedby="waf-lists-d" disabled={busy} className={`switch ${d.on ? "on" : ""}`} onClick={() => setAsking(d.on ? "off" : "on")}>
          <span className="switch-knob" />
        </button>
      )}
    >
      <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
        {d && (
          <>
            <p id="waf-lists-d" className="small muted">{t(d.on ? "lists.on" : "lists.off")}</p>
            {busy && <p className="small muted" role="status">{t("lists.busy")}</p>}
            <ActionNote note={note} />
            {d.on && d.sources.map((s) => <Source key={s.id} s={s} last={s.used && used.length === 1} busy={busy} onFlip={() => flip(s)} />)}
            {d.on && (
              <div className="row sp-row part">
                <p className="small muted">{d.next > serverNow() ? t("lists.next", { time: fmtTime(d.next) }) : t("lists.daily")}</p>
                <button type="button" className="btn" disabled={busy} onClick={() => void run("/api/waf/lists/update", {}, "waf_lists_update", t("lists.done.update"))}><RefreshCw size={16} aria-hidden="true" /> {t("lists.update")}</button>
              </div>
            )}
          </>
        )}
      </State>
      {asking === "on" && d && <OnAsk sources={d.sources} onGo={(sources) => void run("/api/waf/lists", { on: true, sources }, `waf_lists on ${sources.join(",")}`, t("lists.done.on"))} onClose={() => setAsking(null)} />}
      {asking === "off" && (
        <Modal title={t("lists.stop.t")} onClose={() => setAsking(null)}>
          <div className="stack">
            <p>{t("lists.stop.d")}</p>
            <div className="row-end">
              <button data-read type="button" className="btn" data-autofocus onClick={() => setAsking(null)}>{t("common.cancel")}</button>
              <button type="button" className="btn btn-danger" onClick={() => void run("/api/waf/lists", { on: false }, "waf_lists off", t("lists.done.off"))}>{t("guard.auto.turnOff")}</button>
            </div>
          </div>
        </Modal>
      )}
    </Card>
  );
}

const Terms = ({ id, children }: { id: string; children: string }) => <a href={SOURCES[id].href} target="_blank" rel="noopener noreferrer">{children}</a>;

/** A source in use says how it is doing; one that is not says what it has. */
function Source({ s, last, busy, onFlip }: { s: ListSource; /** the only one in use */ last: boolean; busy: boolean; onFlip: () => void }) {
  const t = useT();
  if (!Object.hasOwn(SOURCES, s.id)) return null; // of a newer server
  const old = s.used && (s.dropped || s.stale);
  return (
    <div className="stack part">
      <div className="set-row">
        <div>
          <h3 className="h3 row"><span id={`list-${s.id}`}>{sourceName(s.id)}</span>{old && <Chip tone={s.dropped ? "bad" : "warn"}>{t(s.dropped ? "lists.chip.dropped" : "lists.chip.stale")}</Chip>}</h3>
          <p id={`list-${s.id}-d`} className="small">{!s.used ? t(SOURCES[s.id].desc) : s.fetched ? t("lists.have", { n: count(s.count), ago: fmtAgo(serverNow() - s.fetched) }) : t("lists.never")}</p>
          <p className="small muted">{s.used ? s.credit : t("lists.agree.one")} <Terms id={s.id}>{t("lists.terms")}</Terms></p>
          {last && <p className="small muted">{t("lists.last")}</p>}
        </div>
        <button type="button" role="switch" aria-checked={s.used} aria-labelledby={`list-${s.id}`} aria-describedby={`list-${s.id}-d`} disabled={busy || last} className={`switch ${s.used ? "on" : ""}`} onClick={onFlip}>
          <span className="switch-knob" />
        </button>
      </div>
      {old && <Alert tone="warn">{t(s.dropped ? "lists.dropped" : "lists.stale")}</Alert>}
      {s.used && s.error && <p className="small wrap-any">{t("lists.error", { time: fmtTime(s.tried), why: errMsg(s.error) })}</p>}
    </div>
  );
}

/** Which sources, what each of them has and can get wrong, and that using one means agreeing to its terms. */
function OnAsk({ sources, onGo, onClose }: { sources: ListSource[]; onGo: (ids: string[]) => void; onClose: () => void }) {
  const t = useT();
  const all = sources.filter((s) => Object.hasOwn(SOURCES, s.id));
  const before = all.filter((s) => s.used).map((s) => s.id); // what was chosen the last time
  const [pick, setPick] = useState(before.length > 0 ? before : ["spamhaus"]);
  return (
    <Modal title={t("lists.ask.t")} onClose={onClose}>
      <div className="stack">
        <fieldset className="waf-what">
          <legend className="small muted">{t("lists.pick")}</legend>
          <div className="stack list-pick">
            {all.map((s) => (
              <label key={s.id} className="check">
                <input type="checkbox" checked={pick.includes(s.id)} onChange={(e) => setPick(e.target.checked ? [...pick, s.id] : pick.filter((x) => x !== s.id))} />
                <span className="wrap-any">{sourceName(s.id)}<span className="small muted block">{t(SOURCES[s.id].desc)}</span></span>
              </label>
            ))}
          </div>
        </fieldset>
        <p className="small muted">{t("lists.agree")}</p>
        <p className="small">{t("lists.terms")}: {all.map((s, i) => <span key={s.id}>{i > 0 && ", "}<Terms id={s.id}>{sourceName(s.id)}</Terms></span>)}</p>
        <div className="row-end">
          <button data-read type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-primary" data-autofocus disabled={pick.length === 0} onClick={() => onGo(all.map((s) => s.id).filter((x) => pick.includes(x)))}>{t("guard.chk.turnOn")}</button>
        </div>
      </div>
    </Modal>
  );
}
