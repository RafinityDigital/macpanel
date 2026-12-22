import { useState } from "react";
import { post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Field } from "../../ui";
import AccountForm from "./AccountForm";
import VpsWizard from "./VpsWizard";
import { WarpInstall } from "./WarpDetail";
import { addBody, addProblem, EMPTY_FORM, type AddForm, type AddKind, type EgressStatus, type VpsPending } from "./egressModel";
import type { WarpStatus } from "./model";
import { useAct, type Note } from "./useAct";

interface Props {
  w: WarpStatus;
  e: EgressStatus;
  /** Penyiapan VPS yang dilanjutkan; kosong = mulai dari memilih jenis. */
  resume: VpsPending | null;
  reload: () => Promise<unknown>;
  onClose: (n?: Note) => void;
}

/** Satu tempat untuk menambah koneksi jenis apa pun, termasuk memasang WARP bila belum ada. */
export default function AddConnection({ w, e, resume, reload, onClose }: Props) {
  const t = useT();
  const { busy, note, act } = useAct(reload);
  const [kind, setKind] = useState<AddKind | "warp" | "proxy">(resume ? "ssh" : "proxy");
  const [form, setForm] = useState<AddForm>(EMPTY_FORM);
  const [dirty, setDirty] = useState(false);
  const [manual, setManual] = useState(false);
  const [prepared, setPrepared] = useState(false); // panduan VPS sudah lewat langkah alamat: jenis tidak bisa diganti lagi
  const problem = addProblem(form);
  const set = (k: keyof AddForm, v: string) => {
    setDirty(true);
    setForm((f) => ({ ...f, [k]: v }));
  };
  const submit = async () => {
    const body = addBody(form);
    setForm((f) => ({ ...f, password: "" }));
    if (await act("add", () => post("/api/egress/sources", body))) onClose({ tone: "ok", text: t("egress.added") });
  };

  return (
    <div className="stack px-add">
      {!resume && !prepared && (
        <>
          <Field label={t("egress.f.kind")}>
            {(id) => (
              <select id={id} value={kind} disabled={!!busy} onChange={(ev) => {
                const k = ev.target.value as AddKind | "warp" | "proxy";
                setDirty(false);
                setKind(k);
                setForm({ ...EMPTY_FORM, kind: k === "warp" || k === "proxy" ? "tor" : k });
              }}>
                <option value="proxy">{t("egress.k.proxy")}</option>
                <option value="tor">{t("egress.k.tor")}</option>
                <option value="ssh">{t("egress.k.ssh")}</option>
                <option value="custom">{t("egress.k.custom")}</option>
                {!w.installed && <option value="warp">{t("egress.k.warp")}</option>}
              </select>
            )}
          </Field>
          {kind === "ssh" && (
            <div className="seg vps-mode" role="group" aria-label={t("vps.mode")}>
              <button type="button" aria-pressed={!manual} className={manual ? "" : "on"} onClick={() => setManual(false)}>{t("vps.mode.guided")}</button>
              <button type="button" aria-pressed={manual} className={manual ? "on" : ""} onClick={() => setManual(true)}>{t("vps.mode.manual")}</button>
            </div>
          )}
        </>
      )}
      {kind === "warp" ? (
        <WarpInstall reload={reload} onClose={onClose} />
      ) : kind === "proxy" ? (
        <AccountForm taken={e.sources.map((s) => s.id)} onClose={onClose} />
      ) : kind === "ssh" && !manual ? (
        <VpsWizard resume={resume} taken={e.sources.map((s) => s.id)} onPrepared={() => setPrepared(true)} onSaved={(id, error) => onClose(error ? { tone: "bad", text: error } : { tone: "ok", text: t("vps.saved", { id }) })} onClose={() => onClose()} />
      ) : (
        <form className="stack" autoComplete="off" onSubmit={(ev) => { ev.preventDefault(); if (!problem && !busy) void submit(); }}>
          <Field label={t("egress.f.id")} hint={t("egress.f.idHint")}>
            {(id, d) => <input id={id} aria-describedby={d} placeholder={t("egress.f.idPh")} value={form.id} onChange={(ev) => set("id", ev.target.value)} />}
          </Field>
          {kind === "ssh" && (
            <>
              <p className="small muted">{t("egress.ssh.how")}</p>
              <Field label={t("egress.f.host")}>{(id) => <input id={id} placeholder="vps.example.com" value={form.host} onChange={(ev) => set("host", ev.target.value)} />}</Field>
              <Field label={t("egress.f.sshUser")}>{(id) => <input id={id} placeholder="tunnel" value={form.user} onChange={(ev) => set("user", ev.target.value)} />}</Field>
              <Field label={t("egress.f.sshPort")}>{(id) => <input id={id} inputMode="numeric" placeholder="22" value={form.ssh_port} onChange={(ev) => set("ssh_port", ev.target.value)} />}</Field>
              <Field label={t("egress.f.key")} hint={t("egress.f.keyHint")}>{(id, d) => <input id={id} aria-describedby={d} className="mono" placeholder="/path/to/.ssh/vps_tunnel" value={form.key} onChange={(ev) => set("key", ev.target.value)} />}</Field>
              <Field label={t("egress.f.fp")} hint={t("egress.f.fpHint")}>{(id, d) => <input id={id} aria-describedby={d} className="mono" placeholder="SHA256:..." value={form.fingerprint} onChange={(ev) => set("fingerprint", ev.target.value.trim())} />}</Field>
            </>
          )}
          {kind === "custom" && (
            <>
              <Field label={t("egress.f.scheme")}>
                {(id) => (
                  <select id={id} value={form.scheme} onChange={(ev) => set("scheme", ev.target.value)}>
                    <option value="http">HTTP</option>
                    <option value="https">HTTPS</option>
                    <option value="socks5">SOCKS5</option>
                  </select>
                )}
              </Field>
              <Field label={t("egress.f.host")}>{(id) => <input id={id} placeholder="proxy.example.com" value={form.host} onChange={(ev) => set("host", ev.target.value)} />}</Field>
              <Field label={t("egress.f.upPort")}>{(id) => <input id={id} inputMode="numeric" placeholder="3128" value={form.up_port} onChange={(ev) => set("up_port", ev.target.value)} />}</Field>
              <Field label={t("egress.f.loginUser")} hint={t("egress.f.loginHint")}>{(id, d) => <input id={id} aria-describedby={d} placeholder={t("egress.f.loginUserPh")} value={form.user} onChange={(ev) => set("user", ev.target.value)} />}</Field>
              <Field label={t("egress.f.loginPw")}>{(id) => <input id={id} type="password" autoComplete="new-password" placeholder={t("egress.f.loginPwPh")} value={form.password} onChange={(ev) => set("password", ev.target.value)} />}</Field>
              <p className="small muted">{t("proxy.freeNote")}</p>
            </>
          )}
          {kind === "tor" && <p className="small muted">{t("egress.tor.how")}</p>}
          {problem && dirty && <p className="small" role="alert">{t(`egress.p.${problem}`)}</p>}
          {note && <Alert tone={note.tone}>{note.text}</Alert>}
          <div className="row">
            <button className="btn btn-primary" disabled={!!busy || !!problem}>{busy ? t("egress.adding") : t("egress.addGo")}</button>
            <button type="button" className="btn" disabled={!!busy} onClick={() => onClose()}>{t("egress.cancel")}</button>
          </div>
        </form>
      )}
    </div>
  );
}
