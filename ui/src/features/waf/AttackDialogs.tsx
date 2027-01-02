import { useState } from "react";
import { useT } from "../../i18n";
import { Alert, Field, Form, FormEnd, Modal, Send, useReply } from "../../ui";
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
export function FreeDialog({ have, onAdd, onClose }: { have: string[]; onAdd: (page: string, onFail: (e: unknown) => void) => Promise<boolean>; onClose: () => void }) {
  const t = useT();
  const [page, setPage] = useState("");
  const [busy, setBusy] = useState(false);
  const said = useReply<"page">({ page: ["attack_whole", "attack_free", "attack_many"].map((k) => `err.traffic.${k}`) });
  const wrong = page.trim() === "" || busy ? null : freeProblem(page, have);
  return (
    <Modal title={t("attack.free.add")} onClose={onClose}>
      <Form
        className="stack"
        onSubmit={() => {
          setBusy(true);
          said.clear();
          void onAdd(page.trim(), said.fail).then((done) => (done ? onClose() : setBusy(false)));
        }}
      >
        {said.rest && <Alert>{said.rest}</Alert>}
        <Field label={t("attack.free.label")} hint={t("attack.free.hint")} need={!page.trim()} err={wrong ? t(wrong) : ""} late={wrong === "attack.free.all" || wrong === "attack.free.twice"} reply={said.at("page")}>
          {(id, dd, bad) => <input id={id} data-autofocus className="mono" aria-describedby={dd} aria-invalid={bad} required value={page} maxLength={200} placeholder="/api" autoComplete="off" autoCapitalize="off" spellCheck={false} onChange={(e) => setPage(e.target.value)} />}
        </Field>
        <FormEnd>
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <Send busy={busy}>{busy ? t("common.processing") : t("attack.free.go")}</Send>
        </FormEnd>
      </Form>
    </Modal>
  );
}
