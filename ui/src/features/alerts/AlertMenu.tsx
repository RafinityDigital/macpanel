import { useEffect, useRef, useState } from "react";
import { Bell, BellRing, Check } from "lucide-react";
import { errText, post } from "../../api";
import { useAlerts, type AlertItem } from "../../data";
import { alertDetail, alertTitle } from "../../serverText";
import { useT } from "../../i18n";
import { Chip, EmptyState } from "../../ui";
import AlertHistory from "./AlertHistory";

export type AlertTab = "all" | "bad" | "warn";
export const ALERT_TABS: AlertTab[] = ["all", "bad", "warn"];

/** Penting dulu, lalu Perhatian; urutan server dipertahankan di dalam tiap kelompok. */
export function sortAlerts(list: AlertItem[]): AlertItem[] {
  return [
    ...list.filter((a) => a.level === "bad"),
    ...list.filter((a) => a.level !== "bad"),
  ];
}

export function filterAlerts(list: AlertItem[], tab: AlertTab): AlertItem[] {
  return tab === "all"
    ? list
    : list.filter((a) =>
        tab === "bad" ? a.level === "bad" : a.level !== "bad",
      );
}

/** Ke mana peringatan dikirim selain panel: ntfy, kanal lain, atau hanya panel. */
export function notifyKey(
  code?: string,
  text?: string,
): { key: "ntfy" | "custom" | "panel"; x?: string } {
  if (code?.startsWith("ntfy:")) return { key: "ntfy", x: code.slice(5) };
  if (code === "panel" || !text) return { key: "panel" };
  return { key: "custom", x: text };
}

/**
 * Lonceng di header: badge jumlah peringatan (merah bila ada yang penting), popover bertab Semua/Penting/Perhatian.
 * Tiap baris membawa ke halaman yang bersangkutan. Data dari poll bersama /api/alerts (60 detik), jadi membuka menu
 * tidak menambah permintaan.
 */
export default function AlertMenu({ role = "" }: { role?: string }) {
  const t = useT();
  const q = useAlerts();
  const list = sortAlerts(q.data?.alerts ?? []);
  const nBad = list.filter((a) => a.level === "bad").length;
  const n = list.length;
  const unread = list.filter((a) => !a.read);
  const u = unread.length;
  const uBad = unread.some((a) => a.level === "bad");
  const [err, setErr] = useState("");
  const [hist, setHist] = useState(false);
  /** id kosong = semua. Hanya menghilangkan angkanya; peringatannya tetap ada sampai masalahnya selesai. */
  const markRead = async (id: string) => {
    setErr("");
    try {
      await post("/api/alerts/read", { id });
      await q.reload();
    } catch (e) {
      setErr(errText(e));
    }
  };
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<AlertTab>("all");
  const box = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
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
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  const counts = { all: n, bad: nBad, warn: n - nBad };
  const shown = filterAlerts(list, tab);
  const nk = notifyKey(q.data?.notify_code, q.data?.notify);
  const label = q.error && !q.data ? t("manage.alerts.unknown") : n > 0 ? (u > 0 ? t("alerts.unread", { n, u }) : t("alerts.allRead", { n })) : t("alerts.none.btn");

  const onTabKey = (e: React.KeyboardEvent, i: number) => {
    let k = i;
    if (e.key === "ArrowRight") k = (i + 1) % ALERT_TABS.length;
    else if (e.key === "ArrowLeft")
      k = (i - 1 + ALERT_TABS.length) % ALERT_TABS.length;
    else if (e.key === "Home") k = 0;
    else if (e.key === "End") k = ALERT_TABS.length - 1;
    else return;
    e.preventDefault();
    setTab(ALERT_TABS[k]);
    document.getElementById(`atab-${ALERT_TABS[k]}`)?.focus();
  };

  return (
    <div className="proc" ref={box}>
      <button
        ref={btn}
        type="button"
        className="btn proc-btn"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={label}
        title={label}
        onClick={() => {
          setOpen((o) => !o);
          setTab("all");
          setHist(false);
          setErr("");
        }}
      >
        {u > 0 ? (
          <BellRing size={18} aria-hidden="true" />
        ) : (
          <Bell size={18} aria-hidden="true" />
        )}
        <span className="btn-text">{t("alerts.btn")}</span>
        {u > 0 && (
          <span
            className={`proc-badge alert-badge${uBad ? " bad" : " warn"}`}
            aria-hidden="true"
          >
            {u}
          </span>
        )}
      </button>
      {open && (
        <div
          className="proc-pop alert-pop"
          role="dialog"
          aria-label={t("alerts.title")}
        >
          <div className="proc-head">
            <p className="proc-title">{t(hist ? "alerts.hist.title" : "alerts.title")}</p>
            <button type="button" className="btn btn-sm" onClick={() => setHist((h) => !h)}>
              {t(hist ? "alerts.hist.back" : "alerts.hist.open")}
            </button>
          </div>
          {err && <p className="small alert-err" role="alert">{err}</p>}
          {hist && <AlertHistory admin={role === "admin"} />}
          {!hist && n > 0 && (
            <div
              className="ftabs proc-tabs"
              role="tablist"
              aria-label={t("alerts.tabs")}
            >
              {ALERT_TABS.map((id, i) => (
                <button
                  key={id}
                  id={`atab-${id}`}
                  type="button"
                  role="tab"
                  aria-selected={tab === id}
                  aria-controls="alert-panel"
                  tabIndex={tab === id ? 0 : -1}
                  className={`ftab ${tab === id ? "on" : ""}`}
                  onClick={() => setTab(id)}
                  onKeyDown={(e) => onTabKey(e, i)}
                >
                  {t(`alerts.tab.${id}`)}{" "}
                  <span className="ftab-n">{counts[id]}</span>
                </button>
              ))}
            </div>
          )}
          {!hist && <div
            id="alert-panel"
            role={n > 0 ? "tabpanel" : undefined}
            aria-labelledby={n > 0 ? `atab-${tab}` : undefined}
            className="proc-list"
          >
            {q.error && !q.data && (
              <p className="muted small proc-empty">{t("alerts.error")}</p>
            )}
            {!q.error && !q.data && (
              <p className="muted small proc-empty">{t("state.loading")}</p>
            )}
            {q.error && q.data && <p className="muted small proc-empty">{t("manage.alerts.stale")}</p>}
            {q.data && n === 0 && !q.error && <EmptyState kind="ok" compact title={t("alerts.none.title")} desc={t("alerts.none.body")} />}
            {shown.map((a) => (
              <div key={a.id} className={`proc-row alert-row${a.read ? " read" : ""}`}>
                <span
                  className={`alert-bar ${a.level === "bad" ? "bad" : "warn"}`}
                  aria-hidden="true"
                />
                <a
                  className="proc-main alert-link"
                  href={a.link}
                  onClick={() => {
                    setOpen(false);
                    if (!a.read) void markRead(a.id);
                  }}
                >
                  <span className="proc-name">{alertTitle(a)}</span>
                  {alertDetail(a) && (
                    <span className="small muted">{alertDetail(a)}</span>
                  )}
                </a>
                <Chip tone={a.level === "bad" ? "bad" : "warn"}>
                  {a.level === "bad" ? t("ov.alert.bad") : t("ov.alert.warn")}
                </Chip>
                {a.read ? (
                  <span className="small muted alert-done">{t("alerts.read")}</span>
                ) : (
                  <button type="button" className="btn btn-sm alert-mark" aria-label={t("alerts.markOne", { name: alertTitle(a) })} title={t("alerts.mark")} onClick={() => void markRead(a.id)}>
                    <Check size={16} aria-hidden="true" />
                  </button>
                )}
              </div>
            ))}
          </div>}
          {!hist && u > 0 && (
            <button type="button" className="btn btn-sm alert-all" onClick={() => void markRead("")}>
              <Check size={16} aria-hidden="true" />
              {t("alerts.markAll")}
            </button>
          )}
          {!hist && q.data && (
            <p className="small muted proc-foot">
              {nk.key === "ntfy"
                ? t("ov.alert.footerNtfy", { host: nk.x ?? "" })
                : nk.key === "custom"
                  ? t("ov.alert.footerCustom", { x: nk.x ?? "" })
                  : t("ov.alert.footer")}{" "}
              <a href="#/pengaturan" onClick={() => setOpen(false)}>{t("alerts.settings")}</a>
            </p>
          )}
        </div>
      )}
    </div>
  );
}
