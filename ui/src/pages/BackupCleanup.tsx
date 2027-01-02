import { useState } from "react";
import { errText, get, post } from "../api";
import { fmtBytes } from "../lib";
import { Alert, Card, ConfirmDialog, EmptyState, Field, FieldGroup, FormEnd, Send, State, inRange, useLoad } from "../ui";
import { KEEP_UPDATES, pruneReason } from "../features/backup/model";
import { useNoteExpire } from "../features/ui/useExpire";
import { useT } from "../i18n";

interface Plan {
  keep: number;
  days: number;
  loc?: string;
  remove: { name: string; reason: string; kb: number }[];
  kept: number;
}

/** `disk`: active location; `macpanel backup prune` only touches backups there. */
export function CleanupCard({ disk, onChanged }: { disk: string; onChanged: () => void }) {
  const t = useT();
  const cfg = useLoad(() => get<{ keep: number; days: number }>("/api/backups/config"));
  const [keep, setKeep] = useState<string | null>(null);
  const [days, setDays] = useState<string | null>(null);
  const k = keep ?? String(cfg.data?.keep ?? 7);
  const dd = days ?? String(cfg.data?.days ?? 0);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(msg, () => setMsg(null));
  const why = (raw: string) => {
    const m = pruneReason(raw);
    return m ? t(m.key, { n: m.n }) : raw;
  };
  const preview = async () => {
    setBusy(true);
    setMsg(null);
    try {
      setPlan(await get<Plan>(`/api/backups/prune-preview?keep=${encodeURIComponent(k)}&days=${encodeURIComponent(dd)}`));
    } catch (x) {
      setPlan(null);
      setMsg({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  const total = (plan?.remove ?? []).reduce((a, r) => a + r.kb * 1024, 0);
  return (
    <Card title={t("ops.bc.title")}>
      <State loading={cfg.loading && !cfg.data} error={cfg.error} stale={!!cfg.data} onRetry={cfg.reload}>
        <FieldGroup>
        <p className="small muted">{t("ops.bc.desc", { disk, n: KEEP_UPDATES })}</p>
        <div className="grid2">
          <Field label={t("ops.bk.keep")} hint="1-60" need={!k} err={inRange(k, 1, 60)}>{(id, h, bad) => <input data-read id={id} aria-describedby={h} aria-invalid={bad} type="number" min={1} max={60} placeholder="10" required value={k} onChange={(e) => { setKeep(e.target.value); setPlan(null); }} />}</Field>
          <Field label={t("ops.bc.olderThan")} hint={t("ops.bc.noAgeLimit")} need={!dd} err={inRange(dd, 0, 3650)} lack={t("ops.bc.lack")}>{(id, h, bad) => <input data-read id={id} aria-describedby={h} aria-invalid={bad} type="number" min={0} max={3650} placeholder="30" required value={dd} onChange={(e) => { setDays(e.target.value); setPlan(null); }} />}</Field>
        </div>
        {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
        <FormEnd ready={t("ops.bc.first")}>
          <Send data-read tone="plain" busy={busy} onClick={preview}>{busy ? t("ops.bc.calculating") : t("ops.bc.preview")}</Send>
        </FormEnd>
        </FieldGroup>
        {plan && (
          plan.remove.length === 0 ? (
            <p className="muted">{t("ops.bc.nothing", { n: plan.kept })}</p>
          ) : (
            <div className="stack">
              <ul className="list">
                {plan.remove.map((r) => (
                  <li key={r.name} className="list-row"><div><p className="mono">{r.name}</p><p className="small muted">{why(r.reason)}</p></div><span className="mono">{fmtBytes(r.kb * 1024)}</span></li>
                ))}
              </ul>
              <div className="row-end">
                <span className="small muted">{t("ops.bc.summary", { n: plan.remove.length, size: fmtBytes(total), kept: plan.kept })}</span>
                <button className="btn btn-danger-ghost" onClick={() => setConfirm(true)}>{t("ops.bk.delN", { n: plan.remove.length })}</button>
              </div>
            </div>
          )
        )}
      </State>
      {confirm && plan && (
        <ConfirmDialog
          title={t("ops.bc.confirmTitle")}
          word={t("ops.del.word")}
          verb={t("ops.bk.delN", { n: plan.remove.length })}
          body={<p>{t("ops.bc.confirmBody", { n: plan.remove.length, size: fmtBytes(total), disk })}</p>}
          onConfirm={async () => {
            // Exactly what the preview showed: the server refuses when a new backup or another disk has changed the list since.
            await post("/api/backups/prune", { keep: Number(k), days: Number(dd), names: plan.remove.map((r) => r.name), loc: plan.loc });
            setPlan(null);
            setMsg({ tone: "ok", text: t("ops.bc.deleted") });
            onChanged();
          }}
          onClose={() => setConfirm(false)}
        />
      )}
    </Card>
  );
}

interface Extras {
  db: { count: number; kb: number; oldest: number };
  restore: { count: number; kb: number; oldest: number };
  retired: { kb: number; note: string };
}

export function ExtrasCard() {
  const t = useT();
  const q = useLoad(() => get<Extras>("/api/backups/extras"));
  return (
    <Card title={t("ops.bc.extrasTitle")}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        {q.data && (
          <div className="stack">
            <p className="small muted">{t("ops.bc.extrasDesc")}</p>
            <Row kind="db" title={t("ops.bc.dumps")} info={q.data.db} onDone={q.reload} />
            <Row kind="restore" title={t("ops.bc.extractions")} info={q.data.restore} onDone={q.reload} />
            <div className="list-row"><div><p>{t("ops.bc.legacy")}</p><p className="small muted">{t("ops.bc.legacyNote")}</p></div><span className="mono">{fmtBytes(q.data.retired.kb * 1024)}</span></div>
          </div>
        )}
      </State>
    </Card>
  );
}

function Row({ kind, title, info, onDone }: { kind: "db" | "restore"; title: string; info: { count: number; kb: number }; onDone: () => void }) {
  const t = useT();
  const [days, setDays] = useState("30");
  const [pv, setPv] = useState<{ count: number; kb: number; days: string } | null>(null); // days: what was counted; the field can change while the answer is on its way
  const [confirm, setConfirm] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useNoteExpire(msg, () => setMsg(null));
  const check = async () => {
    setMsg(null);
    setBusy(true);
    try {
      setPv({ ...(await get<{ count: number; kb: number }>(`/api/backups/extras-preview?kind=${kind}&days=${encodeURIComponent(days)}`)), days });
    } catch (x) {
      setPv(null);
      setMsg({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="stack">
      <div className="list-row"><div><p>{title}</p><p className="small muted">{t("ops.items", { n: info.count })}</p></div><span className="mono">{fmtBytes(info.kb * 1024)}</span></div>
      {info.count > 0 && (
        <FieldGroup>
        <div className="row-form">
          <Field label={t("ops.bc.olderThan")} hint={t("ops.bc.all")} need={!days} err={inRange(days, 0, 3650)}>{(id, h, bad) => <input data-read id={id} aria-describedby={h} aria-invalid={bad} type="number" min={0} max={3650} placeholder="30" required value={days} onChange={(e) => { setDays(e.target.value); setPv(null); }} />}</Field>
          <Send data-read tone="plain" busy={busy} onClick={check}>{t(busy ? "ops.bc.calculating" : "ops.bc.count")}</Send>
          {pv && pv.days === days && pv.count > 0 && <button className="btn btn-danger-ghost" onClick={() => setConfirm(true)}>{t("ops.bc.delItems", { n: pv.count, size: fmtBytes(pv.kb * 1024) })}</button>}
        </div>
        </FieldGroup>
      )}
      {pv && pv.days === days && pv.count === 0 && <EmptyState kind="ok" compact title={t("empty.bc.t")} />}
      {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
      {confirm && pv && (
        <ConfirmDialog
          title={t("ops.bc.delWhat", { what: title.toLowerCase() })}
          word={t("ops.del.word")}
          verb={t("ops.bc.delItemsVerb", { n: pv.count })}
          body={<p>{t("ops.bc.delItemsBody", { n: pv.count, size: fmtBytes(pv.kb * 1024) })}</p>}
          onConfirm={async () => {
            await post("/api/backups/extras", { kind, days: Number(pv.days) });
            setPv(null);
            setMsg({ tone: "ok", text: t("ops.deleted") });
            onDone();
          }}
          onClose={() => setConfirm(false)}
        />
      )}
    </div>
  );
}
