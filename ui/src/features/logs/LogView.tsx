import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { Check, Copy, Download, RefreshCw, ScrollText, Search } from "lucide-react";
import { useT } from "../../i18n";
import { EmptySearch, Modal, State, useLoad, type EmptyProps } from "../../ui";
import { useCopy } from "../ui/CommandRow";
import { atEnd, fileName, FOLLOW_MS, matching, saveText, SIZES, type LogData } from "./model";

// Icons: Search = filter, RefreshCw = reload, Copy/Check = copy, Download = save as a file.

interface Props {
  /** Loads the last `n` lines. */
  load: (n: number) => Promise<LogData>;
  /** Name of this log for screen readers. */
  label: string;
  /** Name of the downloaded file, without time and extension. */
  file: string;
  empty?: EmptyProps;
  /** Follow from the moment it opens. */
  follow?: boolean;
}

/**
 * The only log viewer in the panel: filter, line count, follow, copy, download. The content is always text, never HTML.
 * For another source (another site or kind of log) pass a new `key`, so old lines never show under the new name.
 */
export function LogView({ load, label, file, empty, follow = false }: Props) {
  const t = useT();
  const id = useId();
  const [n, setN] = useState(SIZES[0]);
  const [q, setQ] = useState("");
  const [live, setLive] = useState(follow);
  const { data, error, loading, reload } = useLoad(() => load(n), [n]);
  const { state: copied, copy } = useCopy();
  const box = useRef<HTMLPreElement>(null);
  const stick = useRef(true); // the newest line is at the bottom; stop sticking to it once the user scrolls up
  const busy = useRef(loading);
  busy.current = loading;

  useEffect(() => {
    if (!live) return;
    // Unanswered requests do not pile up: a service log is read by a `lab` process, which can take longer than the interval.
    const tick = () => { if (document.visibilityState === "visible" && !busy.current) void reload(); };
    const timer = window.setInterval(tick, FOLLOW_MS);
    document.addEventListener("visibilitychange", tick);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [live, reload]);

  const all = data?.lines ?? [];
  const shown = matching(all, q);
  const text = shown.join("\n");
  useLayoutEffect(() => {
    if (box.current && stick.current) box.current.scrollTop = box.current.scrollHeight;
  }, [text]);

  const toggle = (on: boolean) => {
    setLive(on);
    if (!on) return;
    stick.current = true;
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
    void reload();
  };
  const filtering = q.trim() !== "";
  return (
    <div className="logv">
      <div className="logv-find">
        <div className="field">
          <label htmlFor={`${id}q`}>{t("logv.filter")}</label>
          <div className="search-wrap">
            <Search size={18} className="icon" aria-hidden="true" />
            <input id={`${id}q`} type="search" value={q} onChange={(e) => setQ(e.target.value)} maxLength={80} autoComplete="off" spellCheck={false} placeholder={t("logv.filterHint")} />
          </div>
        </div>
        <div className="field">
          <label htmlFor={`${id}n`}>{t("logv.lines")}</label>
          <select data-read id={`${id}n`} value={n} onChange={(e) => setN(Number(e.target.value))}>
            {SIZES.map((x) => <option key={x} value={x}>{t("logv.last", { n: x })}</option>)}
          </select>
        </div>
      </div>
      <State loading={loading && !data} error={error} stale={!!data} empty={!!data && all.length === 0} emptyState={empty ?? { kind: "start", compact: true, icon: ScrollText, title: t("empty.log.t"), desc: t("empty.log.d") }} onRetry={reload}>
        {filtering && <p className={shown.length ? "small muted" : "sr"} role="status">{t("logv.count", { n: shown.length, all: all.length })}</p>}
        {filtering && shown.length === 0 ? (
          <EmptySearch q={q} compact onClear={() => setQ("")} />
        ) : (
          <pre ref={box} className="logbox mono" tabIndex={0} role="log" aria-live="off" aria-label={label} onScroll={(e) => { stick.current = atEnd(e.currentTarget); }}>{text}</pre>
        )}
      </State>
      {data?.file && <p className="small muted logv-file">{t("logv.file")} <span className="mono">{data.file}</span></p>}
      <div className="logv-bar">
        <label className="check">
          <input data-read type="checkbox" checked={live} onChange={(e) => toggle(e.target.checked)} />
          {t("logv.follow", { s: FOLLOW_MS / 1000 })}
        </label>
        <div className="row">
          <button data-read type="button" className="btn" onClick={() => void reload()} disabled={loading && !live}>
            <RefreshCw size={18} aria-hidden="true" /> {t("common.reload")}
          </button>
          <button data-read type="button" className="btn" onClick={() => void copy(text)} disabled={!text}>
            {copied === "ok" ? <Check size={18} aria-hidden="true" /> : <Copy size={18} aria-hidden="true" />} {t(copied === "ok" ? "cmd.copied" : "cmd.copy")}
          </button>
          <button data-read type="button" className="btn" onClick={() => saveText(fileName(file), shown)} disabled={!text}>
            <Download size={18} aria-hidden="true" /> {t("logv.save")}
          </button>
        </div>
      </div>
      <p className={copied === "fail" ? "small" : "sr"} role="status">{copied === "ok" ? t("cmd.copied") : copied === "fail" ? t("system.clipFail") : ""}</p>
    </div>
  );
}

/** The log viewer in a dialog, for rows in the lists of workers, cron jobs, services and containers. */
export function LogDialog({ title, onClose, ...view }: Omit<Props, "label"> & { title: string; onClose: () => void }) {
  const t = useT();
  return (
    <Modal title={title} onClose={onClose} wide>
      <LogView {...view} label={title} />
      <div className="row-end log-actions">
        <button data-read type="button" className="btn" onClick={onClose}>{t("common.close")}</button>
      </div>
    </Modal>
  );
}
