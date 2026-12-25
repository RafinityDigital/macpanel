import { useEffect, useRef, useState } from "react";
import { get } from "../../api";
import { WARN_SEC, holdTouch, stay, timeLeft, type TimeLeft } from "../../idle";
import { useT } from "../../i18n";
import { Modal } from "../../ui";
import { idleSpan } from "./model";

/** Delay before asking again when the server has not answered 401 in time (its clock can differ by a second, or the network is down). */
const ASK_MS = 5000;

/** One minute before the session ends: give notice, and offer to stay signed in. It is still the server that signs out, through a 401. */
export default function IdleWarning({ onLogout }: { onLogout: () => void }) {
  const t = useT();
  const [left, setLeft] = useState<TimeLeft | null>(null);
  const [later, setLater] = useState(false); // absolute limit: already read, the dialog does not open again
  const asked = useRef(0);
  useEffect(() => {
    const tick = () => {
      const l = timeLeft();
      const soon = l !== null && l.sec <= WARN_SEC && l.sec > 0;
      holdTouch(soon && l.why === "idle");
      setLeft(soon ? l : null);
      // A hidden tab refreshes nothing, so it would not know that the session ended until it is opened.
      if (l && l.sec <= 0 && Date.now() - asked.current >= ASK_MS) {
        asked.current = Date.now();
        void get("/api/me").catch(() => {});
      }
    };
    const h = setInterval(tick, 1000);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(h);
      document.removeEventListener("visibilitychange", tick);
      holdTouch(false);
    };
  }, []);
  if (!left || (left.why === "max" && later)) return null;
  const keep = () => {
    stay();
    setLeft(null);
    void get("/api/me").catch(() => {}); // immediately: the next refresh could come after the limit
  };
  if (left.why === "max")
    return (
      <Modal title={t("idle.maxTitle")} onClose={() => setLater(true)}>
        <div className="stack">
          <p>{t("idle.maxBody", { n: left.sec })}</p>
          <div className="row-end">
            <button type="button" className="btn" data-autofocus onClick={() => setLater(true)}>{t("idle.later")}</button>
            <button type="button" className="btn btn-primary" onClick={onLogout}>{t("idle.again")}</button>
          </div>
        </div>
      </Modal>
    );
  return (
    <Modal title={t("idle.title")} onClose={keep}>
      <div className="stack">
        <p>{t("idle.body", { n: left.sec, span: idleSpan(left.limit / 60) })}</p>
        <p className="small muted">{t("idle.jobs")}</p>
        <div className="row-end">
          <button type="button" className="btn" onClick={onLogout}>{t("idle.leave")}</button>
          <button type="button" className="btn btn-primary" data-autofocus onClick={keep}>{t("idle.stay")}</button>
        </div>
      </div>
    </Modal>
  );
}
