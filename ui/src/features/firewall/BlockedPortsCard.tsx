import { useEffect, useRef, useState } from "react";
import { BrickWallShield, Check, Plus, ShieldBan, Trash2 } from "lucide-react";
import { errText, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, Field, State } from "../../ui";
import { CommandRow } from "../ui/CommandRow";
import { useNoteExpire } from "../ui/useExpire";
import { Fold } from "../ui/Fold";
import { helperReady, parsePort, protectedReason, revertFor, ruleState, secondsLeft, type FwMode, type FwStatus } from "./model";

// Icons: ShieldBan = blocked port, BrickWallShield = firewall helper, Check = keep the change.

type Note = { tone: "ok" | "bad"; text: string } | null;

interface Props {
  q: { data: FwStatus | null; error: string; loading: boolean; reload: () => Promise<void> };
}

/** Port block rules through a small root helper; until the helper is installed it only shows how to install it. */
export default function BlockedPortsCard({ q }: Props) {
  const t = useT();
  const fw = q.data;
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const [del, setDel] = useState<number | null>(null);
  const [uninst, setUninst] = useState(false);
  const noteRef = useRef<HTMLDivElement>(null);
  const pending = !!fw?.helper.pending;
  // The pressed button disappears with its row or form; the focus moves to the result. Unless something waits for "Keep it": the focus belongs to that button.
  useEffect(() => {
    if (note && !pending) noteRef.current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [note]);
  const ready = !!fw && helperReady(fw);
  const pfOff = ready && fw.helper.pf_enabled === false;
  const broken = pfOff || (ready && fw.ports.some((r) => ruleState(r.port, fw.helper.reachable, fw.helper.active) === "down"));

  /** One path for all changes: send, read the status again, then report. true = success. */
  const run = async (path: Parameters<typeof post>[0], body: object, okText: string) => {
    setBusy(true);
    setNote(null);
    try {
      await post(path, body);
      await q.reload();
      setNote({ tone: "ok", text: okText });
      return true;
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
      return false;
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title={t("fw.title")} icon={ShieldBan}>
      {note && <div ref={noteRef} tabIndex={-1} className="ex-note"><Alert tone={note.tone}>{note.text}</Alert></div>}
      <State loading={q.loading && !fw} error={q.error} stale={!!fw} onRetry={() => void q.reload()}>
        {fw && (
          <div className="stack">
            {!ready && <Setup fw={fw} busy={busy} onInstall={(password) => void run("/api/firewall/install", { password }, t("fw.installed"))} />}
            {fw.rustdesk_legacy && <Alert tone="warn">{t("fw.legacy")}</Alert>}
            {broken && (
              <div className="stack">
                <Alert tone="bad">{t(pfOff ? "fw.pfoff" : "fw.down")}</Alert>
                <CommandRow cmd={fw.install_cmd} />
              </div>
            )}
            {fw.ports.length === 0 ? (
              <EmptyState kind="start" compact icon={ShieldBan} title={t("empty.fw.t")} desc={ready ? t("empty.fw.d") : undefined} />
            ) : (
              <div className="tbl-wrap">
                <table className="tbl tbl-stack">
                  <caption className="sr">{t("fw.title")}</caption>
                  <thead>
                    <tr>
                      <th scope="col">{t("apps.col.port")}</th>
                      <th scope="col">{t("fw.col.mode")}</th>
                      <th scope="col">{t("apps.col.status")}</th>
                      <th scope="col"><span className="sr">{t("system.action")}</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {fw.ports.map((r) => {
                      const st = pfOff ? "down" : ruleState(r.port, fw.helper.reachable, fw.helper.active);
                      return (
                        <tr key={r.port}>
                          <th scope="row" data-label={t("apps.col.port")} className="mono">{r.port}</th>
                          <td data-label={t("fw.col.mode")}>{t(r.mode === "none" ? "fw.mode.none" : "fw.mode.tailnet")}</td>
                          <td data-label={t("apps.col.status")}>
                            <Chip tone={st === "active" ? "ok" : st === "down" ? "bad" : "warn"}>{t(`fw.state.${st}`)}</Chip>
                          </td>
                          <td className="cell-end">
                            <button type="button" className="btn btn-sm" disabled={!ready || busy} onClick={() => setDel(r.port)}>
                              <Trash2 size={16} aria-hidden="true" />
                              {t("fw.remove")}
                              <span className="sr"> {r.port}</span>
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            {ready &&
              (adding ? (
                <AddRule
                  fw={fw}
                  busy={busy}
                  onCancel={() => setAdding(false)}
                  onAdd={async (port, mode) => {
                    if (await run("/api/firewall/rules", { port, mode, revert_after: revertFor(mode) }, t(mode === "none" ? "fw.appliedNone" : "fw.applied", { port }))) setAdding(false);
                  }}
                />
              ) : (
                <div className="row">
                  <button type="button" className="btn" onClick={() => setAdding(true)}>
                    <Plus size={18} aria-hidden="true" />
                    {t("fw.add.title")}
                  </button>
                </div>
              ))}
            <Fold title={t("proxy.more")}>
              <p className="small">{t("fw.intro")}</p>
              <p className="small">{t("fw.notProven")}</p>
              {ready && (
                <div className="row">
                  <button type="button" className="btn btn-danger-ghost" disabled={busy} onClick={() => setUninst(true)}>
                    <Trash2 size={18} aria-hidden="true" />
                    {t("fw.uninstall")}
                  </button>
                </div>
              )}
            </Fold>
          </div>
        )}
      </State>
      {uninst && (
        <ConfirmDialog
          title={t("fw.uninstall.title")}
          body={
            <div className="stack">
              <p>{t("fw.uninstall.body")}</p>
              {fw && fw.ports.length > 0 && <p>{t("fw.uninstall.ports", { list: fw.ports.map((r) => r.port).join(", ") })}</p>}
            </div>
          }
          word="firewall"
          verb={t("fw.uninstall")}
          onClose={() => setUninst(false)}
          onConfirm={async () => {
            await run("/api/firewall/uninstall", {}, t("fw.uninstalled"));
          }}
        />
      )}
      {del !== null && (
        <ConfirmDialog
          title={t("fw.remove.title", { port: del })}
          body={t("fw.remove.body", { port: del })}
          word={String(del)}
          verb={t("fw.remove")}
          onClose={() => setDel(null)}
          onConfirm={async () => {
            await run("/api/firewall/rules", { port: del, mode: "remove", revert_after: 0 }, t("fw.removed", { port: del }));
          }}
        />
      )}
    </Card>
  );
}

/**
 * Countdown to the automatic rollback, at the very top of the tab: the time is limited, so it must not be hidden in a card that has to be scrolled to.
 * It stays even when the next status read fails. The button is not disabled at 0: the clock of a phone can differ from the Mac, and the helper decides.
 */
export function PendingChange({ until, reload }: { until: number | null | undefined; reload: () => Promise<void> }) {
  const t = useT();
  const [now, setNow] = useState(() => Date.now());
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const box = useRef<HTMLDivElement>(null);
  const waiting = until != null; // undefined = the status has not been read yet
  const idle = useRef(false); // the status was read at least once without a pending change
  useEffect(() => {
    if (until === null) idle.current = true;
  }, [until]);
  useEffect(() => {
    if (!waiting) return;
    setNote(null);
    setNow(Date.now());
    // The rule was added from the card below: take the user to the button that has to be pressed. A change that was already pending when the tab was opened
    // does not steal the focus while it is in use, for example by the tab bar that is being browsed with the arrow keys.
    if (idle.current || document.activeElement === document.body) box.current?.focus();
    const id = window.setInterval(() => {
      setNow(Date.now());
    }, 1000);
    return () => {
      window.clearInterval(id);
    };
  }, [waiting]);
  // Once the change is kept, the button is gone: the focus moves to the result.
  useEffect(() => {
    if (note) box.current?.focus();
  }, [note]);
  const keep = async () => {
    if (busy) return;
    setBusy(true);
    setNote(null);
    try {
      await post("/api/firewall/confirm", {});
      await reload();
      setNote({ tone: "ok", text: t("fw.confirmed") });
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    } finally {
      setBusy(false);
    }
  };
  if (!waiting && !note) return null;
  const s = waiting ? secondsLeft(until, now) : 0;
  return (
    <div ref={box} tabIndex={-1} className="stack ex-note swap-anchor">
      {waiting && (
        <div className="alert alert-warn px-app">
          <span role="status">{s > 0 ? t("fw.pending", { s }) : t("fw.pendingDone")}</span>
          <button type="button" className="btn btn-primary" aria-disabled={busy} onClick={() => void keep()}>
            <Check size={18} aria-hidden="true" />
            {t("fw.confirm")}
          </button>
        </div>
      )}
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
    </div>
  );
}

function Setup({ fw, busy, onInstall }: { fw: FwStatus; busy: boolean; onInstall: (password: string) => void }) {
  const t = useT();
  const [pw, setPw] = useState("");
  return (
    <div className="stack">
      <p>{t(fw.helper.outdated ? "fw.outdated" : "fw.setup.body")}</p>
      <CommandRow cmd={fw.install_cmd} />
      <p className="small muted">{t("fw.setup.after")}</p>
      <form
        className="stack"
        autoComplete="off"
        onSubmit={(e) => {
          e.preventDefault();
          if (!pw || busy) return;
          const secret = pw;
          setPw(""); // dropped from the state at once; not stored anywhere in the browser
          onInstall(secret);
        }}
      >
        <Field label={t("fw.install.pw")} hint={t("fw.install.pwHint")}>
          {(id, d) => <input id={id} aria-describedby={d} type="password" autoComplete="new-password" placeholder={t("fw.install.pwPh")} value={pw} readOnly={busy} onChange={(e) => setPw(e.target.value)} />}
        </Field>
        <div className="row">
          <button className="btn btn-primary" disabled={!busy && !pw} aria-disabled={busy}>
            <BrickWallShield size={18} aria-hidden="true" />
            {busy ? t("common.processing") : t(fw.helper.outdated ? "fw.install.again" : "fw.install.go")}
          </button>
        </div>
      </form>
    </div>
  );
}

function AddRule({ fw, busy, onAdd, onCancel }: { fw: FwStatus; busy: boolean; onAdd: (port: number, mode: FwMode) => Promise<void>; onCancel: () => void }) {
  const t = useT();
  const [port, setPort] = useState("");
  const [mode, setMode] = useState<FwMode>("tailnet");
  const n = parsePort(port);
  const prot = n === null ? "" : protectedReason(n, mode, fw);
  const old = fw.ports.find((r) => r.port === n)?.mode;
  // A rule that is written but not in force may be sent again: its port is still open.
  const live = n !== null && fw.helper.pf_enabled !== false && ruleState(n, fw.helper.reachable, fw.helper.active) === "active";
  const err =
    port.trim() === "" ? ""
    : n === null ? t("fw.err.port")
    : prot === "any" ? t("fw.err.protAny", { port: n })
    : prot === "none" ? t("fw.err.protNone", { port: n })
    : old === mode && live ? t("fw.err.same", { port: n })
    : "";
  return (
    <form
      className="stack px-add"
      aria-label={t("fw.add.title")}
      onSubmit={(e) => {
        e.preventDefault();
        if (n !== null && !err && !busy) void onAdd(n, mode);
      }}
    >
      <div className="row-form fw-add">
        <Field label={t("fw.add.port")}>
          {(id) => <input id={id} aria-describedby="fw-add-err" aria-invalid={!!err} className="mono" inputMode="numeric" maxLength={5} placeholder={t("fw.add.portPh")} value={port} autoComplete="off" onChange={(e) => setPort(e.target.value)} />}
        </Field>
        <Field label={t("fw.add.mode")}>
          {(id) => (
            <select id={id} value={mode} onChange={(e) => setMode(e.target.value as FwMode)}>
              <option value="tailnet">{t("fw.mode.tailnet")}</option>
              <option value="none">{t("fw.mode.none")}</option>
            </select>
          )}
        </Field>
        <button className="btn btn-primary" disabled={!busy && (n === null || !!err)} aria-disabled={busy}>
          <ShieldBan size={18} aria-hidden="true" />
          {busy ? t("common.processing") : t("fw.add.apply")}
        </button>
        <button type="button" className="btn" onClick={onCancel}>{t("common.cancel")}</button>
      </div>
      <p id="fw-add-err" className={err ? "small px-why" : "sr"} role="status">{err}</p>
      {!err && n !== null && old && old !== mode && <p className="small muted">{t("fw.add.replaces", { port: n })}</p>}
      {mode === "none" && <p className="small muted">{t("fw.add.hintNone", { s: revertFor("none") })}</p>}
    </form>
  );
}
