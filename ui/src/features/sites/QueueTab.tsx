import { useState } from "react";
import { RotateCw, Trash2 } from "lucide-react";
import { errText, fmtTime, get, post } from "../../api";
import { useT } from "../../i18n";
import { can, mayOpen } from "../../role";
import { Alert, Card, Chip, EmptyState, Modal, State, useLoad } from "../../ui";
import { Pager, useListView } from "../list/ListTools";
import { useNoteExpire } from "../ui/useExpire";

interface Job { id: string; job: string; queue: string; at: number; why: string }
interface Seen { level: string; text: string; n: number; at: number }
export interface QueueInfo { connection: string; driver: string; failed: Job[]; total: number; waiting: number | null; error: "" | "vendor" | "boot" | "failed"; workers: string[]; worker_state: string; errors: Seen[] }

type Ask = "retry" | "forget";
/** "App\\Jobs\\SendInvoice" reads as SendInvoice; the full name stays in the title. */
const short = (job: string) => job.split("\\").pop() || job;

/** Failed jobs of a Laravel site and its last errors, so that they can be read and tried again without Terminal. */
export function QueueTab({ name }: { name: string }) {
  const t = useT();
  const q = useLoad(() => get<QueueInfo>(`/api/sites/${name}/queue`), [name]);
  const [ask, setAsk] = useState<Ask | null>(null);
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const d = q.data;
  const lv = useListView<Job>(d?.failed ?? [], (j) => `${j.job} ${j.queue}`, 10);
  const act = async (action: Ask, ids: string[]) => {
    setBusy(ids[0] ?? "all");
    setNote(null);
    try {
      await post(`/api/sites/${name}/queue`, { action, ids });
      setNote({ tone: "ok", text: t(action === "retry" ? "dev.q.retried" : "dev.q.forgotten") });
      await q.reload();
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    } finally {
      setBusy("");
      setAsk(null);
    }
  };
  return (
    <>
      <Card
        title={t("dev.q.title")}
        action={
          <button type="button" className="btn" disabled={q.loading} onClick={() => void q.reload()}>
            <RotateCw size={18} aria-hidden="true" className={q.loading ? "spin" : ""} /> {t("dev.q.again")}
          </button>
        }
      >
        <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
          {d && (
            <div className="stack">
              {note && <Alert tone={note.tone}>{note.text}</Alert>}
              {d.error === "vendor" || d.error === "boot" ? <Alert tone="warn">{t(d.error === "vendor" && !can("deploy") ? "dev.q.err.vendorAsk" : `dev.q.err.${d.error}`)}</Alert> : <Facts d={d} />}
              {d.error === "failed" && d.driver !== "sync" && <Alert tone="warn">{t("dev.q.err.failed")}</Alert>}
              {!d.error && d.failed.length === 0 && <EmptyState kind="ok" compact title={t("empty.q.t")} />}
              {d.failed.length > 0 && (
                <>
                  <ul className="uplist">
                    {lv.view.rows.map((j) => (
                      <li key={j.id} className="uprow">
                        <div className="up-main">
                          <span className="up-name" title={j.job}>{short(j.job)}</span>
                          <span className="small mono q-why">{j.why}</span>
                          <span className="small muted">{t("dev.q.at", { time: fmtTime(j.at), queue: j.queue || "default" })}</span>
                        </div>
                        <span />
                        <div className="up-act">
                          <button type="button" className="btn" disabled={busy !== ""} onClick={() => void act("retry", [j.id])}>
                            {t("dev.q.retry")}<span className="sr"> {short(j.job)}</span>
                          </button>
                          <button type="button" className="btn" disabled={busy !== ""} onClick={() => void act("forget", [j.id])}>
                            {t("dev.q.forget")}<span className="sr"> {short(j.job)}</span>
                          </button>
                        </div>
                      </li>
                    ))}
                  </ul>
                  <Pager lv={lv} />
                  {d.total > 1 && (
                    <div className="bks-note">
                      <p className="small muted">{d.total > d.failed.length ? t("dev.q.shown", { n: d.failed.length, total: d.total }) : ""}</p>
                      <div className="up-act">
                        <button type="button" className="btn" disabled={busy !== ""} onClick={() => setAsk("retry")}><RotateCw size={18} aria-hidden="true" /> {t("dev.q.retryAll")}</button>
                        <button type="button" className="btn" disabled={busy !== ""} onClick={() => setAsk("forget")}><Trash2 size={18} aria-hidden="true" /> {t("dev.q.forgetAll")}</button>
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </State>
      </Card>
      {d && (
        <Card title={t("dev.q.errors")}>
          <div className="stack">
            <p className="small muted">{t("dev.q.errorsNote")}</p>
            {d.errors.length === 0 ? (
              <EmptyState kind="ok" compact title={t("empty.q.err.t")} />
            ) : (
              <ul className="uplist">
                {d.errors.map((e) => (
                  <li key={`${e.at} ${e.text}`} className="uprow q-err">
                    <div className="up-main">
                      <span className="small mono q-why">{e.text}</span>
                      <span className="small muted">{e.n > 1 ? t("dev.q.seenMany", { n: e.n, time: fmtTime(e.at) }) : t("dev.q.seen", { time: fmtTime(e.at) })}</span>
                    </div>
                    <span>{e.level !== "error" && <Chip tone="bad">{e.level}</Chip>}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Card>
      )}
      {ask && d && (
        <Modal title={t(ask === "retry" ? "dev.q.retryAll" : "dev.q.forgetAll")} onClose={() => setAsk(null)}>
          <div className="stack">
            <p>{t(ask === "retry" ? "dev.q.askRetry" : "dev.q.askForget", { n: d.total })}</p>
            <div className="row-end">
              <button type="button" className="btn" data-autofocus onClick={() => setAsk(null)}>{t("common.cancel")}</button>
              <button type="button" className={`btn ${ask === "retry" ? "btn-primary" : "btn-danger"}`} disabled={busy !== ""} onClick={() => void act(ask, [])}>
                {t(ask === "retry" ? "dev.q.retryAll" : "dev.q.forgetAll")}
              </button>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}

/** How the queue runs: who works on it, and how much is waiting. */
function Facts({ d }: { d: QueueInfo }) {
  const t = useT();
  if (d.driver === "sync") return <p>{t("dev.q.sync")}</p>;
  return (
    <p>
      {d.waiting !== null && t("dev.q.waiting", { n: d.waiting })}{" "}
      {d.workers.length > 0 ? t("dev.q.worker", { names: d.workers.join(", ") }) : <>{t("dev.q.noWorker")} {mayOpen("tugas") ? <a href="#/tugas">{t("dev.q.tasks")}</a> : t("dev.q.askTasks")}</>}
    </p>
  );
}
