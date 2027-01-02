import { useMemo, useState, type ReactNode } from "react";
import { Eraser, Lock, ScanSearch, SlidersHorizontal, Trash2, TriangleAlert } from "lucide-react";
import { errText, get, getRole, post } from "../../api";
import { cleanCost, cleanLabel, cleanWhy } from "../../serverText";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { trackJob, type JobStatus } from "../../jobs";
import { Alert, Card, ConfirmDialog, EmptyState, State, useLoad } from "../../ui";
import { useExpire, useNoteExpire } from "../ui/useExpire";
import { Fold } from "../ui/Fold";
import FolderModal from "../volumes/FolderModal";
import UsageRows from "../volumes/UsageRows";
import { AppsSection } from "./AppsSection";
import { CleanHistory } from "./CleanHistory";
import { DetectedList } from "./DetectedSection";
import { InstallerSection } from "./InstallerSection";
import { LargeFilesSection } from "./LargeFilesSection";
import { MaintenanceSection } from "./MaintenanceSection";
import { ProtectButton } from "./ProtectButton";
import { PurgeSection } from "./PurgeSection";
import type { Analysis } from "./useAnalysis";
import { ageLabel, canPick, estimate, group, isBusy, isStale, isUnread, jobSummary, scanAge, sizeLabel, skipList, sumBytes, tierBytes, unreadWhy, type RunResult, type Scan, type ScanRow } from "./model";

// Icons: Eraser = clean, TriangleAlert = needs a decision, SlidersHorizontal = other, ScanSearch = analysis, Trash2 = delete.

const shortId = (id: string) => id.replace(/^(bk|cx):/, "");

/** The card where the action was pressed: the result is written there, not in another card that is out of sight. */
type Where = "can" | "decide" | "other";

/** Cleanup of the internal disk: what is safe, what needs a decision, then the rest. The analysis is started by one button in the usage card. */
export default function CleanSection({ an }: { an: Analysis }) {
  const t = useT();
  const q = useLoad(() => get<{ scan: Scan | null }>("/api/clean"), [an.tick]);
  const wlq = useLoad(() => get<{ ids: string[] }>("/api/clean/whitelist"));
  const scan = q.data?.scan ?? null;
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [working, setWorking] = useState(false);
  const [folder, setFolder] = useState<string | null>(null);
  /** The review is being fetched. The button is not disabled: the dialog returns the focus to its trigger, and a disabled button cannot hold the focus. */
  const [opening, setOpening] = useState(false);
  const [err, setErr] = useState("");
  const [note, setNote] = useState<{ where: Where; tone: "ok" | "warn" | "bad"; text: string } | null>(null);
  useExpire(err, () => setErr(""));
  useNoteExpire(note, () => setNote(null));
  const [review, setReview] = useState<{ ids: string[]; preview: RunResult } | null>(null);
  const [ack, setAck] = useState(false);
  const [careful, setCareful] = useState<ScanRow | null>(null);
  const [hk, setHk] = useState(0);
  const wl = useMemo(() => new Set(Array.isArray(wlq.data?.ids) ? wlq.data.ids : []), [wlq.data]);
  const wlBad = !!scan?.whitelist_error || !!wlq.error;
  // Until the protection list has been read, it is not known what must not be deleted: the delete buttons stay locked.
  const wlLock = wlBad || !wlq.data;
  const g = group(scan);
  const now = Math.floor(Date.now() / 1000);
  const busy = working || an.busy;

  const detIds = g.detected.filter((r) => canPick(r) && !wl.has(r.id)).map((r) => r.id);
  const safeIds = g.safe.filter((r) => !isBusy(r) && !isUnread(r) && !wl.has(r.id)).map((r) => r.id);
  const sel = [...safeIds, ...detIds].filter((id) => picked.has(id));
  const selBytes = estimate(scan, new Set(sel.filter((id) => safeIds.includes(id)))) + sumBytes(g.detected, sel);
  const needsAck = !!review && review.ids.some((id) => g.detected.find((r) => r.id === id)?.cls === "tinjau");

  // The old selection is not carried over to a new analysis result. It is cleared during render, not in useEffect: an effect runs after the rows appear, so a
  // tick set right when the list shows up would be removed too.
  const at = scan?.at;
  const [pickedAt, setPickedAt] = useState(at);
  if (pickedAt !== at) {
    setPickedAt(at);
    setPicked(new Set());
  }

  const setProtect = async (id: string, on: boolean) => {
    setErr("");
    try {
      await post("/api/clean/whitelist", { id, protect: on });
      if (on) setPicked((p) => new Set([...p].filter((x) => x !== id)));
      void wlq.reload();
    } catch (e) {
      setErr(t("system.cl.wlFail", { err: errText(e) }));
    }
  };
  const afterRun = (where: Where) => (output: string, status: JobStatus) => {
    setHk((k) => k + 1);
    setNote({ where, ...jobSummary(output, status) });
    an.caches();
  };
  const noteIn = (where: Where) => note?.where === where && <Alert tone={note.tone}>{note.text}</Alert>;
  const toggle = (id: string) =>
    setPicked((p) => {
      const n = new Set(p);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  const openReview = async () => {
    if (opening) return;
    setErr("");
    setOpening(true);
    try {
      const r = await post<{ preview: RunResult }>("/api/clean/preview", { ids: sel });
      setAck(false);
      setReview({ ids: sel, preview: r.preview });
    } catch (e) {
      setErr(errText(e));
    } finally {
      setOpening(false);
    }
  };
  const run = async (where: Where, body: object, label: string) => {
    const r = await post<{ job: number }>("/api/clean/run", body);
    setWorking(true);
    trackJob(r.job, label, (j) => {
      setWorking(false);
      afterRun(where)(j.output, j.status);
    });
  };

  if (!scan)
    return (
      <Card title={t("system.cl.can")} icon={Eraser}>
        <State loading={q.loading && !q.data} error={q.error} onRetry={q.reload}>
          <EmptyState kind="start" icon={ScanSearch} title={t("empty.clean.t")} desc={t("empty.clean.d")} action={{ label: t(an.busy ? "system.an.busy" : "system.cl.scanNow"), onClick: an.all, disabled: an.busy }} />
        </State>
      </Card>
    );

  const filled = g.safe.filter((r) => r.bytes > 0).sort((x, y) => y.bytes - x.bytes);
  const unread = g.safe.filter(isUnread);
  const empty = g.safe.filter((r) => r.bytes === 0 && r.complete);
  // An empty backup folder can still be deleted; a cache of 0 B (e.g. Colima on a Mac without Docker) offers nothing.
  const keepable = g.careful.filter((r) => r.items || r.bytes > 0 || !r.complete).sort((x, y) => y.bytes - x.bytes);
  // Entries whose app is running cannot be selected, so they are not promised.
  const waiting = g.safe.filter((r) => isBusy(r) && !wl.has(r.id)).reduce((a, r) => a + r.bytes, 0);
  const total = Math.max(0, tierBytes(scan, "safe", wl) - waiting);
  return (
    <>
      <Card title={t("system.cl.can")} icon={Eraser}>
        <State loading={false} error={q.error} stale onRetry={q.reload}>
          <div className="stack">
            <p className="px-line">{total > 0 ? t("system.cl.canLine", { size: fmtBytes(total) }) : t(waiting > 0 ? "system.cl.allBusy" : "system.cl.allEmpty")}</p>
            {waiting > 0 && <p className="small">{t("system.cl.waiting", { size: fmtBytes(waiting) })}</p>}
            <p className="small muted">{t("system.cl.analyzed", { age: scanAge(scan.at, now) })} {t("system.cl.safeHint")}</p>
            {isStale(scan.at, now) && <Alert tone="warn">{t("system.cl.stale")}</Alert>}
            {wlBad && <Alert tone="bad">{t("system.cl.wlError")}</Alert>}
            {err && <Alert>{err}</Alert>}
            {noteIn("can")}
            {filled.length + unread.length > 0 && (
              <ul className="cgrid">
                {[...filled, ...unread].map((r) => {
                  const locked = isBusy(r) || isUnread(r) || wl.has(r.id);
                  return (
                    <li key={r.id} className="crow crow-act">
                      <label className={`clean-pick ${locked ? "is-locked" : ""}`}>
                        <input type="checkbox" checked={picked.has(r.id) && !locked} disabled={locked} onChange={() => toggle(r.id)} aria-label={t("system.cl.pick", { label: cleanLabel(r) })} />
                        <span>
                          <span className="clean-name">{cleanLabel(r)}</span>
                          <span className="small muted block">{cleanWhy(r)} {cleanCost(r)}</span>
                          {isBusy(r) && (
                            <span className="small block warn-text">
                              <Lock aria-hidden="true" size={12} /> {t("system.cl.busy", { procs: (r.busy ?? []).join(", ") })}
                            </span>
                          )}
                          {isUnread(r) && (
                            <span className="small block warn-text">
                              <Lock aria-hidden="true" size={12} /> {unreadWhy(r)}
                            </span>
                          )}
                          {wl.has(r.id) && <span className="small block muted">{t("system.cl.protNote")}</span>}
                        </span>
                      </label>
                      <span className="mono csize">{sizeLabel(r)}</span>
                      <ProtectButton label={cleanLabel(r)} on={wl.has(r.id)} onToggle={() => void setProtect(r.id, !wl.has(r.id))} />
                    </li>
                  );
                })}
              </ul>
            )}
            {empty.length > 0 && filled.length > 0 && (
              <Fold title={t("system.cl.emptyN", { n: empty.length })}>
                <p className="small muted">{empty.map((r) => cleanLabel(r)).join(", ")}.</p>
              </Fold>
            )}
            {g.detected.length > 0 && (
              <Fold title={t("system.cl.det.title")} meta={t("system.cl.foldCan", { n: detIds.length, size: fmtBytes(sumBytes(g.detected, detIds)) })}>
                <DetectedList rows={g.detected} wl={wl} picked={picked} toggle={toggle} pick={(ids) => setPicked((p) => new Set([...p, ...ids]))} busy={busy} onProtect={(id, on) => void setProtect(id, on)} />
              </Fold>
            )}
            {safeIds.length + detIds.length + wl.size > 0 && (
              <div className="sticky-bar">
                <span className="small" id="cl-state" aria-live="polite">{sel.length === 0 ? t("system.cl.noneSel") : t("system.cl.sel", { n: sel.length, size: fmtBytes(selBytes) })}</span>
                <span className="row-end">
                  <button type="button" className="btn" onClick={() => setPicked((p) => new Set([...p, ...filled.map((r) => r.id).filter((id) => safeIds.includes(id))]))} disabled={busy || filled.length === 0}>
                    {t("system.cl.selAll")}
                  </button>
                  <button type="button" className="btn btn-primary" aria-describedby="cl-state" onClick={() => void openReview()} disabled={busy || wlLock || sel.length === 0} aria-disabled={opening}>
                    <Eraser aria-hidden="true" size={16} /> {t("system.cl.review")}
                  </button>
                </span>
              </div>
            )}
            <InstallerSection tick={an.round} onDone={afterRun("can")} />
            <PurgeSection tick={an.tick} onDone={afterRun("can")} />
          </div>
        </State>
      </Card>

      <Card title={t("system.cl.decide")} icon={TriangleAlert}>
        <p className="small muted">{t("system.cl.decideHint")}</p>
        {noteIn("decide")}
        <Fold title={t("system.cl.careful")} meta={t("system.cl.foldMeta", { n: keepable.length, size: fmtBytes(tierBytes(scan, "careful", wl)) })}>
          <p className="small muted">{t("system.cl.carefulHint")}</p>
          {keepable.length === 0 ? (
            <EmptyState kind="ok" compact title={t("empty.careful.t")} />
          ) : (
            <ul className="cgrid">
              {keepable.map((r) => {
                const it = r.items ?? [];
                const name = r.items ? shortId(r.id) : cleanLabel(r);
                return (
                  <li key={r.id} className="crow crow-act">
                    <div>
                      <p className={r.items ? "mono clean-name" : "clean-name"}>{name}</p>
                      <p className="small muted">{r.items ? `${ageLabel(r.age_days)} · ${it.length ? `${it.slice(0, 3).join(", ")}${it.length > 3 ? ` ${t("system.cl.more", { n: it.length - 3 })}` : ""}` : t("system.cl.emptyWord")}` : `${cleanWhy(r)} ${cleanCost(r)}`}</p>
                      {isUnread(r) && (
                        <p className="small warn-text">
                          <Lock aria-hidden="true" size={12} /> {unreadWhy(r)}
                        </p>
                      )}
                    </div>
                    <span className="mono csize">{sizeLabel(r)}</span>
                    <span className="row">
                      <ProtectButton label={name} on={wl.has(r.id)} onToggle={() => void setProtect(r.id, !wl.has(r.id))} />
                      <button type="button" className="btn btn-danger" onClick={() => setCareful(r)} disabled={busy || wlLock || isUnread(r) || wl.has(r.id)}>
                        <Trash2 aria-hidden="true" size={16} /> {t("system.cl.del")}
                      </button>
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </Fold>
        <AppsSection tick={an.tick} onDone={afterRun("decide")} />
        <LargeFilesSection tick={an.tick} />
      </Card>

      <Card title={t("system.cl.other")} icon={SlidersHorizontal}>
        {noteIn("other")}
        <MaintenanceSection tick={an.round} onDone={afterRun("other")} />
        <Fold title={t("system.cl.show")} meta={fmtBytes(g.show.reduce((a, r) => a + r.bytes, 0))}>
          <p className="small muted">{t("system.cl.showHint")}</p>
          <UsageRows rows={g.show.filter((r) => r.bytes > 0 || !r.complete).map((r) => ({ name: cleanLabel(r), bytes: r.bytes, path: r.paths.length === 1 ? r.paths[0] : undefined, size: isUnread(r) ? t("system.cl.unread") : r.complete ? undefined : `≥ ${fmtBytes(r.bytes)}` }))} used={0} label={t("system.cl.show")} onOpen={getRole() === "admin" ? setFolder : undefined} />
          <p className="small muted">{t("system.cl.fda")}</p>
        </Fold>
        <CleanHistory tick={hk} />
      </Card>
      {folder && <FolderModal root={folder} onClose={() => setFolder(null)} />}

      {review && (
        <ConfirmDialog
          title={t("system.cl.review")}
          word={t("system.cl.word")}
          verb={t("system.cl.verb")}
          onClose={() => setReview(null)}
          body={
            <div className="stack">
              <p>{t("system.cl.about1")} <strong>{fmtBytes(review.preview.bytes)}</strong>{t("system.cl.about2")}</p>
              <ul className="bullets">
                {review.preview.items.map((i) => <li key={i.id}>{cleanLabel(i)}: {fmtBytes(i.bytes)}</li>)}
              </ul>
              {review.preview.skipped.length > 0 && <Alert tone="warn">{t("system.cl.skipped", { list: skipList(review.preview.skipped) })}</Alert>}
              {needsAck && (
                <Ack checked={ack} onChange={setAck} warn={t("system.cl.det.warn")}>{t("system.cl.det.ack")}</Ack>
              )}
              <p className="small muted">{t("system.cl.reauth")}</p>
            </div>
          }
          onConfirm={async () => {
            if (needsAck && !ack) throw new Error(t("system.cl.det.ackNeeded"));
            await run("can", { ids: review.ids, review_ack: needsAck ? ack : true }, t("system.cl.job.clean"));
          }}
        />
      )}

      {careful && (
        <ConfirmDialog
          title={t("system.cl.delTitle", { name: careful.items ? shortId(careful.id) : cleanLabel(careful) })}
          word={shortId(careful.id)}
          verb={t("system.cl.delVerb")}
          onClose={() => setCareful(null)}
          body={
            <div className="stack">
              <p>{careful.items ? t("system.cl.delBody", { size: sizeLabel(careful), age: ageLabel(careful.age_days) }) : t("system.cl.delBodyNoAge", { size: sizeLabel(careful) })}</p>
              <p className="small">{cleanCost(careful)}</p>
              {careful.items && <p className="small muted">{t("system.cl.contents", { list: careful.items.join(", ") || t("system.cl.emptyWord") })}</p>}
            </div>
          }
          onConfirm={async () => {
            const name = shortId(careful.id);
            await run("decide", { ids: [careful.id], typed: name }, t("apps.job.remove", { name }));
          }}
        />
      )}
    </>
  );
}

function Ack({ checked, onChange, warn, children }: { checked: boolean; onChange: (v: boolean) => void; warn: string; children: ReactNode }) {
  return (
    <>
      <Alert tone="warn">{warn}</Alert>
      <label className="check">
        <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
        {children}
      </label>
    </>
  );
}
