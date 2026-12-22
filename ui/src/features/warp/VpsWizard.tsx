import { useEffect, useRef, useState } from "react";
import { errText, get, post } from "../../api";
import { currentLang, useT } from "../../i18n";
import { Alert, ConfirmDialog, Field, State } from "../../ui";
import { CopyBlock } from "./CopyBlock";
import { hasResult, vpsProblem, type EgressStatus, type VpsForm, type VpsPending, type VpsScript } from "./egressModel";

interface Props {
  /** Penyiapan yang dilanjutkan; kosong = mulai dari alamat. */
  resume: VpsPending | null;
  taken: string[];
  /** Kunci sudah dibuat; mulai titik ini penyiapan bisa dilanjutkan nanti. */
  onPrepared: () => void;
  /** Selesai: sumber tersimpan. error terisi bila tersimpan tetapi tunnel belum tersambung. */
  onSaved: (id: string, error: string) => void;
  /** Ditutup atau dibuang; penyiapan yang belum dibuang tetap bisa dilanjutkan dari kartu. */
  onClose: () => void;
}

/** Panduan tambah VPS: alamat -> perintah untuk VPS -> tempel baris hasil. Kunci privat tidak pernah sampai ke browser. */
export default function VpsWizard({ resume, taken, onPrepared, onSaved, onClose }: Props) {
  const t = useT();
  const [form, setForm] = useState<VpsForm>(resume ? { id: resume.id, host: resume.host, ssh_port: String(resume.ssh_port) } : { id: "", host: "", ssh_port: "22" });
  const [prepared, setPrepared] = useState(resume?.id ?? "");
  const [step, setStep] = useState<"address" | "run">(resume ? "run" : "address");
  const [script, setScript] = useState<VpsScript | null>(null);
  const [loadErr, setLoadErr] = useState("");
  const [result, setResult] = useState("");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [discard, setDiscard] = useState(false);
  const head = useRef<HTMLHeadingElement>(null);

  const load = async (id: string) => {
    setLoadErr("");
    try {
      setScript(await get<VpsScript>(`/api/egress-vps/${id}?lang=${currentLang()}`));
    } catch (e) {
      setLoadErr(errText(e));
    }
  };

  useEffect(() => {
    if (resume) void load(resume.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    head.current?.focus();
  }, [step]);

  const set = (k: keyof VpsForm, v: string) => {
    setDirty(true);
    setForm((f) => ({ ...f, [k]: v.trim() }));
  };
  const problem = vpsProblem(form, taken);

  const prepare = async () => {
    setBusy("prepare");
    setErr("");
    try {
      await post("/api/egress-vps", { id: form.id, host: form.host, ssh_port: Number(form.ssh_port) });
      setPrepared(form.id);
      onPrepared();
      setScript(null);
      setStep("run");
      await load(form.id);
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy("");
    }
  };

  const finish = async () => {
    setBusy("finish");
    setErr("");
    try {
      await post(`/api/egress-vps/${prepared}/finish`, { result });
      onSaved(prepared, "");
      return;
    } catch (e) {
      const text = errText(e);
      // Sidik jari cocok tetapi tunnel gagal: sumber sudah tersimpan, jadi panduan selesai dan alasannya tampil di kartu.
      const saved = await get<EgressStatus>("/api/egress").then((d) => d.sources.some((s) => s.id === prepared), () => false);
      if (saved) {
        onSaved(prepared, text);
        return;
      }
      setErr(text);
    }
    setBusy("");
  };

  return (
    <div className="stack vps-wizard">
      {step === "address" ? (
        <form className="stack" autoComplete="off" onSubmit={(e) => { e.preventDefault(); if (!problem && !busy) void prepare(); }}>
          <h3 className="h3" ref={head} tabIndex={-1}>{t("vps.s1.title")}</h3>
          <p className="small muted">{t("vps.s1.how")}</p>
          <Field label={t("vps.f.id")} hint={t("vps.f.idHint")}>
            {(id, d) => <input id={id} aria-describedby={d} placeholder={t("egress.f.idPh")} value={form.id} disabled={!!busy || !!prepared} onChange={(e) => set("id", e.target.value)} />}
          </Field>
          <Field label={t("egress.f.host")} hint={t("vps.f.hostHint")}>
            {(id, d) => <input id={id} aria-describedby={d} placeholder="vps.example.com" value={form.host} disabled={!!busy} onChange={(e) => set("host", e.target.value)} />}
          </Field>
          <Field label={t("egress.f.sshPort")}>
            {(id) => <input id={id} inputMode="numeric" placeholder="22" value={form.ssh_port} disabled={!!busy} onChange={(e) => set("ssh_port", e.target.value)} />}
          </Field>
          {problem && dirty && <p className="small" role="alert">{t(problem === "taken" ? "vps.p.taken" : `egress.p.${problem}`)}</p>}
          {err && <Alert>{err}</Alert>}
          <div className="row">
            <button className="btn btn-primary" disabled={!!busy || !!problem}>{busy === "prepare" ? t("vps.s1.busy") : t("vps.s1.go")}</button>
            <button type="button" className="btn" disabled={!!busy} onClick={() => (prepared ? setStep("run") : onClose())}>{t("egress.cancel")}</button>
          </div>
        </form>
      ) : (
        <form className="stack" autoComplete="off" onSubmit={(e) => { e.preventDefault(); if (hasResult(result) && !busy) void finish(); }}>
          <h3 className="h3" ref={head} tabIndex={-1}>{t("vps.s2.title", { id: prepared, host: form.host })}</h3>
          <p className="small muted">{t("vps.s2.how")}</p>
          <State loading={!script && !loadErr} error={loadErr} onRetry={() => void load(prepared)}>
            {script && <CopyBlock label={t("vps.s2.label")} text={script.setup} button={t("vps.s2.copy")} primary={!hasResult(result)} />}
          </State>
          <h3 className="h3">{t("vps.s3.title")}</h3>
          <Field label={t("vps.s3.label")} hint={t("vps.s3.hint")}>
            {(id, d) => <textarea id={id} aria-describedby={d} className="mono vps-result" spellCheck={false} placeholder="MACPANEL-PROXY v1 user=... port=... hostkey=SHA256:..." value={result} disabled={!!busy} onChange={(e) => setResult(e.target.value)} />}
          </Field>
          {result.trim() !== "" && !hasResult(result) && <p className="small" role="alert">{t("vps.p.result")}</p>}
          {err && <Alert>{err}</Alert>}
          {busy === "finish" && <p className="small muted" role="status">{t("vps.s3.wait")}</p>}
          <div className="row">
            <button className={`btn ${hasResult(result) ? "btn-primary" : ""}`} disabled={!!busy || !hasResult(result)}>{busy === "finish" ? t("vps.s3.busy") : t("vps.s3.go")}</button>
            <button type="button" className="btn" disabled={!!busy} onClick={() => { setErr(""); setStep("address"); }}>{t("vps.edit")}</button>
            <button type="button" className="btn" disabled={!!busy} onClick={onClose}>{t("vps.later")}</button>
            <button type="button" className="btn btn-danger-ghost" disabled={!!busy} onClick={() => setDiscard(true)}>{t("vps.discard")}</button>
          </div>
          {script && (
            <details className="vps-undo">
              <summary>{t("vps.undo.title")}</summary>
              <div className="stack">
                <p className="small muted">{t("vps.undo.how")}</p>
                <CopyBlock label={t("vps.undo.label")} text={script.undo} button={t("vps.undo.copy")} />
              </div>
            </details>
          )}
        </form>
      )}
      {discard && (
        <ConfirmDialog
          title={t("vps.discard.title", { id: prepared })}
          body={<p>{t("vps.discard.body")}</p>}
          word={prepared}
          verb={t("vps.discard")}
          onClose={() => setDiscard(false)}
          onConfirm={async () => {
            await post(`/api/egress-vps/${prepared}/cancel`, {});
            onClose();
          }}
        />
      )}
    </div>
  );
}
