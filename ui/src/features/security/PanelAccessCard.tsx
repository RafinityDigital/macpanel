import { useState } from "react";
import { Lock } from "lucide-react";
import { errText, get, post } from "../../api";
import { Alert, Card, Chip, EmptyState, Modal, State, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { errMsg } from "../../serverText";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { OK_MS, useExpire } from "../ui/useExpire";
import { applyBlock, changed, initialPick, selectedIPs, type PanelAccess, type TailDevice } from "./model";

type Entry = { d: TailDevice; o?: undefined } | { o: PanelAccess["others"][number]; d?: undefined };
const entryText = (e: Entry) => (e.d ? `${e.d.name} ${e.d.os} ${e.d.ips.join(" ")}` : `${e.o.ip} ${e.o.comment}`);

/** Devices allowed to open the panel (nginx allowlist). Admin only; changes need step-up verification and are tested by nginx before they take effect. */
export default function PanelAccessCard() {
  const t = useT();
  const q = useLoad(() => get<PanelAccess>("/api/security/panel-access"));
  const pa = q.data;
  // Only what the user changed is stored; the rest is read from the server data. The choices used to be copied through useEffect every time data arrived, so a
  // checkmark made before the effect ran, or before "Reload", was silently lost.
  const [edits, setEdits] = useState<Record<string, boolean>>({});
  const [confirm, setConfirm] = useState(false);
  const [msg, setMsg] = useState("");
  useExpire(msg, () => setMsg(""), OK_MS);
  const all: Entry[] = [...(pa?.devices ?? []).map((d) => ({ d })), ...(pa?.others ?? []).map((o) => ({ o }))];
  const lv = useListView(all, entryText);
  const base = pa ? initialPick(pa.devices) : new Set<string>();
  const picked = new Set((pa?.devices ?? []).map((d) => d.name).filter((n) => edits[`d:${n}`] ?? base.has(n)));
  const others = (pa?.others ?? []).map((o) => o.ip).filter((ip) => edits[`o:${ip}`] ?? true);

  const mode = pa?.mode;
  const editable = !!pa && mode !== "unknown" && !pa.tailnet_error;
  const block = pa ? applyBlock(pa, picked, others) : "";
  const dirty = !!pa && (mode === "tailnet" || changed(pa, picked, others));
  const set = (key: string, was: boolean) => setEdits((cur) => ({ ...cur, [key]: !(cur[key] ?? was) }));
  const toggle = (name: string) => set(`d:${name}`, base.has(name));
  const toggleOther = (ip: string) => set(`o:${ip}`, true);
  const reset = () => setEdits({});
  const status = mode === "devices" ? <Chip tone="ok">{t("sec.pa.on")}</Chip> : mode === "tailnet" ? <Chip tone="mute">{t("sec.pa.off")}</Chip> : mode ? <Chip tone="warn">{t("sec.pa.unknown")}</Chip> : undefined;

  return (
    <Card title={t("sec.pa.title")} action={status}>
      <State loading={q.loading && !pa} error={q.error} stale={!!pa} onRetry={q.reload}>
        {pa && (
          <div className="stack">
            <p className="small muted">{t("sec.pa.help", { host: pa.host })}</p>
            {msg && <Alert tone="ok">{msg}</Alert>}
            {mode === "tailnet" && !pa.no_tailscale && <Alert tone="warn">{t("sec.pa.offNote")}</Alert>}
            {mode === "unknown" && <Alert tone="warn">{t("sec.pa.unknownNote")}</Alert>}
            {pa.no_tailscale ? (
              <EmptyState compact kind="off" title={t("empty.notailscale.t")} desc={t("empty.notailscale.d")} action={{ label: t("empty.notailscale.a"), href: "#/sistem/tailscale" }} />
            ) : (
              pa.tailnet_error && <Alert>{t("sec.pa.tailnetErr", { err: errMsg(pa.tailnet_error) })}</Alert>
            )}
            {pa.custom > 0 && editable && <Alert tone="warn">{t("sec.pa.custom", { n: pa.custom })}</Alert>}
            {pa.devices.length > 0 && <ListSearch lv={lv} label={t("sec.pa.search")} hint={t("sec.pa.searchHint")} minItems={11} />}
            {lv.filteredCount === 0 && lv.searching && <ListEmpty lv={lv} compact />}
            {pa.devices.length > 0 && (
              <fieldset className="sec-fs" disabled={!editable}>
                <legend className="sr">{t("sec.pa.legend")}</legend>
                <ul className="list">
                  {lv.view.rows.map(({ d, o }) => d ? (
                    <DeviceRow key={d.name + d.ips[0]} d={d} on={d.self || picked.has(d.name)} onToggle={() => toggle(d.name)} />
                  ) : (
                    <li key={o.ip} className="list-row sec-pick">
                      <label className="check">
                        <input type="checkbox" checked={others.includes(o.ip)} onChange={() => toggleOther(o.ip)} />
                        <span className="stack-tight">
                          <span className="sec-name">
                            <span className="mono">{o.ip}</span>
                            <Chip tone="warn">{t("sec.pa.notInTailnet")}</Chip>
                          </span>
                          <span className="small muted">{o.comment || t("sec.pa.otherHint")}</span>
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
              </fieldset>
            )}
            <Pager lv={lv} />
            <p className="small muted">{t("sec.pa.always")}</p>
            {editable && (
              <div className="sec-foot">
                <p id="sec-pa-state" className="small muted" role="status" aria-live="polite">{block || (dirty ? t("sec.pa.dirty", { n: pa.devices.filter((d) => !d.self && picked.has(d.name)).length + others.length }) : t("sec.pa.clean"))}</p>
                <div className="row-end">
                  {mode === "devices" && dirty && <button type="button" className="btn" onClick={reset}>{t("sec.pa.reset")}</button>}
                  <button type="button" className="btn btn-primary" aria-describedby="sec-pa-state" disabled={!!block || !dirty} onClick={() => setConfirm(true)}>
                    {mode === "tailnet" ? t("sec.pa.enable") : t("sec.pa.save")}
                  </button>
                </div>
              </div>
            )}
            {pa.backups > 0 && <p className="small muted">{t("sec.pa.backups", { n: pa.backups })}</p>}
          </div>
        )}
      </State>
      {confirm && pa && (
        <ApplyDialog
          pa={pa}
          names={pa.devices.filter((d) => d.self || picked.has(d.name)).map((d) => (d.self ? `${d.name} (${t("sec.pa.self")})` : d.name)).concat(others)}
          ips={selectedIPs(pa.devices, picked, others)}
          onClose={() => setConfirm(false)}
          onDone={() => {
            setMsg(mode === "tailnet" ? t("sec.pa.enabled") : t("sec.pa.saved"));
            void q.reload().then(reset); // once the new data has arrived, so that the checkmarks do not flicker back to the old state
          }}
        />
      )}
    </Card>
  );
}

function DeviceRow({ d, on, onToggle }: { d: TailDevice; on: boolean; onToggle: () => void }) {
  const t = useT();
  return (
    <li className="list-row sec-pick">
      <label className={`check${d.self ? " sec-fixed" : ""}`}>
        {d.self ? <span className="sec-lock" title={t("sec.pa.alwaysOne")}><Lock size={18} aria-hidden="true" /><span className="sr">{t("sec.pa.alwaysOne")}</span></span> : <input type="checkbox" checked={on} onChange={onToggle} />}
        <span className="stack-tight">
          <span className="sec-name">
            <span className="sec-dev">{d.name}</span>
            {d.self && <Chip tone="info">{t("sec.pa.self")}</Chip>}
            {d.client && !d.self && <Chip tone="info">{t("sec.thisDevice")}</Chip>}
            {d.partial && <Chip tone="warn">{t("sec.pa.partial")}</Chip>}
          </span>
          <span className="small muted">
            {[d.os || null, d.online ? t("sec.pa.online") : t("sec.pa.offline")].filter(Boolean).join(" · ")}
            {" · "}
            <span className="mono">{d.ips.join(", ")}</span>
          </span>
        </span>
      </label>
    </li>
  );
}

function ApplyDialog({ pa, names, ips, onClose, onDone }: { pa: PanelAccess; names: string[]; ips: string[]; onClose: () => void; onDone: () => void }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const enable = pa.mode === "tailnet";
  const go = async () => {
    setBusy(true);
    setErr("");
    try {
      await post("/api/security/panel-access", { ips, sha: pa.sha, enable });
      onDone();
      onClose();
    } catch (e) {
      setErr(errText(e));
      setBusy(false);
    }
  };
  return (
    <Modal title={enable ? t("sec.pa.enableTitle") : t("sec.pa.saveTitle")} onClose={onClose}>
      <div className="stack">
        <p>{t("sec.pa.confirmBody", { host: pa.host })}</p>
        <ul className="sec-names">
          {names.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
        <p className="small muted">{t("sec.pa.confirmSafety")}</p>
        <p className="small muted">{t("sec.stepupNote")}</p>
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={go}>
            {busy ? t("common.processing") : enable ? t("sec.pa.enable") : t("sec.pa.save")}
          </button>
        </div>
      </div>
    </Modal>
  );
}
