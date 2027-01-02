import { useState } from "react";
import { Trash2 } from "lucide-react";
import { errText, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, ConfirmDialog, Field, FieldGroup, Modal, Send } from "../../ui";
import { CommandRow } from "../ui/CommandRow";
import { Fold } from "../ui/Fold";

/** Job statuses that count as failed (same as store.JobFailedStatuses on the server). */
export const FAILED_STATUSES = ["gagal", "timeout", "terputus", "sebagian"] as const;

export const isFailed = (s: string) => (FAILED_STATUSES as readonly string[]).includes(s);

/** Date input value (YYYY-MM-DD, local time zone) as Unix seconds at the start of that day; null when empty, invalid or not in the past. */
export function dayStart(v: string, nowSec: number): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v);
  if (!m) return null;
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  if (d.getFullYear() !== Number(m[1]) || d.getMonth() !== Number(m[2]) - 1 || d.getDate() !== Number(m[3])) return null;
  const s = Math.floor(d.getTime() / 1000);
  return s > 0 && s <= nowSec ? s : null;
}

/** Deletes one finished job from the history. */
export function JobDeleteDialog({ id, name, onClose, onDone }: { id: number; name: string; onClose: () => void; onDone: () => void }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const go = async () => {
    setBusy(true);
    setErr("");
    try {
      await post(`/api/jobs/${id}/delete`, {});
      onDone();
      onClose();
    } catch (e) {
      setErr(errText(e));
      setBusy(false);
    }
  };
  return (
    <Modal title={t("ops.del.oneTitle")} onClose={onClose}>
      <div className="stack">
        <p>{t("ops.del.oneBody", { name })}</p>
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button className="btn" onClick={onClose}>
            {t("common.cancel")}
          </button>
          <button className="btn btn-danger" data-autofocus disabled={busy} onClick={go}>
            {busy ? t("common.processing") : t("ops.del.verb")}
          </button>
        </div>
      </div>
    </Modal>
  );
}

/** Buttons that delete job history in bulk: only the failed ones, or everything that has finished. */
export function JobsCleanup({ onDone }: { onDone: (msg: string) => void }) {
  const t = useT();
  const [pick, setPick] = useState<"failed" | "done" | null>(null);
  return (
    <>
      <div className="row">
        <button type="button" className="btn btn-sm" onClick={() => setPick("failed")}>
          <Trash2 size={16} aria-hidden="true" /> {t("ops.del.failedBtn")}
        </button>
        <button type="button" className="btn btn-sm" onClick={() => setPick("done")}>
          <Trash2 size={16} aria-hidden="true" /> {t("ops.del.doneBtn")}
        </button>
      </div>
      {pick && (
        <ConfirmDialog
          title={t(pick === "failed" ? "ops.del.failedTitle" : "ops.del.doneTitle")}
          body={<p>{t(pick === "failed" ? "ops.del.failedBody" : "ops.del.doneBody")}</p>}
          word={t("ops.del.word")}
          verb={t("ops.del.verb")}
          onConfirm={async () => {
            const r = await post<{ deleted: number }>("/api/jobs/delete", { scope: pick });
            onDone(t("ops.del.doneMsg", { n: r.deleted }));
          }}
          onClose={() => setPick(null)}
        />
      )}
    </>
  );
}

/** Prunes audit log entries older than the chosen date. Always from the oldest end, so the hash chain can still be verified. */
export function AuditPrune({ nowSec, onDone }: { nowSec: number; onDone: (msg: string) => void }) {
  const t = useT();
  const [day, setDay] = useState("");
  const [open, setOpen] = useState(false);
  const before = dayStart(day, nowSec);
  const today = new Date(nowSec * 1000);
  const max = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
  return (
    <Fold title={t("ops.del.auditSummary")}>
      <div className="stack">
        <p className="small muted">{t("ops.del.auditHelp")}</p>
        <CommandRow label={t("ops.del.auditVerify")} cmd="~/MacPanel/server/panel/panel audit verify" />
        <FieldGroup>
        <div className="row-form audit-prune">
          <Field label={t("ops.del.auditBefore")} need={day === ""} err={day !== "" && before === null ? t("ops.del.auditBad") : ""}>
            {(id, d, bad) => <input id={id} type="date" max={max} value={day} onChange={(e) => setDay(e.target.value)} aria-describedby={d} aria-invalid={bad} />}
          </Field>
          <Send type="button" tone="plain" onClick={() => setOpen(true)}>
            <Trash2 size={16} aria-hidden="true" /> {t("ops.del.auditBtn")}
          </Send>
        </div>
        </FieldGroup>
      </div>
      {open && before !== null && (
        <ConfirmDialog
          title={t("ops.del.auditTitle")}
          body={<p>{t("ops.del.auditBody", { day })}</p>}
          word={t("ops.del.word")}
          verb={t("ops.del.verb")}
          onConfirm={async () => {
            const r = await post<{ deleted: number }>("/api/audit/prune", { before });
            onDone(t("ops.del.auditMsg", { n: r.deleted }));
          }}
          onClose={() => setOpen(false)}
        />
      )}
    </Fold>
  );
}
