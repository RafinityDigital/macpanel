import { useState } from "react";
import { HardDrive, TriangleAlert, Usb } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { Alert, Card, Chip, Modal, State, usePoll } from "../../ui";
import { OK_MS, useExpire } from "../ui/useExpire";
import { type BackupLoc, fsLabel, INTERNAL, type LocsResponse, locLabel, pickable } from "./model";

/** The "Backup location" card: one active location, chosen from the disks that can be read now (internal or external). */
export function useLocations() {
  // This reads the external disk: every 60 seconds, so that a USB HDD is not woken all the time (Reload in the navbar still works at any moment).
  return usePoll(() => get<LocsResponse>("/api/backups/locations"), 60000);
}

export default function LocationCard({ q, legacyOffsite, onChanged }: { q: ReturnType<typeof useLocations>; legacyOffsite: string; onChanged: () => void }) {
  const t = useT();
  const [picked, setPicked] = useState<string | null>(null);
  const [ask, setAsk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [done, setDone] = useState("");
  useExpire(done, () => setDone(""), OK_MS);
  const [forgetId, setForgetId] = useState<string | null>(null);
  const locs = q.data?.locations ?? [];
  const active = locs.find((l) => l.active);
  const sel = picked ?? active?.id ?? INTERNAL;
  const chosen = locs.find((l) => l.id === sel);
  const nameOf = (l: BackupLoc) => (l.id === INTERNAL ? t("ops.bkl.internal") : l.name);
  /** Inside a sentence: "the internal disk" in lower case; the name of a disk as it is. */
  const nameIn = (l: BackupLoc) => (l.id === INTERNAL ? t("ops.bkl.internalIn") : l.name);
  const apply = async () => {
    if (!chosen) return;
    setBusy(true);
    setErr("");
    try {
      await post("/api/backups/location", { loc: chosen.id });
      setDone(t("ops.bkl.saved", { name: nameIn(chosen) }));
      setPicked(null);
      setAsk(false);
      q.reload();
      onChanged();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };
  const forgetLoc = locs.find((l) => l.id === forgetId);
  const forget = async () => {
    if (!forgetLoc) return;
    setBusy(true);
    setErr("");
    try {
      await post("/api/backups/location/forget", { loc: forgetLoc.id });
      setDone(t("ops.bkl.forgot", { name: nameOf(forgetLoc) }));
      setForgetId(null);
      q.reload();
      onChanged();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title={t("ops.bkl.title")}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} empty={!!q.data && locs.length === 0} emptyState={{ kind: "off", compact: true, icon: HardDrive, title: t("empty.bkl.t"), desc: t("empty.bkl.d"), action: { label: t("common.reload"), onClick: () => void q.reload() } }} onRetry={q.reload}>
        <div className="stack">
          <p className="small muted">{t("ops.bkl.intro")}</p>
          {active && (
            <p className="loc-now">
              <span className="muted small">{t("ops.bkl.nowAt")}</span>
              <strong>{nameOf(active)}</strong>
              {active.path && <code className="mono small" title={active.path}>{active.path}</code>}
            </p>
          )}
          {done && <Alert tone="ok">{done}</Alert>}
          <fieldset className="loc-list bk-locs">
            <legend className="sr">{t("ops.bkl.legend")}</legend>
            {locs.map((l) => {
              const p = pickable(l);
              const on = sel === l.id;
              const Icon = l.kind === "internal" ? HardDrive : Usb;
              const canForget = l.kind === "external" && !l.mounted && !l.active;
              return (
                <div key={l.id} className="loc-item">
                <label className={`loc-opt${on ? " on" : ""}${p !== "ok" ? " off" : ""}`}>
                  <input type="radio" name="bk-loc" value={l.id} checked={on} disabled={p !== "ok"} onChange={() => { setPicked(l.id); setDone(""); }} />
                  <span className="loc-main">
                    <span className="loc-head">
                      <Icon size={18} aria-hidden="true" />
                      <strong>{nameOf(l)}</strong>
                      {l.active && <Chip tone="ok">{t("ops.bkl.active")}</Chip>}
                      {l.id !== INTERNAL && !l.mounted && <Chip tone="mute">{t("ops.bkl.notFound")}</Chip>}
                      {l.fs && l.mounted && <span className="fs-tag">{fsLabel(l.fs)}</span>}
                    </span>
                    {l.path && <span className="mono small row-path" title={l.path}><span className="sr">{t("ops.bkl.folderOf")}: </span>{l.path}</span>}
                    <span className="small muted">
                      {l.mounted
                        ? [t("ops.bkl.free", { free: fmtBytes(l.free), total: fmtBytes(l.total) }), !l.active && l.found > 0 ? t("ops.bkl.found", { n: l.found }) : ""].filter(Boolean).join(" · ")
                        : t("ops.bkl.unplugged", { n: l.count })}
                    </span>
                    {p === "readonly" && <span className="loc-note small"><TriangleAlert size={16} aria-hidden="true" />{t("ops.bkl.readonly")}</span>}
                    {p === "unsupported" && <span className="loc-note small"><TriangleAlert size={16} aria-hidden="true" />{t("ops.bkl.badName")}</span>}
                    {l.weak_perms && l.mounted && <span className="loc-note small"><TriangleAlert size={16} aria-hidden="true" />{t("ops.bkl.weak", { fs: fsLabel(l.fs) })}</span>}
                  </span>
                </label>
                {canForget && (
                  <button className="btn btn-sm" onClick={() => { setErr(""); setForgetId(l.id); }}>
                    {t("ops.bkl.forget")}<span className="sr"> {nameOf(l)}</span>
                  </button>
                )}
                </div>
              );
            })}
          </fieldset>
          {chosen?.id === INTERNAL && !chosen.active && <Alert tone="warn">{t("ops.bkl.internalWarn")}</Alert>}
          <p className="small muted">{t("ops.bkl.rule")}</p>
          <div className="row">
            <button className="btn btn-primary" disabled={!chosen || chosen.id === active?.id || pickable(chosen) !== "ok" || busy} onClick={() => setAsk(true)}>
              {t("ops.bkl.use")}
            </button>
            {chosen && chosen.id === active?.id && <span className="small muted">{t("ops.bkl.already")}</span>}
          </div>
        </div>
      </State>
      {forgetLoc && (
        <Modal title={t("ops.bkl.forgetTitle", { name: nameOf(forgetLoc) })} onClose={() => !busy && setForgetId(null)}>
          <div className="stack">
            <p>{t("ops.bkl.forgetBody", { name: nameOf(forgetLoc), n: forgetLoc.count })}</p>
            {err && <p className="alert alert-bad pre" role="alert">{err}</p>}
            <div className="row-end">
              <button className="btn" disabled={busy} onClick={() => setForgetId(null)}>{t("common.cancel")}</button>
              <button className="btn btn-primary" disabled={busy} onClick={forget}>{busy ? t("ops.running") : t("ops.bkl.forget")}</button>
            </div>
          </div>
        </Modal>
      )}
      {ask && chosen && (
        <Modal title={t("ops.bkl.confirmTitle", { name: nameOf(chosen) })} onClose={() => !busy && setAsk(false)}>
          <div className="stack">
            <p>{t("ops.bkl.confirmBody", { name: nameIn(chosen) })}</p>
            <p className="small muted">{t("ops.bkl.confirmKeep")}</p>
            {legacyOffsite && <Alert tone="warn">{t("ops.bkl.confirmOffsite", { dir: locLabel(legacyOffsite, t("ops.bkl.internal")) })}</Alert>}
            {chosen.id === INTERNAL && <Alert tone="warn">{t("ops.bkl.internalWarn")}</Alert>}
            {err && <p className="alert alert-bad pre" role="alert">{err}</p>}
            <div className="row-end">
              <button className="btn" disabled={busy} onClick={() => setAsk(false)}>{t("common.cancel")}</button>
              <button className="btn btn-primary" disabled={busy} onClick={apply}>{busy ? t("ops.running") : t("ops.bkl.use")}</button>
            </div>
          </div>
        </Modal>
      )}
    </Card>
  );
}
