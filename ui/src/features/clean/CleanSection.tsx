import { useMemo, useState } from "react";
import { Eraser, Eye, HardDrive, Lock, ScanSearch, ShieldCheck, Trash2, TriangleAlert } from "lucide-react";
import { errText, get, post } from "../../api";
import { cleanCost, cleanLabel, cleanWhy } from "../../serverText";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, State, useLoad } from "../../ui";
import { useSystem } from "../../data";
import { CleanHistory } from "./CleanHistory";
import { DetectedSection } from "./DetectedSection";
import { InstallerSection } from "./InstallerSection";
import { AppsSection } from "./AppsSection";
import { LargeFilesSection } from "./LargeFilesSection";
import { MaintenanceSection } from "./MaintenanceSection";
import { PurgeSection } from "./PurgeSection";
import { ProtectButton } from "./ProtectButton";
import { ageLabel, estimate, group, isBusy, isOld, isStale, parseRun, runSummary, scanAge, sizeLabel, skipList, tierBytes, type RunResult, type Scan, type ScanRow } from "./model";

// Ikon: ScanSearch = analisis, ShieldCheck = aman, TriangleAlert = perlu persetujuan, Eye = hanya ditampilkan, Trash2 = hapus, Eraser = bersihkan pilihan.

const shortId = (id: string) => id.replace(/^(bk|cx):/, "");

interface Review {
  ids: string[];
  preview: RunResult;
}

export default function CleanSection() {
  const t = useT();
  const q = useLoad(() => get<{ scan: Scan | null }>("/api/clean"));
  const liveFree = useSystem().data?.disk_free;
  const scan = q.data?.scan ?? null;
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [note, setNote] = useState<{ tone: "ok" | "warn" | "bad"; text: string } | null>(null);
  const [review, setReview] = useState<Review | null>(null);
  const [careful, setCareful] = useState<ScanRow | null>(null);
  const wlq = useLoad(() => get<{ ids: string[] }>("/api/clean/whitelist"));
  const wl = useMemo(() => new Set(Array.isArray(wlq.data?.ids) ? wlq.data.ids : []), [wlq.data]);
  const wlBad = !!scan?.whitelist_error || !!wlq.error;
  const [hk, setHk] = useState(0);
  const g = group(scan);
  const now = Math.floor(Date.now() / 1000);

  const rescan = () => {
    setBusy(true);
    setErr("");
    post("/api/clean/scan", {})
      .then((r: { job: number }) =>
        trackJob(r.job, t("system.cl.job.scan"), () => {
          setBusy(false);
          setPicked(new Set());
          q.reload();
        }),
      )
      .catch((e) => {
        setErr(errText(e));
        setBusy(false);
      });
  };

  const setProtect = async (id: string, on: boolean) => {
    setErr("");
    try {
      await post("/api/clean/whitelist", { id, protect: on });
      if (on) setPicked((p) => new Set([...p].filter((x) => x !== id)));
      wlq.reload();
    } catch (e) {
      setErr(t("system.cl.wlFail", { err: errText(e) }));
    }
  };

  const afterRun = (output: string) => {
    setHk((k) => k + 1);
    setNote(runSummary(parseRun(output)));
    rescan();
  };

  const toggle = (id: string) =>
    setPicked((p) => {
      const n = new Set(p);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  const openReview = async () => {
    setErr("");
    setBusy(true);
    try {
      const r = await post<{ preview: RunResult }>("/api/clean/preview", { ids: [...eff] });
      setReview({ ids: [...eff], preview: r.preview });
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };

  const busyIds = new Set([...(scan?.rows ?? []).filter(isBusy).map((r) => r.id), ...wl]);
  const eff = new Set([...picked].filter((id) => !busyIds.has(id)));
  const est = estimate(scan, eff);

  return (
    <div className="stack-l">
      <Card
        title={
          <span className="with-icon">
            <ScanSearch aria-hidden="true" size={18} /> {t("system.cl.title")}
          </span>
        }
        action={
          <button className="btn btn-primary" onClick={rescan} disabled={busy}>
            {busy ? t("system.cl.working") : scan ? t("system.cl.rescan") : t("system.cl.scanNow")}
          </button>
        }
      >
        <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
          {!scan ? (
            <EmptyState kind="start" icon={ScanSearch} title={t("empty.clean.t")} desc={t("empty.clean.d")} action={{ label: busy ? t("system.cl.working") : t("system.cl.scanNow"), onClick: rescan, disabled: busy }} />
          ) : (
            <>
              <ul className="list">
                {/* Bebas sekarang = angka live (sama dengan pemilih disk); angka saat analisis hanya catatan, bisa sudah basi. */}
                <li className="list-row">
                  <span>
                    {t("system.cl.freeNow")}
                    {typeof liveFree === "number" && <span className="small muted"> · {t("system.cl.freeAtScan", { size: fmtBytes(scan.disk_free) })}</span>}
                  </span>
                  <span className="mono">{fmtBytes(typeof liveFree === "number" ? liveFree : scan.disk_free)}</span>
                </li>
                <li className="list-row"><span>{t("system.cl.safeTotal")}</span><span className="mono">{fmtBytes(tierBytes(scan, "safe", wl))}</span></li>
                <li className="list-row"><span>{t("system.cl.carefulTotal")}</span><span className="mono">{fmtBytes(tierBytes(scan, "careful", wl))}</span></li>
              </ul>
              <p className="small muted">
                {isOld(scan.at, now) && !isStale(scan.at, now) && <><Chip tone="warn">{t("system.cl.oldTag")}</Chip> </>}
                {t("system.cl.analyzed", { age: scanAge(scan.at, now) })}
              </p>
              {isStale(scan.at, now) && <Alert tone="warn">{t("system.cl.stale")}</Alert>}
              {wlBad && <Alert tone="bad">{t("system.cl.wlError")}</Alert>}
            </>
          )}
          {err && <Alert>{err}</Alert>}
          {note && <Alert tone={note.tone}>{note.text}</Alert>}
        </State>
      </Card>

      {scan && (
        <>
          <Card
            title={
              <span className="with-icon">
                <ShieldCheck aria-hidden="true" size={18} /> {t("system.cl.safe")}
              </span>
            }
          >
            <p className="small muted">{t("system.cl.safeHint")}</p>
            {(() => {
              const filled = g.safe.filter((r) => r.bytes > 0).sort((x, y) => y.bytes - x.bytes);
              const empty = g.safe.filter((r) => r.bytes === 0);
              return (
                <>
                  <ul className="cgrid">
                    {filled.map((r) => (
                      <li key={r.id} className="crow crow-act">
                        <label className={`clean-pick ${isBusy(r) || wl.has(r.id) ? "is-locked" : ""}`}>
                          <input type="checkbox" checked={picked.has(r.id) && !isBusy(r) && !wl.has(r.id)} disabled={isBusy(r) || wl.has(r.id)} onChange={() => toggle(r.id)} aria-label={t("system.cl.pick", { label: cleanLabel(r) })} />
                          <span>
                            <span className="clean-name">{cleanLabel(r)}</span>
                            <span className="small muted block">{cleanWhy(r)} {cleanCost(r)}</span>
                            {isBusy(r) && (
                              <span className="small block warn-text">
                                <Lock aria-hidden="true" size={12} /> {t("system.cl.busy", { procs: (r.busy ?? []).join(", ") })}
                              </span>
                            )}
                            {wl.has(r.id) && <span className="small block muted">{t("system.cl.protNote")}</span>}
                          </span>
                        </label>
                        <span className="mono csize">{sizeLabel(r)}</span>
                        <ProtectButton label={cleanLabel(r)} on={wl.has(r.id)} onToggle={() => setProtect(r.id, !wl.has(r.id))} />
                      </li>
                    ))}
                  </ul>
                  {filled.length === 0 && <EmptyState kind="ok" compact title={t("system.cl.allEmpty")} />}
                  {empty.length > 0 && (
                    <details className="small muted clean-empty">
                      <summary>{t("system.cl.emptyN", { n: empty.length })}</summary>
                      <p>{empty.map((r) => cleanLabel(r)).join(", ")}.</p>
                    </details>
                  )}
                </>
              );
            })()}
            <div className="sticky-bar">
              <span className="small" aria-live="polite">{eff.size === 0 ? t("system.cl.noneSel") : t("system.cl.sel", { n: eff.size, size: fmtBytes(est) })}</span>
              <span className="row-end">
                <button className="btn" onClick={() => setPicked(new Set(g.safe.filter((r) => r.bytes > 0 && !isBusy(r) && !wl.has(r.id)).map((r) => r.id)))} disabled={busy}>
                  {t("system.cl.selAll")}
                </button>
                <button className="btn btn-primary" onClick={openReview} disabled={busy || wlBad || eff.size === 0}>
                  <Eraser aria-hidden="true" size={16} /> {t("system.cl.review")}
                </button>
              </span>
            </div>
          </Card>

          <DetectedSection rows={g.detected} onDone={afterRun} wl={wl} wlBad={wlBad} onProtect={setProtect} />

          <InstallerSection onDone={afterRun} />

          <PurgeSection onDone={afterRun} />

          <AppsSection onDone={afterRun} />

          <MaintenanceSection onDone={afterRun} />

          <LargeFilesSection />

          <Card
            title={
              <span className="with-icon">
                <TriangleAlert aria-hidden="true" size={18} /> {t("system.cl.careful")}
              </span>
            }
          >
            <p className="small muted">{t("system.cl.carefulHint")}</p>
            {g.careful.length === 0 ? (
              <EmptyState kind="ok" compact title={t("empty.careful.t")} />
            ) : (
              <ul className="cgrid">
                {[...g.careful].sort((x, y) => y.bytes - x.bytes).map((r) => {
                  const it = r.items ?? [];
                  return (
                    <li key={r.id} className="crow crow-act">
                      <div>
                        <p className={r.items ? "mono clean-name" : "clean-name"}>{r.items ? shortId(r.id) : cleanLabel(r)}</p>
                        <p className="small muted">{r.items ? `${ageLabel(r.age_days)} · ${it.length ? `${it.slice(0, 3).join(", ")}${it.length > 3 ? ` ${t("system.cl.more", { n: it.length - 3 })}` : ""}` : t("system.cl.emptyWord")}` : `${cleanWhy(r)} ${cleanCost(r)}`}</p>
                      </div>
                      <span className="mono csize">{sizeLabel(r)}</span>
                      <span className="row">
                        <ProtectButton label={r.items ? shortId(r.id) : cleanLabel(r)} on={wl.has(r.id)} onToggle={() => setProtect(r.id, !wl.has(r.id))} />
                        <button className="btn btn-danger" onClick={() => setCareful(r)} disabled={busy || wlBad || wl.has(r.id)}>
                          <Trash2 aria-hidden="true" size={16} /> {t("system.cl.del")}
                        </button>
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>

          <Card
            title={
              <span className="with-icon">
                <Eye aria-hidden="true" size={18} /> {t("system.cl.show")}
              </span>
            }
          >
            <p className="small muted">{t("system.cl.showHint")}</p>
            <ul className="bars">
              {(() => {
                const max = Math.max(1, ...g.show.map((r) => r.bytes));
                return g.show.map((r) => (
                  <li key={r.id} className="bar-row" title={cleanWhy(r)}>
                    <span className="bar-name"><HardDrive aria-hidden="true" size={14} /> {cleanLabel(r)}</span>
                    <span className="bar-track" aria-hidden="true"><span className="bar-fill" style={{ width: `${Math.max(1, (r.bytes / max) * 100)}%` }} /></span>
                    <span className="mono bar-val">{r.complete ? fmtBytes(r.bytes) : `≥ ${fmtBytes(r.bytes)}`}</span>
                  </li>
                ));
              })()}
            </ul>
            <p className="small muted">{t("system.cl.fda")}</p>
          </Card>

          <CleanHistory key={hk} />
        </>
      )}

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
              {review.preview.skipped.length > 0 && (
                <Alert tone="warn">{t("system.cl.skipped", { list: skipList(review.preview.skipped) })}</Alert>
              )}
              <p className="small muted">{t("system.cl.reauth")}</p>
            </div>
          }
          onConfirm={async () => {
            const r = await post<{ job: number }>("/api/clean/run", { ids: review.ids });
            setBusy(true);
            trackJob(r.job, t("system.cl.job.clean"), (j) => {
              setBusy(false);
              afterRun(j.output);
            });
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
            const r = await post<{ job: number }>("/api/clean/run", { ids: [careful.id], typed: name });
            setBusy(true);
            trackJob(r.job, t("apps.job.remove", { name }), (j) => {
              setBusy(false);
              afterRun(j.output);
            });
          }}
        />
      )}
    </div>
  );
}
