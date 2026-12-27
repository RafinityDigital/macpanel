import { useEffect, useState } from "react";
import { Bell, BellRing, Check } from "lucide-react";
import { errText, post } from "../../api";
import { useAlerts, type AlertItem } from "../../data";
import { alertDetail, alertTitle } from "../../serverText";
import { useT } from "../../i18n";
import { Chip, EmptyState } from "../../ui";
import { Fold } from "../ui/Fold";
import { usePopover } from "../ui/usePopover";
import AlertHistory from "./AlertHistory";
import { OPEN_ALERTS } from "./open";

export type AlertTab = "all" | "bad" | "warn";
export const ALERT_TABS: AlertTab[] = ["all", "bad", "warn"];

/** Important first, then Attention; the order of the server is kept within each group. */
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

/** An alert about one site or one service opens that one, not the whole list. */
export const alertHref = (a: AlertItem) => {
  if (a.code === "svc.down") return `#/aplikasi/${a.id.slice(4)}`;
  const site = /^(?:site|ssl)-(.+)$/.exec(a.id)?.[1];
  return site && a.link === "#/website" ? `#/website/${site}` : a.link;
};

/** Where alerts are sent besides the panel: ntfy, another channel, or the panel only. */
export function notifyKey(
  code?: string,
  text?: string,
): { key: "ntfy" | "telegram" | "both" | "custom" | "panel"; x?: string } {
  if (code === "telegram") return { key: "telegram" };
  if (code?.startsWith("both:")) return { key: "both", x: code.slice(5) };
  if (code?.startsWith("ntfy:")) return { key: "ntfy", x: code.slice(5) };
  if (code === "panel" || !text) return { key: "panel" };
  return { key: "custom", x: text };
}

/**
 * The bell in the header: a badge with the number of alerts (red when one is important), a popover with the tabs All/Important/Attention. Each row leads to
 * the page it is about. The data comes from the shared poll of /api/alerts (60 seconds), so opening the menu adds no requests.
 * An alert that was marked as read leaves the list and the Overview. It waits under "Already read" until it is solved, gets worse or happens again.
 */
export default function AlertMenu({ role = "" }: { role?: string }) {
  const t = useT();
  const q = useAlerts();
  const all = sortAlerts(q.data?.alerts ?? []);
  const list = all.filter((a) => !a.read);
  const seen = all.filter((a) => a.read);
  const nBad = list.filter((a) => a.level === "bad").length;
  const n = list.length;
  const [err, setErr] = useState("");
  const [hist, setHist] = useState(false);
  /** Empty id = all. Only the button does this: opening the page of an alert does not hide it. */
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
  const { box, btn } = usePopover(open, () => setOpen(false));
  const { reload } = q;
  useEffect(() => {
    const show = () => {
      setOpen(true);
      setTab("all");
      setHist(false);
      setErr("");
      void reload(); // the page that asks may know about a problem before the last poll did
      setTimeout(() => box.current?.querySelector<HTMLElement>("[data-pop]")?.focus());
    };
    window.addEventListener(OPEN_ALERTS, show);
    return () => window.removeEventListener(OPEN_ALERTS, show);
  }, [reload, box]);

  const counts = { all: n, bad: nBad, warn: n - nBad };
  const shown = filterAlerts(list, tab);
  const nk = notifyKey(q.data?.notify_code, q.data?.notify);
  const label = q.error && !q.data ? t("manage.alerts.unknown") : n > 0 ? t("alerts.unread", { n: all.length, u: n }) : seen.length > 0 ? t("alerts.allRead", { n: seen.length }) : t("alerts.none.btn");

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

  const row = (a: AlertItem) => (
    <div key={a.id} className={`proc-row alert-row${a.read ? " read" : ""}`}>
      <span
        className={`alert-bar ${a.level === "bad" ? "bad" : "warn"}`}
        aria-hidden="true"
      />
      <a className="proc-main alert-link" href={alertHref(a)} onClick={() => setOpen(false)}>
        <span className="proc-name">{alertTitle(a)}</span>
        {alertDetail(a) && (
          <span className="small muted">{alertDetail(a)}</span>
        )}
      </a>
      <Chip tone={a.level === "bad" ? "bad" : "warn"}>
        {a.level === "bad" ? t("ov.alert.bad") : t("ov.alert.warn")}
      </Chip>
      {!a.read && (
        <button type="button" className="btn btn-sm alert-mark" aria-label={t("alerts.markOne", { name: alertTitle(a) })} title={t("alerts.mark")} onClick={() => void markRead(a.id)}>
          <Check size={16} aria-hidden="true" />
        </button>
      )}
    </div>
  );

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
        {n > 0 ? (
          <BellRing size={18} aria-hidden="true" />
        ) : (
          <Bell size={18} aria-hidden="true" />
        )}
        <span className="btn-text">{t("alerts.btn")}</span>
        {n > 0 && (
          <span
            className={`proc-badge alert-badge${nBad > 0 ? " bad" : " warn"}`}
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
          data-pop
          tabIndex={-1}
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
            {q.data && n === 0 && !q.error && (
              <EmptyState kind="ok" compact title={t(seen.length > 0 ? "alerts.noNew.title" : "alerts.none.title")} desc={t(seen.length > 0 ? "alerts.noNew.body" : "alerts.none.body")} />
            )}
            {shown.map(row)}
          </div>}
          {!hist && n > 0 && (
            <button type="button" className="btn btn-sm alert-all" onClick={() => void markRead("")}>
              <Check size={16} aria-hidden="true" />
              {t("alerts.markAll")}
            </button>
          )}
          {!hist && seen.length > 0 && (
            <Fold className="alert-seen" title={t("alerts.read")} meta={String(seen.length)}>
              <div className="proc-list">{seen.map(row)}</div>
            </Fold>
          )}
          {!hist && q.data && (
            <p className="small muted proc-foot">
              {nk.key === "ntfy" || nk.key === "both"
                ? t(nk.key === "both" ? "ov.alert.footerBoth" : "ov.alert.footerNtfy", { host: nk.x ?? "" })
                : nk.key === "telegram" ? t("ov.alert.footerTelegram")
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
