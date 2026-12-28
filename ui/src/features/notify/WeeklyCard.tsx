import { useState } from "react";
import { CalendarDays } from "lucide-react";
import { errText, fmtTime, get, post } from "../../api";
import { useT } from "../../i18n";
import { errMsg } from "../../serverText";
import { Card, Field, State, useLoad } from "../../ui";
import { ActionNote } from "../ui/ActionNote";
import { useNoteExpire } from "../ui/useExpire";

// Icon: CalendarDays = once a week, on a day of your choice.

export interface Weekly { on: boolean; day: number; hour: number; sent: number; channel: boolean; title?: string; body?: string }
const DAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];
type Note = { tone: "ok" | "bad"; text: string } | null;

/** One message a week that says how things stand, through the channels of the two cards above it. */
export default function WeeklyCard() {
  const t = useT();
  const q = useLoad(() => get<Weekly>("/api/notify/weekly"));
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const [shown, setShown] = useState<{ title: string; body: string } | null>(null);
  const w = q.data;
  const run = async (f: () => Promise<Note>) => {
    setBusy(true);
    setNote(null);
    try {
      setNote(await f());
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    } finally {
      await q.reload(); // a change sends all three settings, so the next one waits until the stored ones are known
      setBusy(false);
    }
  };
  const save = (change: Partial<Weekly>) => {
    if (!w) return;
    const n = { ...w, ...change };
    void run(async () => {
      await post("/api/notify/weekly", { on: n.on, day: n.day, hour: n.hour });
      return { tone: "ok", text: t(change.on === undefined ? "settings.notify.saved" : n.on ? "settings.week.on" : "settings.week.off") };
    });
  };
  const send = () => run(async () => {
    const r = await post<{ ok: boolean; error?: string }>("/api/notify/weekly/send", {});
    return r.ok ? { tone: "ok", text: t("settings.week.sendOk") } : { tone: "bad", text: t("settings.notify.testFail", { reason: r.error ? errMsg(r.error) : t("settings.notify.unknown") }) };
  });
  const preview = () => run(async () => {
    const r = await get<Weekly>("/api/notify/weekly?preview=1");
    setShown({ title: r.title ?? "", body: r.body ?? "" });
    return null;
  });
  return (
    <Card
      title={<><CalendarDays size={18} className="icon" aria-hidden="true" /> <span id="week-t">{t("settings.week.title")}</span></>}
      action={
        w && (
          <button type="button" role="switch" aria-checked={w.on} aria-labelledby="week-t" aria-describedby="week-d" disabled={busy || (!w.on && !w.channel)} className={`switch ${w.on ? "on" : ""}`} onClick={() => save({ on: !w.on })}>
            <span className="switch-knob" />
          </button>
        )
      }
    >
      <State loading={q.loading && !w} error={q.error} stale={!!w} onRetry={q.reload}>
        {w && (
          <div className="stack">
            <ActionNote note={note} />
            <p id="week-d" className="small muted">{t("settings.week.help")}</p>
            {!w.channel && <p>{t("settings.week.needs")}</p>}
            <div className="week-when">
              <Field label={t("settings.week.day")}>
                {(id) => (
                  <select id={id} value={w.day} disabled={busy} onChange={(e) => save({ day: Number(e.target.value) })}>
                    {[1, 2, 3, 4, 5, 6, 0].map((d) => <option key={d} value={d}>{t(`ops.au.day.${DAYS[d]}`)}</option>)}
                  </select>
                )}
              </Field>
              <Field label={t("settings.week.hour")}>
                {(id) => (
                  <select id={id} value={w.hour} disabled={busy} onChange={(e) => save({ hour: Number(e.target.value) })}>
                    {Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>)}
                  </select>
                )}
              </Field>
            </div>
            <p className="small muted">{t("settings.week.hourHint")} {w.sent > 0 && t("settings.week.sent", { time: fmtTime(w.sent) })}</p>
            {shown && (
              <section className="stack-tight" aria-labelledby="week-p">
                <h3 id="week-p" className="h3">{t("settings.week.previewT")}</h3>
                <div className="week-msg small">
                  <p><strong>{shown.title}</strong></p>
                  {shown.body.split("\n").map((l, i) => <p key={i}>{l}</p>)}
                </div>
              </section>
            )}
            <div className="row-end">
              <button type="button" className="btn" disabled={busy} onClick={() => void preview()}>{t("settings.week.preview")}</button>
              <button type="button" className="btn" disabled={busy || !w.channel} onClick={() => void send()}>{t("settings.week.send")}</button>
            </div>
          </div>
        )}
      </State>
    </Card>
  );
}
