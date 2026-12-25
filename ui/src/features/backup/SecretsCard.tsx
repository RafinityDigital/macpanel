import { useEffect, useRef, useState } from "react";
import { Download, KeyRound } from "lucide-react";
import { errText, get, getRole, post } from "../../api";
import { useT } from "../../i18n";
import { isActive, trackJob, useTrackedJobs } from "../../jobs";
import { Alert, Card, Chip, Modal, State, useLoad, type Tone } from "../../ui";
import { jobFail } from "../php/reason";
import { CommandRow } from "../ui/CommandRow";
import { Fold } from "../ui/Fold";
import { useNoteExpire } from "../ui/useExpire";
import { useLanding } from "../ui/useLanding";
import { fromPaste, hasPrivateKey, keyProblem, type KeyProblem } from "./ageKey";
import { SECRETS, SECRETS_ID, secretsMode, type HealthRow, type SecretsMode, type SecretsState } from "./model";

// Icons: KeyRound = save the key, Download = install the program.

export type { SecretsState };

const TONE: Record<SecretsMode, Tone> = { off: "warn", broken: "bad", noage: "warn", on: "ok" };
const INSTALL_URL = "https://github.com/FiloSottile/age#installation";

export const useSecrets = () => useLoad(() => get<SecretsState>("/api/backups/secrets"));

interface Props {
  q: ReturnType<typeof useSecrets>;
  /** Latest complete backup, to know whether it already holds the secrets. */
  last: HealthRow | null;
  /** Reached through the #/backup/rahasia link. */
  focus: boolean;
  running: boolean;
  onRun: () => void;
}

/** The age public key for .env files and passwords in backups. The panel only knows the public key; a private key is never created, sent or stored here. */
export default function SecretsCard({ q, last, focus, running, onRun }: Props) {
  const t = useT();
  const viewer = getRole() === "viewer";
  const mode = q.data && secretsMode(q.data);
  const [editing, setEditing] = useState(false);
  const [askOff, setAskOff] = useState(false);
  const [sending, setSending] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  // Latest backup at the moment the key was changed: it is still locked with the old key, and the file itself does not record which one.
  const [oldKeyAt, setOldKeyAt] = useState<string | null>(null);
  // An install started before this page was opened must still be seen finishing here.
  const live = useTrackedJobs().some((j) => isActive(j.status) && !!j.action?.startsWith("backup_secrets_tool"));
  const installing = sending || live;
  const wasLive = useRef(live);
  const { reload } = q;
  useEffect(() => {
    if (wasLive.current && !live) void reload();
    wasLive.current = live;
  }, [live, reload]);
  useLanding(SECRETS_ID, focus);

  const install = async () => {
    setSending(true);
    setNote(null);
    try {
      const r = await post<{ job: number }>("/api/backups/secrets/install", {});
      trackJob(r.job, t("job.backup_secrets_tool", { detail: "age" }), (j) => {
        setSending(false);
        if (j.status !== "ok") setNote({ tone: "bad", text: jobFail(j.output) });
        void q.reload();
      });
    } catch (e) {
      setSending(false);
      setNote({ tone: "bad", text: errText(e) });
    }
  };
  const saved = async (replaced: boolean) => {
    setOldKeyAt(replaced ? (last?.name ?? null) : null);
    setEditing(false);
    setNote({ tone: "ok", text: t("ops.bksec.saved") });
    await q.reload();
  };
  const inLast = !!last?.files.includes(SECRETS);
  const form = (replace: boolean) => <KeyForm replace={replace} viewer={viewer} onSaved={() => saved(replace)} onCancel={replace ? () => setEditing(false) : undefined} />;

  return (
    <div id={SECRETS_ID} className="swap-anchor">
      <Card title={t("ops.bksec.title")} action={mode && <Chip tone={TONE[mode]}>{t(`ops.bksec.st.${mode}`)}</Chip>}>
        <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
          {q.data && mode && (
            <div className="stack">
              <p className="small">{t(`ops.bksec.say.${mode}`)}</p>
              {note && <Alert tone={note.tone}>{note.text}</Alert>}
              {(mode === "on" || mode === "noage") && (
                <dl className="kv pub-kv">
                  <div>
                    <dt>{t("ops.bksec.key")}</dt>
                    <dd className="mono">{q.data.key}</dd>
                  </div>
                </dl>
              )}
              {mode === "noage" && (
                <div>
                  <button type="button" className="btn btn-primary" disabled={installing || viewer} onClick={() => void install()}>
                    <Download size={18} aria-hidden="true" /> {t(installing ? "ops.bksec.installing" : "ops.bksec.install")}
                  </button>
                </div>
              )}
              {mode === "on" && !editing && (!inLast || oldKeyAt === last?.name) && (
                <div className="bks-note bksec-run">
                  <p className="small">{t(inLast ? "ops.bksec.oldKey" : last ? "ops.bksec.oldNone" : "ops.bksec.first")}</p>
                  <button type="button" className="btn btn-primary" disabled={running || viewer} onClick={onRun}>{t(running ? "ops.running" : "ops.bksec.run")}</button>
                </div>
              )}
              {(mode === "off" || mode === "broken") && form(false)}
              {editing && mode !== "off" && mode !== "broken" && form(true)}
              {(mode === "on" || mode === "noage") && !editing && (
                <div className="row">
                  <button type="button" className="btn" disabled={viewer} onClick={() => { setNote(null); setEditing(true); }}>{t("ops.bksec.replace")}</button>
                  <button type="button" className="btn btn-danger-ghost" disabled={viewer} onClick={() => { setNote(null); setAskOff(true); }}>{t("ops.bksec.off")}</button>
                </div>
              )}
              {viewer && <p className="small muted">{t("ops.bksec.viewer")}</p>}
            </div>
          )}
        </State>
      </Card>
      {askOff && (
        <OffDialog
          onClose={() => setAskOff(false)}
          onDone={async () => {
            setAskOff(false);
            setEditing(false);
            setNote({ tone: "ok", text: t("ops.bksec.offDone") });
            await q.reload();
          }}
        />
      )}
    </div>
  );
}

/** How to create a key pair, then the field to paste its public key. */
function KeyForm({ replace, viewer, onSaved, onCancel }: { replace: boolean; viewer: boolean; onSaved: () => Promise<void>; onCancel?: () => void }) {
  const t = useT();
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const say = (p: Exclude<KeyProblem, "">) => t(`ops.bksec.bad.${p}`);
  const change = (v: string) => {
    // A private key never enters state: the field goes back to empty, so there is nothing to send or to leave on screen.
    const secret = hasPrivateKey(v);
    setText(secret ? "" : v);
    setErr(secret ? say("private") : "");
  };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || viewer) return;
    const key = fromPaste(text);
    const bad = keyProblem(key);
    if (bad) return setErr(say(bad));
    setBusy(true);
    setErr("");
    try {
      await post("/api/backups/secrets", { recipient: key });
      await onSaved();
    } catch (x) {
      setErr(errText(x));
    } finally {
      setBusy(false);
    }
  };
  const file = t("ops.bksec.file");
  const steps = (
    <ol className="dns-steps bksec-steps">
      <li>
        <CommandRow cmd="brew install age" label={t("ops.bksec.step1")} />
        <a className="small" href={INSTALL_URL} target="_blank" rel="noopener noreferrer">{t("ops.bksec.step1other")}</a>
      </li>
      <li><CommandRow cmd={`age-keygen -o ${file}`} label={t("ops.bksec.step2")} /></li>
      <li><p className="small">{t("ops.bksec.step3", { file })}</p></li>
      <li><p className="small">{t("ops.bksec.step4")}</p></li>
    </ol>
  );
  return (
    <form className="stack" onSubmit={submit}>
      {replace && <Alert tone="warn">{t("ops.bksec.replaceWarn")}</Alert>}
      {replace ? <Fold title={t("ops.bksec.how")}>{steps}</Fold> : <><h3 className="h3">{t("ops.bksec.how")}</h3>{steps}</>}
      <div className="field">
        <label htmlFor="bksec-key">{t(replace ? "ops.bksec.keyNew" : "ops.bksec.key")}</label>
        <textarea id="bksec-key" className="mono bksec-key" rows={3} placeholder="age1…" value={text} onChange={(e) => change(e.target.value)} disabled={viewer} aria-invalid={!!err} aria-describedby="bksec-hint" autoComplete="off" autoCapitalize="off" autoCorrect="off" spellCheck={false} />
        <p id="bksec-hint" className="small muted">{t("ops.bksec.hint")}</p>
      </div>
      {err && <Alert>{err}</Alert>}
      <div className="row">
        <button className="btn btn-primary" disabled={busy || viewer || !text.trim()}>
          <KeyRound size={18} aria-hidden="true" /> {busy ? t("ops.saving") : t("ops.bksec.save")}
        </button>
        {onCancel && <button type="button" className="btn" disabled={busy} onClick={onCancel}>{t("common.cancel")}</button>}
      </div>
    </form>
  );
}

function OffDialog({ onClose, onDone }: { onClose: () => void; onDone: () => Promise<void> }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const off = async () => {
    setBusy(true);
    setErr("");
    try {
      await post("/api/backups/secrets", { recipient: "" });
      await onDone();
    } catch (e) {
      setErr(errText(e));
      setBusy(false);
    }
  };
  return (
    <Modal title={t("ops.bksec.offTitle")} onClose={() => !busy && onClose()}>
      <div className="stack">
        <p>{t("ops.bksec.offBody")}</p>
        <p className="small muted">{t("ops.bksec.offKeep")}</p>
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button type="button" className="btn" disabled={busy} onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-danger" disabled={busy} onClick={() => void off()}>{busy ? t("common.processing") : t("ops.bksec.off")}</button>
        </div>
      </div>
    </Modal>
  );
}
