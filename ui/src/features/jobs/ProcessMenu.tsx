import { useCallback, useEffect, useRef, useState } from "react";
import { ListTodo } from "lucide-react";
import { fmtTime, get } from "../../api";
import { elapsedSec, failReason, fmtDur, isActive, jobLabel, lastLineText, syncActiveJobs, useTrackedJobs, type JobRowInfo } from "../../jobs";
import { newOrder } from "../../order";
import { TabIcon, useScrollRow } from "../../tabicons";
import { useT } from "../../i18n";
import { EmptyState } from "../../ui";
import { countByTab, defaultTab, filterByTab, JOB_TABS, mergeJobs, type JobTab } from "./jobsModel";
import { JobDetail, StatusChip, durationOf } from "./JobDetail";

const WINDOW = 50;

/**
 * Tombol Pekerjaan di header: badge jumlah yang antre/berjalan, popover bertab (Semua, Berjalan, Antre, Selesai, Gagal, Timeout)
 * berisi pekerjaan panel terbaru ("Proses" hanya untuk proses macOS di Sistem). Klik satu baris membuka detailnya. Daftar dimuat saat dibuka dan diperbarui selama terbuka.
 */
export default function ProcessMenu() {
  const t = useT();
  const tracked = useTrackedJobs();
  const nActive = tracked.filter((j) => isActive(j.status)).length;
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<JobTab>("all");
  const [rows, setRows] = useState<JobRowInfo[] | null>(null);
  const [err, setErr] = useState(false);
  const [detail, setDetail] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const first = useRef(true);
  const [order] = useState(newOrder);
  const tabsRow = useScrollRow(tab);

  const load = useCallback(async () => {
    const n = order.next();
    try {
      const [act, rec] = await Promise.all([get<{ jobs: JobRowInfo[] }>("/api/jobs/active"), get<{ jobs: JobRowInfo[] }>(`/api/jobs?limit=${WINDOW}`)]);
      if (!order.take(n)) return;
      setRows(mergeJobs(act.jobs ?? [], rec.jobs ?? []));
      setErr(false);
    } catch {
      if (order.take(n)) setErr(true);
    }
  }, [order]);

  useEffect(() => {
    if (!open) return;
    first.current = true;
    void load();
    const h = setInterval(() => void load(), 3000);
    const away = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        btn.current?.focus();
      }
    };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => {
      clearInterval(h);
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [open, load]);

  // Setelah data pertama masuk, buka tab yang paling berguna (Berjalan/Antre bila ada); setelah itu pilihan pengguna dihormati.
  useEffect(() => {
    if (open && rows && first.current) {
      first.current = false;
      setTab(defaultTab(countByTab(rows)));
    }
  }, [open, rows]);

  // Pilihan pengguna selalu menang: setelah memilih tab sendiri, tab otomatis dari data pertama tidak boleh menimpanya.
  const pickTab = (id: JobTab) => {
    first.current = false;
    setTab(id);
  };
  const counts = countByTab(rows ?? []);
  const shown = filterByTab(rows ?? [], tab);
  const label = (n: number) => (n > 0 ? t("proc.btn.n", { n }) : t("proc.btn"));

  const onTabKey = (e: React.KeyboardEvent, i: number) => {
    let n = i;
    if (e.key === "ArrowRight") n = (i + 1) % JOB_TABS.length;
    else if (e.key === "ArrowLeft") n = (i - 1 + JOB_TABS.length) % JOB_TABS.length;
    else if (e.key === "Home") n = 0;
    else if (e.key === "End") n = JOB_TABS.length - 1;
    else return;
    e.preventDefault();
    pickTab(JOB_TABS[n]);
    document.getElementById(`ptab-${JOB_TABS[n]}`)?.focus();
  };

  return (
    <div className="proc" ref={box}>
      <button
        ref={btn}
        type="button"
        className={`btn proc-btn${nActive ? " busy" : ""}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={label(nActive)}
        onClick={() => {
          setOpen((o) => !o);
          void syncActiveJobs();
        }}
      >
        <ListTodo size={18} aria-hidden="true" />
        <span className="btn-text">{t("proc.btn")}</span>
        {nActive > 0 && <span className="proc-badge" aria-hidden="true">{nActive}</span>}
      </button>
      {open && (
        <div className="proc-pop" role="dialog" aria-label={t("proc.title")}>
          <div className="proc-head">
            <p className="proc-title">{t("proc.title")}</p>
            <a className="small" href="#/aktivitas" onClick={() => setOpen(false)}>{t("proc.all")}</a>
          </div>
          <div className="ftabs proc-tabs" role="tablist" aria-label={t("proc.tabs")} ref={tabsRow}>
            {JOB_TABS.map((id, i) => (
              <button
                key={id}
                id={`ptab-${id}`}
                type="button"
                role="tab"
                aria-selected={tab === id}
                aria-controls="proc-panel"
                tabIndex={tab === id ? 0 : -1}
                className={`ftab ${tab === id ? "on" : ""}`}
                onClick={() => pickTab(id)}
                onKeyDown={(e) => onTabKey(e, i)}
              >
                <TabIcon id={id === "all" ? "all" : id} />
                {t(`proc.tab.${id}`)} <span className="ftab-n">{counts[id]}</span>
              </button>
            ))}
          </div>
          <div id="proc-panel" role="tabpanel" aria-labelledby={`ptab-${tab}`} className="proc-list" tabIndex={0}>
            {rows === null && !err && <p className="muted small proc-empty">{t("state.loading")}</p>}
            {err && rows === null && <p className="muted small proc-empty">{t("proc.error")}</p>}
            {rows !== null && shown.length === 0 && (
              <div className="proc-empty">
                <EmptyState kind={tab === "gagal" || tab === "timeout" ? "ok" : "start"} compact icon={tab === "gagal" || tab === "timeout" ? undefined : ListTodo} title={t(`proc.empty.${tab}`)} />
              </div>
            )}
            {shown.map((j) => {
              const live = tracked.find((x) => x.id === j.id);
              const line = isActive(j.status) && live ? lastLineText(live.output) : "";
              return (
                <button key={j.id} type="button" className="proc-row" onClick={() => { setOpen(false); setDetail(j.id); }}>
                  <span className="proc-main">
                    <span className="proc-name">{jobLabel(j.action)}</span>
                    <span className="small muted proc-meta">
                      {fmtTime(j.at)} · {isActive(j.status) ? fmtDur(live ? elapsedSec(live) : 0) : durationOf(j)}
                    </span>
                    {j.reason && (
                      <span className="small proc-why">
                        <span className="proc-reason">{failReason(j.reason)}</span>
                        <span className="link">{t("proc.why")}</span>
                      </span>
                    )}
                    {line && <span className="mono small muted proc-live">{line}</span>}
                  </span>
                  <StatusChip s={j.status} />
                </button>
              );
            })}
          </div>
          <p className="small muted proc-foot">{t("proc.foot", { n: WINDOW })}</p>
        </div>
      )}
      {detail !== null && <JobDetail id={detail} onClose={() => { setDetail(null); requestAnimationFrame(() => btn.current?.focus()); }} />}
    </div>
  );
}
