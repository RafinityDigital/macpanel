import { useEffect, useRef, useState } from "react";
import { Bell, BellRing } from "lucide-react";
import { useAlerts, type AlertItem } from "../../data";
import { alertDetail, alertTitle } from "../../serverText";
import { useT } from "../../i18n";
import { Chip } from "../../ui";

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
export default function AlertMenu() {
  const t = useT();
  const q = useAlerts();
  const list = sortAlerts(q.data?.alerts ?? []);
  const nBad = list.filter((a) => a.level === "bad").length;
  const n = list.length;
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
  const label = n > 0 ? t("common.alerts", { n }) : t("alerts.none.btn");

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
        }}
      >
        {n > 0 ? (
          <BellRing size={18} aria-hidden="true" />
        ) : (
          <Bell size={18} aria-hidden="true" />
        )}
        <span className="btn-text">{t("alerts.btn")}</span>
        {n > 0 && (
          <span
            className={`proc-badge alert-badge${nBad ? " bad" : " warn"}`}
            aria-hidden="true"
          >
            {n}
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
            <p className="proc-title">{t("alerts.title")}</p>
            <a
              className="small"
              href="#/pengaturan"
              onClick={() => setOpen(false)}
            >
              {t("alerts.settings")}
            </a>
          </div>
          {n > 0 && (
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
          <div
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
            {q.data && n === 0 && (
              <div className="alert-empty">
                <Bell size={22} aria-hidden="true" />
                <p className="proc-title">{t("alerts.none.title")}</p>
                <p className="small muted">{t("alerts.none.body")}</p>
              </div>
            )}
            {shown.map((a) => (
              <a
                key={a.id}
                className="proc-row alert-row"
                href={a.link}
                onClick={() => setOpen(false)}
              >
                <span
                  className={`alert-bar ${a.level === "bad" ? "bad" : "warn"}`}
                  aria-hidden="true"
                />
                <span className="proc-main">
                  <span className="proc-name">{alertTitle(a)}</span>
                  {alertDetail(a) && (
                    <span className="small muted">{alertDetail(a)}</span>
                  )}
                </span>
                <Chip tone={a.level === "bad" ? "bad" : "warn"}>
                  {a.level === "bad" ? t("ov.alert.bad") : t("ov.alert.warn")}
                </Chip>
              </a>
            ))}
          </div>
          {q.data && (
            <p className="small muted proc-foot">
              {nk.key === "ntfy"
                ? t("ov.alert.footerNtfy", { host: nk.x ?? "" })
                : nk.key === "custom"
                  ? t("ov.alert.footerCustom", { x: nk.x ?? "" })
                  : t("ov.alert.footer")}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
