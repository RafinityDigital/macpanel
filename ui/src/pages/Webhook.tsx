import { useState } from "react";
import { Copy, Lock } from "lucide-react";
import { errText, fmtTime, get, post } from "../api";
import { stepLabel } from "../features/manage/text";
import { getRole, isOperator } from "../role";
import { jobStatusText } from "../serverText";
import { PD_LINK } from "../features/publicdomain/model";
import { CommandRow } from "../features/ui/CommandRow";
import { useNoteExpire } from "../features/ui/useExpire";
import { Alert, Card, ConfirmDialog, EmptyState, Field, Form, FormEnd, Modal, Send, State, unless, useLoad, useReply } from "../ui";
import { useT } from "../i18n";

interface Hook {
  configured: boolean;
  enabled?: boolean;
  branch?: string;
  steps?: string[];
  last_at?: number;
  last_result?: string;
  /** Where GitHub reaches the receiver: "" = the public webhook is off, null = could not be read. */
  public?: string | null;
}

/** Same as branchRE in internal/deploy/webhook.go. */
const BRANCH = /^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$/;
/** Same as maxSteps in internal/deploy/deploy.go and MAX_STEPS in cli/labcli/deploy.py. */
export const MAX_STEPS = 12;

interface Props { name: string; steps: { id: string; label: string; on?: boolean }[] }

export default function Webhook(p: Props) {
  const t = useT();
  if (getRole() !== "viewer") return <HookCard {...p} />;
  return <Card title={t("ops.wh.title")}><EmptyState kind="off" compact icon={Lock} title={t("ops.wh.viewer")} desc={t("ops.wh.viewerD")} /></Card>; // refused by the server, like .env
}

function HookCard({ name, steps }: Props) {
  const t = useT();
  const q = useLoad(() => get<Hook>(`/api/sites/${name}/hook`), [name]);
  const h = q.data;
  const [branch, setBranch] = useState<string | null>(null);
  const [sel, setSel] = useState<Set<string> | null>(null);
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(msg, () => setMsg(null));
  const [secret, setSecret] = useState<string | null>(null);
  const [copied, setCopied] = useState<"" | "ok" | "bad">("");
  const [rotate, setRotate] = useState(false);
  const [del, setDel] = useState(false);
  const br = branch ?? h?.branch ?? "main";
  // A queue worker keeps running the old code until it is told to restart, so a project that has one starts with that step ticked too.
  const chosen = sel ?? new Set(h?.steps ?? ["git_pull", ...steps.filter((s) => s.id === "artisan_queue_restart" && s.on).map((s) => s.id)]);
  // Only steps that really exist in this project: the default git_pull does not apply to a folder without git.
  const picked = steps.map((s) => s.id).filter((i) => chosen.has(i));
  const brOk = BRANCH.test(br);
  const en = enabled ?? h?.enabled ?? true;
  const toggle = (id: string) => {
    const n = new Set(chosen);
    if (n.has(id)) n.delete(id);
    else n.add(id);
    setSel(n);
  };
  const said = useReply<"branch">({ branch: ["err.deploy.invalid_branch_name"] });
  const save = async (rot: boolean) => {
    setBusy(true);
    setMsg(null);
    said.clear();
    try {
      const r = await post<{ secret?: string }>(`/api/sites/${name}/hook`, { enabled: en, branch: br, steps: picked, rotate: rot });
      if (r.secret) {
        setCopied("");
        setSecret(r.secret);
      } else setMsg({ tone: "ok", text: t("ops.wh.saved") });
      await q.reload();
      setBranch(null);
      setSel(null);
      setEnabled(null);
    } catch (x) {
      if (!said.fail(x)) setMsg({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  const copy = async (v: string) => {
    try {
      await navigator.clipboard.writeText(v);
      setCopied("ok");
    } catch {
      setCopied("bad");
    }
  };
  return (
    <Card title={t("ops.wh.title")}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        <Form className="stack" onSubmit={() => save(false)}>
          <p className="small muted">{t("ops.wh.A")}</p>
          {h?.public ? (
            <CommandRow cmd={h.public} label={t("ops.wh.addr")} />
          ) : isOperator() ? (
            <p className="small">{t("ops.wh.addrAdmin")}</p>
          ) : (
            <p className="small">{t(h?.public === null ? "ops.wh.addrUnknown" : "ops.wh.addrOff")} <a href={PD_LINK}>{t("pub.fx.settings")}</a></p>
          )}
          <div className="checks">
            <label className="check"><input type="checkbox" checked={en} onChange={(e) => setEnabled(e.target.checked)} />{t("ops.enabled")}</label>
          </div>
          <Field label={t("ops.wh.branch")} hint={t("ops.wh.branchHint")} need={!br} err={unless(br, brOk, t("manage.wh.branchBad"))} reply={said.at("branch")}>{(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" placeholder="main" required value={br} onChange={(e) => setBranch(e.target.value)} spellCheck={false} maxLength={100} />}</Field>
          <fieldset className="fieldset">
            <legend className="small">{t("ops.dp.steps")}</legend>
            <ul className="list">
              {steps.map((s) => (
                <li key={s.id} className="list-row">
                  <label className="check"><input type="checkbox" checked={chosen.has(s.id)} onChange={() => toggle(s.id)} />{stepLabel(s)}</label>
                </li>
              ))}
            </ul>
          </fieldset>
          {picked.length > MAX_STEPS && <Alert tone="warn">{t("manage.dp.max")}</Alert>}
          {h?.configured && <p className="small muted">{t("ops.wh.last", { value: h.last_at ? `${fmtTime(h.last_at)} (${jobStatusText(h.last_result ?? "")})` : t("ops.wh.never") })}</p>}
          {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
          <FormEnd lacks={[picked.length === 0 && t("ops.dp.lack")]} why={picked.length > MAX_STEPS && t("form.above")}>
            {h?.configured && <button type="button" className="btn btn-danger-ghost" disabled={busy} onClick={() => setDel(true)}>{t("ops.wh.delete")}</button>}
            {h?.configured && <button type="button" className="btn" disabled={busy || !brOk || picked.length === 0 || picked.length > MAX_STEPS} onClick={() => setRotate(true)}>{t("ops.wh.rotate")}</button>}
            <Send busy={busy}>{busy ? t("ops.saving") : h?.configured ? t("common.save") : t("ops.wh.enable")}</Send>
          </FormEnd>
        </Form>
      </State>
      {secret && (
        <Modal title={t("ops.wh.secretTitle")} onClose={() => setSecret(null)}>
          <div className="stack">
            <Alert tone="warn">{t("ops.wh.secretWarn")}</Alert>
            <p className="small">{t("ops.wh.ghSteps")}</p>
            <ul className="list">
              <li className="list-row"><span>Payload URL</span><span className="mono small wrap-any">{h?.public || t("ops.wh.payloadUrl", { name })}</span></li>
              <li className="list-row"><span>Content type</span><span className="mono">application/json</span></li>
              <li className="list-row"><span>Events</span><span className="mono">Just the push event</span></li>
            </ul>
            <p className="mono ellip-wrap" aria-label="Secret">{secret}</p>
            {copied && <p className="small muted" role="status">{t(copied === "ok" ? "db.copied" : "manage.copyFail")}</p>}
            <div className="row-end">
              <button className="btn" onClick={() => void copy(secret)}><Copy size={16} aria-hidden="true" />{t("ops.wh.copy")}</button>
              <button className="btn btn-primary" onClick={() => setSecret(null)}>{t("ops.wh.copied")}</button>
            </div>
          </div>
        </Modal>
      )}
      {rotate && (
        <ConfirmDialog title={t("ops.wh.rotate")} word={name} verb={t("ops.wh.rotate")} body={<p>{t("ops.wh.rotateBody")}</p>} onConfirm={async () => { await save(true); }} onClose={() => setRotate(false)} />
      )}
      {del && (
        <ConfirmDialog title={t("ops.wh.delete")} word={name} verb={t("ops.wh.delete")} body={<p>{t("ops.wh.deleteBody")}</p>} onConfirm={async () => { await post(`/api/sites/${name}/hook/remove`, {}); setMsg({ tone: "ok", text: t("ops.wh.deleted") }); q.reload(); }} onClose={() => setDel(false)} />
      )}
    </Card>
  );
}
