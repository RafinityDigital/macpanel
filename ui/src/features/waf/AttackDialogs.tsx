import { useState } from "react";
import { useT } from "../../i18n";
import { Alert, Field, Modal } from "../../ui";
import { freeProblem, timeLabel, TIMES, type Time } from "./attack";
import { someNames } from "./guard";

/** For how long, and what that means for visitors. Nothing has to be typed: somebody whose site is flooded is in a hurry. */
export function TimeDialog({ name, on, free, onGo, onClose }: { name: string; /** it is on already, and only the time changes */ on: boolean; free: string[]; onGo: (time: Time) => void; onClose: () => void }) {
  const t = useT();
  const [time, setTime] = useState<Time>("1h");
  return (
    <Modal title={t(on ? "attack.more.t" : "attack.ask.t", { name })} onClose={onClose}>
      <div className="stack">
        {on && <p>{t("attack.more.d")}</p>}
        <fieldset className="waf-what">
          <legend className="small muted">{t("attack.for")}</legend>
          <div className="attack-times">
            {TIMES.map((x) => (
              <label key={x} className="check">
                <input type="radio" name="attack-time" checked={time === x} onChange={() => setTime(x)} />
                <span>{timeLabel(x)}</span>
              </label>
            ))}
          </div>
        </fieldset>
        {time === "manual" && <p className="small muted">{t("attack.manualD")}</p>}
        {!on && (
          <section className="stack-tight">
            <h3 className="h3">{t("attack.ask.what")}</h3>
            <ul className="bullets wrap-any">
              <li>{t("attack.ask.see")}</li>
              <li>{t("attack.ask.js")}</li>
              <li>{free.length > 0 ? t("attack.ask.free", { pages: someNames(free) }) : t("attack.ask.api")}</li>
              <li>{t("attack.ask.seo")}</li>
            </ul>
          </section>
        )}
        <div className="row-end">
          <button data-read type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-primary" data-autofocus onClick={() => onGo(time)}>{t(on ? "common.save" : "guard.chk.turnOn")}</button>
        </div>
      </div>
    </Modal>
  );
}

/** The result shows on the card; a refused address keeps the dialog open, so nothing has to be typed again. */
export function FreeDialog({ have, onAdd, onClose }: { have: string[]; onAdd: (page: string, onFail: (why: string) => void) => Promise<boolean>; onClose: () => void }) {
  const t = useT();
  const [page, setPage] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const wrong = page === "" || busy ? null : freeProblem(page, have);
  return (
    <Modal title={t("attack.free.add")} onClose={onClose}>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          setBusy(true);
          setErr("");
          void onAdd(page.trim(), setErr).then((done) => (done ? onClose() : setBusy(false)));
        }}
      >
        {err && <Alert>{err}</Alert>}
        <Field label={t("attack.free.label")} hint={t(wrong ?? "attack.free.hint")}>
          {(id, dd) => <input id={id} data-autofocus className="mono" aria-describedby={dd} aria-invalid={!!wrong} value={page} maxLength={200} placeholder="/api" autoComplete="off" autoCapitalize="off" spellCheck={false} onChange={(e) => setPage(e.target.value)} />}
        </Field>
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-primary" disabled={busy || page.trim() === "" || !!wrong}>{busy ? t("common.processing") : t("attack.free.go")}</button>
        </div>
      </form>
    </Modal>
  );
}
