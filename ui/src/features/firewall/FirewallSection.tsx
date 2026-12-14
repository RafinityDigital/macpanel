import { useEffect, useState } from "react";
import { BrickWallShield, Check, Copy, ShieldBan, Trash2 } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, Field, State, usePoll } from "../../ui";
import { helperReady, parsePort, protectedReason, revertFor, ruleState, secondsLeft, type FwMode, type FwStatus } from "./model";

type Note = { tone: "ok" | "bad"; text: string } | null;

interface Props {
  /** Port yang diklik dari tabel "Port yang mendengarkan"; mengisi formulir lalu dikosongkan lagi. */
  prefill: number | null;
  onPrefillUsed: () => void;
  /** Dipanggil setelah aturan berubah, supaya tabel port di sebelahnya ikut menyegarkan tombol "Blokir". */
  onChanged: () => void;
}

/** Aturan firewall (pf) langsung dari panel lewat helper root kecil; sebelum helper terpasang hanya menampilkan cara memasangnya. */
export default function FirewallSection({ prefill, onPrefillUsed, onChanged }: Props) {
  const t = useT();
  const [pollMs, setPollMs] = useState(30000);
  const q = usePoll(() => get<FwStatus>("/api/firewall"), pollMs);
  const fw = q.data;
  const [port, setPort] = useState("");
  const [mode, setMode] = useState<FwMode>("tailnet");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  const [del, setDel] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);
  const [pw, setPw] = useState("");
  const [uninst, setUninst] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const pending = fw?.helper.pending ?? null;

  useEffect(() => {
    setPollMs(pending ? 4000 : 30000);
  }, [pending]);

  useEffect(() => {
    if (!pending) return undefined;
    const id = window.setInterval(() => {
      setNow(Date.now());
    }, 1000);
    return () => {
      window.clearInterval(id);
    };
  }, [pending]);

  useEffect(() => {
    if (prefill !== null) {
      setPort(String(prefill));
      setMode("tailnet");
      onPrefillUsed();
    }
  }, [prefill, onPrefillUsed]);

  const portNum = parsePort(port);
  const prot = fw && portNum !== null ? protectedReason(portNum, mode, fw) : "";
  const portErr = port.trim() === "" ? "" : portNum === null ? t("fw.err.port") : prot === "any" ? t("fw.err.protAny", { port: portNum }) : prot === "none" ? t("fw.err.protNone", { port: portNum }) : "";
  const ready = !!fw && helperReady(fw);

  const apply = async (p: number, m: FwMode | "remove", okText: string) => {
    setBusy(true);
    setNote(null);
    try {
      await post("/api/firewall/rules", { port: p, mode: m, revert_after: m === "remove" ? 0 : revertFor(m) });
      await q.reload();
      onChanged();
      setNote({ tone: "ok", text: okText });
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    } finally {
      setBusy(false);
    }
  };

  const confirm = async () => {
    setBusy(true);
    setNote(null);
    try {
      await post("/api/firewall/confirm", {});
      await q.reload();
      onChanged();
      setNote({ tone: "ok", text: t("fw.confirmed") });
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    } finally {
      setBusy(false);
    }
  };

  const install = async () => {
    const secret = pw;
    setPw(""); // dibuang dari state segera; tidak disimpan di mana pun di sisi browser
    setBusy(true);
    setNote(null);
    try {
      await post("/api/firewall/install", { password: secret });
      await q.reload();
      onChanged();
      setNote({ tone: "ok", text: t("fw.installed") });
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    } finally {
      setBusy(false);
    }
  };

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setNote({ tone: "bad", text: t("system.clipFail") });
    }
  };

  return (
    <Card title={<><BrickWallShield size={18} className="icon" aria-hidden="true" /> {t("fw.title")}</>}>
      <State loading={q.loading && !fw} error={q.error} onRetry={q.reload}>
        {fw && (
          <div className="stack">
            <p className="small muted">{t("fw.intro")}</p>
            {note && <Alert tone={note.tone}>{note.text}</Alert>}
            {pending && (
              <Alert tone="warn">
                <span role="status" aria-live="polite">{t("fw.pending", { s: secondsLeft(pending.until, now) })}</span>{" "}
                <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void confirm()}>
                  <Check size={18} aria-hidden="true" />
                  {t("fw.confirm")}
                </button>
              </Alert>
            )}
            {!ready && (
              <div className="stack">
                <Alert tone="warn">{fw.helper.outdated ? t("fw.outdated") : t("fw.setup.body")}</Alert>
                <div className="row">
                  <code className="mono">{fw.install_cmd}</code>
                  <button type="button" className="btn" onClick={() => void copy(fw.install_cmd)}>
                    {copied ? <Check size={18} aria-hidden="true" /> : <Copy size={18} aria-hidden="true" />}
                    {copied ? t("fw.copied") : t("fw.copy")}
                  </button>
                </div>
                <p className="small muted">{t("fw.setup.after")}</p>
                <form
                  className="stack"
                  autoComplete="off"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (pw && !busy && !fw.helper.outdated) void install();
                  }}
                >
                  <h3 className="h3">{t("fw.install.title")}</h3>
                  <Field label={t("fw.install.pw")} hint={t("fw.install.pwHint")}>
                    {(id, d) => <input id={id} aria-describedby={d} type="password" autoComplete="new-password" placeholder={t("fw.install.pwPh")} value={pw} disabled={busy} onChange={(e) => setPw(e.target.value)} />}
                  </Field>
                  <div className="row">
                    <button className="btn btn-primary" disabled={busy || !pw}>
                      <BrickWallShield size={18} aria-hidden="true" />
                      {t("fw.install.go")}
                    </button>
                  </div>
                </form>
              </div>
            )}
            {fw.rustdesk_legacy && <Alert tone="warn">{t("fw.legacy")}</Alert>}
            {ready && fw.helper.pf_enabled === false && <Alert tone="bad">{t("fw.pfoff")}</Alert>}
            {fw.ports.length === 0 ? (
              <EmptyState kind="start" compact icon={ShieldBan} title={t("empty.fw.t")} desc={t("empty.fw.d")} />
            ) : (
              <div className="tbl-wrap">
                <table className="tbl tbl-stack">
                  <caption className="sr">{t("fw.title")}</caption>
                  <thead>
                    <tr>
                      <th scope="col">{t("apps.col.port")}</th>
                      <th scope="col">{t("fw.col.mode")}</th>
                      <th scope="col">{t("apps.col.status")}</th>
                      <th scope="col">{t("system.action")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {fw.ports.map((r) => {
                      const st = ruleState(r.port, ready, fw.helper.active);
                      return (
                        <tr key={r.port}>
                          <td data-label={t("apps.col.port")} className="mono">{r.port}</td>
                          <td data-label={t("fw.col.mode")}>{r.mode === "none" ? t("fw.mode.none") : t("fw.mode.tailnet")}</td>
                          <td data-label={t("apps.col.status")}>
                            <Chip tone={st === "active" ? "ok" : st === "down" ? "bad" : "mute"}>{st === "active" ? t("fw.state.active") : st === "down" ? t("fw.state.down") : t("fw.state.pending")}</Chip>
                          </td>
                          <td data-label={t("system.action")} className="cell-end">
                            <button type="button" className="btn" disabled={!ready || busy} onClick={() => setDel(r.port)}>
                              <Trash2 size={18} aria-hidden="true" />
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
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                if (portNum !== null && !portErr) void apply(portNum, mode, t("fw.applied", { port: portNum }));
              }}
            >
              <h3 className="h3">{t("fw.add.title")}</h3>
              <Field label={t("fw.add.port")} hint={portErr || undefined}>
                {(id, d) => <input id={id} aria-describedby={d} aria-invalid={!!portErr} className="mono" inputMode="numeric" placeholder={t("fw.add.portPh")} value={port} disabled={!ready} onChange={(e) => setPort(e.target.value)} />}
              </Field>
              <Field label={t("fw.add.mode")}>
                {(id) => (
                  <select id={id} value={mode} disabled={!ready} onChange={(e) => setMode(e.target.value as FwMode)}>
                    <option value="tailnet">{t("fw.mode.tailnet")}</option>
                    <option value="none">{t("fw.mode.none")}</option>
                  </select>
                )}
              </Field>
              {mode === "none" && <p className="small muted">{t("fw.add.hintNone", { s: revertFor("none") })}</p>}
              <div className="row">
                <button className="btn btn-primary" disabled={!ready || busy || portNum === null || !!portErr}>
                  <ShieldBan size={18} aria-hidden="true" />
                  {t("fw.add.apply")}
                </button>
              </div>
            </form>
            <p className="small muted">{t("fw.notProven")}</p>
            {ready && (
              <div className="row">
                <button type="button" className="btn btn-danger-ghost" disabled={busy} onClick={() => setUninst(true)}>
                  <Trash2 size={18} aria-hidden="true" />
                  {t("fw.uninstall")}
                </button>
              </div>
            )}
          </div>
        )}
      </State>
      {uninst && (
        <ConfirmDialog
          title={t("fw.uninstall.title")}
          body={t("fw.uninstall.body")}
          word="firewall"
          verb={t("fw.uninstall")}
          onClose={() => setUninst(false)}
          onConfirm={async () => {
            setBusy(true);
            setNote(null);
            try {
              await post("/api/firewall/uninstall", {});
              await q.reload();
              onChanged();
              setNote({ tone: "ok", text: t("fw.uninstalled") });
            } catch (e) {
              setNote({ tone: "bad", text: errText(e) });
            } finally {
              setBusy(false);
              setUninst(false);
            }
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
            await apply(del, "remove", t("fw.removed", { port: del }));
            setDel(null);
          }}
        />
      )}
    </Card>
  );
}
