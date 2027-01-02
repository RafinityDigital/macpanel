import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { errText, get, post } from "../../api";
import { currentLang, useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { fmtBytes } from "../../lib";
import { Alert, FormEnd, Modal, Send, State, useLoad } from "../../ui";
import { jobFail } from "../manage/text";
import { installJob, installPath, PARTS, type Part } from "./model";

// RefreshCw icon: check again after clearing what is in the way.

/** GET /api/setup/plan/{part}: `macpanel setup plan`. Bytes are null when Homebrew cannot tell. */
export interface Plan {
  label: string;
  ready: boolean;
  installed: boolean;
  download: number | null;
  packages: number;
  disk: number | null;
  free: number;
  port: number | null;
  data: "new" | "kept" | null;
  online: boolean;
  blocks: { code: string; text: string }[];
}

/** Before installing: download size, disk space, port, and what is in the way. `onEnd` is called when the job ends, whether it worked or not. */
export default function InstallDialog({ part, onClose, onEnd }: { part: Part; onClose: () => void; onEnd?: (n: { tone: "ok" | "bad"; text: string }) => void }) {
  const t = useT();
  const q = useLoad(() => get<Plan>(`/api/setup/plan/${part}?lang=${currentLang()}`));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const p = q.data;
  const name = p?.label ?? PARTS[part];
  const blocked = !!p && (p.ready || p.blocks.length > 0);
  const size = (n: number | null) => (n == null ? t("setup.in.unknown") : fmtBytes(n));
  const go = async () => {
    setBusy(true);
    setErr("");
    try {
      const r = await post<{ job: number }>(installPath(part), { lang: currentLang() });
      trackJob(r.job, installJob(part), (j) => onEnd?.(j.status === "ok" ? { tone: "ok", text: t(part === "mise" ? "setup.in.doneMise" : "setup.in.done", { name }) } : { tone: "bad", text: jobFail(j.output, t("setup.in.failed", { name })) }));
      onClose();
    } catch (x) {
      setErr(errText(x));
      setBusy(false);
    }
  };

  return (
    <Modal title={t("setup.in.title", { name })} onClose={onClose}>
      <div className="stack">
        {q.loading && !p && <p className="small muted">{t("setup.in.reading")}</p>}
        <State loading={q.loading && !p} error={q.error} stale={!!p} onRetry={q.reload}>
          {p && !p.ready && (
            <dl className="kv">
              <div>
                <dt>{t("setup.in.download")}</dt>
                <dd>{p.installed ? t("setup.in.have") : p.download == null ? t("setup.in.unknown") : t("setup.in.size", { size: size(p.download), n: p.packages })}</dd>
              </div>
              {!p.installed && (
                <div>
                  <dt>{t("setup.in.disk")}</dt>
                  <dd>{t("setup.in.space", { need: size(p.disk), free: size(p.free) })}</dd>
                </div>
              )}
              {p.port != null && (
                <div>
                  <dt>{t("setup.in.port")}</dt>
                  <dd>{t("setup.in.portText", { port: p.port })}</dd>
                </div>
              )}
              {p.data && (
                <div>
                  <dt>{t("setup.in.data")}</dt>
                  <dd>{t(`setup.in.data.${p.data}`)}</dd>
                </div>
              )}
            </dl>
          )}
          {p?.ready && <Alert tone="ok">{t("setup.in.ready", { name })}</Alert>}
          {p && !p.ready && !p.online && <Alert tone="warn">{t("setup.in.offline")}</Alert>}
          {p?.blocks.map((b) => <Alert key={b.code} tone="warn">{b.text.replace(/^./, (c) => c.toUpperCase())}.</Alert>)}
        </State>
        {!blocked && <p className="small muted">{t("setup.in.background")}</p>}
        {err && <Alert>{err}</Alert>}
        {p?.ready ? <div className="row-end"><button type="button" className="btn" onClick={onClose}>{t("common.close")}</button></div> : <FormEnd why={blocked ? t("form.above") : q.loading && !p && t("state.loading")} ready={t(p?.online ? "src.lv.can" : "setup.in.try")}>
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          {p && (p.blocks.length > 0 || !p.online) && (
            <button type="button" className="btn" disabled={q.loading} onClick={() => void q.reload()}>
              <RefreshCw size={16} aria-hidden="true" />
              {q.loading ? t("setup.checking") : t("setup.again")}
            </button>
          )}
          <Send type="button" busy={busy} onClick={() => void go()}>{busy ? t("setup.in.starting") : t("setup.in.go", { name: PARTS[part] })}</Send>
        </FormEnd>}
      </div>
    </Modal>
  );
}
