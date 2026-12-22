import { useState } from "react";
import { Download, FlaskConical, Play, Plug, PlugZap, Plus, Route, Square, Trash2 } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Chip, ConfirmDialog, Field, sentence, State, usePoll } from "../../ui";
import { refreshAll } from "../../refresh";
import { UndoCommand } from "./CopyBlock";
import SourceFacts from "./SourceFacts";
import VpsWizard from "./VpsWizard";
import { addBody, addProblem, canRemove, canStartStop, canUse, EMPTY_FORM, liveState, type AddForm, type AddKind, type EgressSource, type EgressStatus, type EgressTest, type VpsPending } from "./egressModel";

type Note = { tone: "ok" | "bad"; text: string } | null;

// Ikon: Route = sumber/jalur keluar, Play/Square = jalankan/hentikan, FlaskConical = uji, Plus = tambah, Download = pasang paket, Trash2 = hapus.

const TONE = { ready: "ok", starting: "warn", connecting: "warn", stopped: "mute", missing: "bad", failing: "bad" } as const;

export default function EgressSection() {
  const t = useT();
  const q = usePoll(() => get<EgressStatus>("/api/egress"), 10000);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState("");
  const [test, setTest] = useState<EgressTest | null>(null);
  const [form, setForm] = useState<AddForm>(EMPTY_FORM);
  const [adding, setAdding] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [delSrc, setDelSrc] = useState<EgressSource | null>(null);
  const [manual, setManual] = useState(false);
  const [resume, setResume] = useState<VpsPending | null>(null);
  const [prepared, setPrepared] = useState(false); // panduan VPS sudah lewat langkah alamat: jenis sumber tidak bisa diganti lagi
  const d = q.data;

  const act = async (key: string, run: () => Promise<unknown>, okText: string) => {
    setBusy(key);
    setNote(null);
    try {
      await run();
      await q.reload();
      setNote({ tone: "ok", text: okText });
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    } finally {
      setBusy("");
    }
  };

  const sourceName = (s: EgressSource) => (s.kind === "warp" ? "Cloudflare WARP" : s.kind === "tor" ? "Tor" : s.id);
  const detail = (s: EgressSource) => {
    if (s.kind === "warp") return t("egress.d.warp", { port: s.port });
    if (s.kind === "tor") return t("egress.d.tor", { port: s.port });
    if (s.kind === "ssh") return t("egress.d.ssh", { user: s.user ?? "", host: s.host ?? "", port: s.ssh_port ?? 22 });
    return t(s.login ? "egress.d.customLogin" : "egress.d.custom", { scheme: s.scheme ?? "", host: s.host ?? "", port: s.up_port ?? 0 });
  };

  const submit = () =>
    act("add", async () => {
      const body = addBody(form);
      setForm((f) => ({ ...f, password: "" }));
      await post("/api/egress/sources", body);
      closeAdd();
    }, t("egress.added"));

  const closeAdd = () => {
    setAdding(false);
    setManual(false);
    setResume(null);
    setPrepared(false);
    setDirty(false);
    setForm(EMPTY_FORM);
  };
  const guided = form.kind === "ssh" && !manual;
  const vpsSaved = (id: string, error: string) => {
    closeAdd();
    setNote(error ? { tone: "bad", text: error } : { tone: "ok", text: t("vps.saved", { id }) });
    void q.reload();
  };

  const problem = addProblem(form);
  const set = (k: keyof AddForm, v: string) => {
    setDirty(true);
    setForm((f) => ({ ...f, [k]: v }));
  };

  return (
    <Card title={<span className="with-icon"><Route size={18} aria-hidden="true" /> {t("egress.title")}</span>}>
      <State loading={q.loading && !d} error={q.error} onRetry={q.reload} skeleton="cards">
        <div className="stack">
          <p className="small muted">{t("egress.intro")}</p>
          {note && <Alert tone={note.tone === "ok" ? "ok" : "bad"}>{note.text}</Alert>}
          <ul className="list">
            {(d?.sources ?? []).map((s) => {
              // Dua hal terpisah: keadaan sumber (Tersambung/Terputus untuk WARP, Siap/Berhenti untuk lainnya) dan apakah ia sumber yang dipakai.
              const st = liveState(s);
              const used = s.id === (d?.active ?? "warp");
              const warp = s.kind === "warp";
              return (
                <li key={s.id} className="list-row">
                  <span className="stack">
                    <strong>{sourceName(s)}</strong>
                    <span className="small muted">{detail(s)}</span>
                    {st === "starting" && <span className="small muted">{t("egress.starting", { pct: s.progress ?? 0 })}</span>}
                    {st === "missing" && <span className="small muted">{t(s.kind === "tor" ? "egress.missing.tor" : "egress.missing.custom")}</span>}
                    {st === "failing" && <span className="small vps-why">{sentence(t(`err.vps.why_${s.why}`))}</span>}
                    {used && st !== "missing" && !s.alive && <span className="small muted">{t(warp ? "egress.usedDown.warp" : "egress.activeDown")}</span>}
                  </span>
                  <span className="row">
                    {used && <Chip tone={s.alive ? "ok" : "warn"}>{t("egress.state.used")}</Chip>}
                    <Chip tone={TONE[st]}>{t(warp && (st === "ready" || st === "stopped") ? `egress.warp.${st}` : `egress.state.${st}`)}</Chip>
                    {warp && st !== "missing" && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={!!busy}
                        onClick={() =>
                          void act(
                            "warp-conn",
                            async () => {
                              await post(s.alive ? "/api/warp/disconnect" : "/api/warp/connect", {});
                              void refreshAll(); // kartu Cloudflare WARP di bawah ikut segar
                            },
                            t(s.alive ? "egress.warp.disconnected" : "egress.warp.connected"),
                          )
                        }
                      >
                        {s.alive ? <PlugZap size={16} aria-hidden="true" /> : <Plug size={16} aria-hidden="true" />}
                        {busy === "warp-conn" ? t("egress.warp.working") : s.alive ? t("egress.warp.disconnect") : t("egress.warp.connect")}
                      </button>
                    )}
                    {st === "missing" && (
                      <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => void act(`tool-${s.id}`, () => post("/api/egress/install-tool", { kind: s.kind }), t("egress.toolInstalled"))}>
                        <Download size={16} aria-hidden="true" />
                        {busy === `tool-${s.id}` ? t("egress.installing") : t("egress.install")}
                      </button>
                    )}
                    {canStartStop(s) && (
                      <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => void act(`ss-${s.id}`, () => post(`/api/egress/${s.id}/${s.running ? "stop" : "start"}`, {}), t(s.running ? "egress.stopped" : "egress.started"))}>
                        {s.running ? <Square size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
                        {s.running ? t("egress.stop") : t("egress.start")}
                      </button>
                    )}
                    <button type="button" className="btn btn-sm" disabled={!!busy || !s.alive} onClick={() => void act(`test-${s.id}`, async () => setTest(await post<EgressTest>(`/api/egress/${s.id}/test`, {})), t("egress.tested"))}>
                      <FlaskConical size={16} aria-hidden="true" />
                      {t("egress.test")}
                    </button>
                    {!used && (
                      <button type="button" className="btn btn-sm btn-primary" disabled={!!busy || !canUse(s, d?.active ?? "warp")} onClick={() => void act(`use-${s.id}`, () => post(`/api/egress/${s.id}/use`, {}), t("egress.used", { name: sourceName(s) }))}>
                        {t("egress.use")}
                      </button>
                    )}
                    {canRemove(s, d?.active ?? "warp") && (
                      <button type="button" className="btn btn-sm btn-danger-ghost" aria-label={t("egress.remove")} disabled={!!busy} onClick={() => setDelSrc(s)}>
                        <Trash2 size={16} aria-hidden="true" />
                      </button>
                    )}
                  </span>
                  <SourceFacts s={s} />
                </li>
              );
            })}
          </ul>

          {test && (
            <Alert tone={test.different ? "ok" : "warn"}>
              {t(test.different ? "egress.test.diff" : "egress.test.same", { id: test.id, via: test.via, direct: test.direct })}
              {test.is_tor === true && ` ${t("egress.test.isTor")}`}
              {test.is_tor === false && ` ${t("egress.test.notTor")}`}
            </Alert>
          )}
          <p className="small muted">{t("egress.scope")}</p>

          {!adding && (d?.pending ?? []).map((p) => (
            <div key={p.id} className="row vps-pending">
              <span className="small">{t("vps.pending", { id: p.id, host: p.host })}</span>
              <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => { setNote(null); setResume(p); setForm({ ...EMPTY_FORM, kind: "ssh" }); setAdding(true); }}>{t("vps.resume")}</button>
            </div>
          ))}
          {!adding && (
            <div className="row">
              <button type="button" className="btn" disabled={!!busy} onClick={() => { setNote(null); setAdding(true); }}>
                <Plus size={18} aria-hidden="true" />
                {t("egress.add")}
              </button>
            </div>
          )}
          {adding && !resume && !prepared && (
            <div className="stack">
              <Field label={t("egress.f.kind")}>
                {(id) => (
                  <select id={id} value={form.kind} disabled={!!busy} onChange={(e) => {
                    setDirty(false);
                    setForm({ ...EMPTY_FORM, kind: e.target.value as AddKind });
                  }}>
                    <option value="tor">{t("egress.k.tor")}</option>
                    <option value="ssh">{t("egress.k.ssh")}</option>
                    <option value="custom">{t("egress.k.custom")}</option>
                  </select>
                )}
              </Field>
              {form.kind === "ssh" && (
                <div className="seg vps-mode" role="group" aria-label={t("vps.mode")}>
                  <button type="button" aria-pressed={!manual} className={manual ? "" : "on"} onClick={() => setManual(false)}>{t("vps.mode.guided")}</button>
                  <button type="button" aria-pressed={manual} className={manual ? "on" : ""} onClick={() => setManual(true)}>{t("vps.mode.manual")}</button>
                </div>
              )}
            </div>
          )}
          {adding && guided && <VpsWizard resume={resume} taken={(d?.sources ?? []).map((s) => s.id)} onPrepared={() => setPrepared(true)} onSaved={vpsSaved} onClose={() => { closeAdd(); void q.reload(); }} />}
          {adding && !guided && (
            <form className="stack" autoComplete="off" onSubmit={(e) => { e.preventDefault(); if (!problem && !busy) void submit(); }}>
              <Field label={t("egress.f.id")} hint={t("egress.f.idHint")}>
                {(id, dd) => <input id={id} aria-describedby={dd} placeholder={t("egress.f.idPh")} value={form.id} onChange={(e) => set("id", e.target.value)} />}
              </Field>
              {form.kind === "ssh" && (
                <>
                  <p className="small muted">{t("egress.ssh.how")}</p>
                  <Field label={t("egress.f.host")}>{(id) => <input id={id} placeholder="vps.example.com" value={form.host} onChange={(e) => set("host", e.target.value)} />}</Field>
                  <Field label={t("egress.f.sshUser")}>{(id) => <input id={id} placeholder="tunnel" value={form.user} onChange={(e) => set("user", e.target.value)} />}</Field>
                  <Field label={t("egress.f.sshPort")}>{(id) => <input id={id} inputMode="numeric" placeholder="22" value={form.ssh_port} onChange={(e) => set("ssh_port", e.target.value)} />}</Field>
                  <Field label={t("egress.f.key")} hint={t("egress.f.keyHint")}>{(id, dd) => <input id={id} aria-describedby={dd} className="mono" placeholder="/path/to/.ssh/vps_tunnel" value={form.key} onChange={(e) => set("key", e.target.value)} />}</Field>
                  <Field label={t("egress.f.fp")} hint={t("egress.f.fpHint")}>{(id, dd) => <input id={id} aria-describedby={dd} className="mono" placeholder="SHA256:..." value={form.fingerprint} onChange={(e) => set("fingerprint", e.target.value.trim())} />}</Field>
                </>
              )}
              {form.kind === "custom" && (
                <>
                  <Field label={t("egress.f.scheme")}>
                    {(id) => (
                      <select id={id} value={form.scheme} onChange={(e) => set("scheme", e.target.value)}>
                        <option value="http">HTTP</option>
                        <option value="https">HTTPS</option>
                        <option value="socks5">SOCKS5</option>
                      </select>
                    )}
                  </Field>
                  <Field label={t("egress.f.host")}>{(id) => <input id={id} placeholder="proxy.example.com" value={form.host} onChange={(e) => set("host", e.target.value)} />}</Field>
                  <Field label={t("egress.f.upPort")}>{(id) => <input id={id} inputMode="numeric" placeholder="3128" value={form.up_port} onChange={(e) => set("up_port", e.target.value)} />}</Field>
                  <Field label={t("egress.f.loginUser")} hint={t("egress.f.loginHint")}>{(id, dd) => <input id={id} aria-describedby={dd} placeholder={t("egress.f.loginUserPh")} value={form.user} onChange={(e) => set("user", e.target.value)} />}</Field>
                  <Field label={t("egress.f.loginPw")}>{(id) => <input id={id} type="password" autoComplete="new-password" placeholder={t("egress.f.loginPwPh")} value={form.password} onChange={(e) => set("password", e.target.value)} />}</Field>
                </>
              )}
              {form.kind === "tor" && <p className="small muted">{t("egress.tor.how")}</p>}
              {problem && dirty && <p className="small" role="alert">{t(`egress.p.${problem}`)}</p>}
              <div className="row">
                <button className="btn btn-primary" disabled={!!busy || !!problem}>{busy === "add" ? t("egress.adding") : t("egress.addGo")}</button>
                <button type="button" className="btn" disabled={!!busy} onClick={closeAdd}>{t("egress.cancel")}</button>
              </div>
            </form>
          )}
        </div>
      </State>
      {delSrc && (
        <ConfirmDialog
          title={t("egress.del.title", { name: sourceName(delSrc) })}
          body={
            delSrc.managed ? (
              <div className="stack">
                <p>{t("vps.del.body")}</p>
                <UndoCommand id={delSrc.id} />
              </div>
            ) : (
              <p>{t("egress.del.body")}</p>
            )
          }
          word={delSrc.id}
          verb={t("egress.remove")}
          onClose={() => setDelSrc(null)}
          onConfirm={async () => {
            const s = delSrc;
            setDelSrc(null);
            await act(`rm-${s.id}`, () => post(`/api/egress/${s.id}/remove`, {}), t("egress.removed"));
          }}
        />
      )}
    </Card>
  );
}
