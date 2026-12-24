import { useEffect, useRef, useState } from "react";
import { get } from "../../api";
import { WARN_SEC, holdTouch, stay, timeLeft, type TimeLeft } from "../../idle";
import { useT } from "../../i18n";
import { Modal } from "../../ui";
import { idleSpan } from "./model";

/** Jeda bertanya lagi bila server belum menjawab 401 pada waktunya (jamnya bisa berbeda sedetik, atau jaringan sedang putus). */
const ASK_MS = 5000;

/** Satu menit sebelum sesi berakhir: beri tahu, dan tawarkan tetap masuk. Yang mengeluarkan tetap server, lewat 401. */
export default function IdleWarning({ onLogout }: { onLogout: () => void }) {
  const t = useT();
  const [left, setLeft] = useState<TimeLeft | null>(null);
  const [later, setLater] = useState(false); // batas mutlak: sudah dibaca, dialognya tidak dibuka lagi
  const asked = useRef(0);
  useEffect(() => {
    const tick = () => {
      const l = timeLeft();
      const soon = l !== null && l.sec <= WARN_SEC && l.sec > 0;
      holdTouch(soon && l.why === "idle");
      setLeft(soon ? l : null);
      // Tab yang tersembunyi tidak menyegarkan apa pun, jadi tidak akan tahu sesinya habis sebelum dibuka.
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
    void get("/api/me").catch(() => {}); // seketika: penyegaran berikutnya bisa datang sesudah batasnya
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
