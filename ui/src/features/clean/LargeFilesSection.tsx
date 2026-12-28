import { useState } from "react";
import { Copy, FileSearch } from "lucide-react";
import { errText, get, post } from "../../api";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { Alert, EmptyState, State, useLoad } from "../../ui";
import { Fold } from "../ui/Fold";
import { OK_MS, useExpire } from "../ui/useExpire";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { ageLabel, isMasked, parseLarge, scanAge } from "./model";

export const LARGE_PAGE = 8;

const baseName = (p: string) => p.split("/").filter(Boolean).pop() ?? p;

/** Large files in the home folder. Read-only: there is no delete action, only copying the path. */
export function LargeFilesSection({ tick = 0 }: { tick?: number }) {
  const t = useT();
  const q = useLoad(() => get<{ large: unknown }>("/api/clean/large"), [tick]);
  const raw = q.data?.large;
  const data = parseLarge(raw);
  const bad = !!q.error || (q.data !== null && raw !== null && !data);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  useExpire(err, () => setErr(""));
  useExpire(note, () => setNote(""), OK_MS);
  const lv = useListView(data?.rows ?? [], (r) => r.path, LARGE_PAGE);
  const now = Math.floor(Date.now() / 1000);

  const scan = () => {
    setBusy(true);
    setErr("");
    post("/api/clean/large/scan", {})
      .then((r: { job: number }) =>
        trackJob(r.job, t("system.cl.large.job"), (j) => {
          setBusy(false);
          if (j.status !== "ok") setErr(t("system.an.oneFailed"));
          q.reload();
        }),
      )
      .catch((e) => {
        setErr(errText(e));
        setBusy(false);
      });
  };
  const copy = async (path: string) => {
    try {
      await navigator.clipboard.writeText(path);
      setNote(t("system.copied", { v: path }));
    } catch {
      setNote(t("system.clipFail"));
    }
  };

  return (
    <Fold title={t("system.cl.large.title")} meta={data && data.rows.length > 0 ? t("system.cl.foldMeta", { n: data.rows.length, size: fmtBytes(data.total) }) : undefined}>
      <p className="small muted">{t("system.cl.large.hint")}</p>
      <State loading={q.loading && !q.data} error={bad ? t("system.cl.large.bad") : ""} stale={!!data} onRetry={q.reload} skeleton="rows">
        {!data ? (
          <EmptyState kind="start" compact icon={FileSearch} title={t("system.cl.large.none")} desc={t("empty.scan.d")} action={{ label: t(busy ? "system.cl.working" : "system.cl.large.find"), onClick: scan, disabled: busy }} />
        ) : (
          <>
            {!data.complete && <Alert tone="warn">{t("system.cl.large.stopped")}</Alert>}
            {data.unreadable.length > 0 && <Alert tone="warn">{t("system.cl.large.unreadable", { list: data.unreadable.join(", ") })}</Alert>}
            {data.rows.length === 0 ? (
              <EmptyState kind="ok" compact title={t("system.cl.large.empty")} />
            ) : (
              <>
                <p className="small muted">{t("system.cl.large.meta", { age: scanAge(data.at, now), n: data.rows.length, size: fmtBytes(data.total) })}</p>
                <ListSearch lv={lv} label={t("system.cl.large.search")} hint={t("system.cl.large.searchHint")} minItems={LARGE_PAGE + 1} />
                {lv.filteredCount === 0 && <ListEmpty lv={lv} compact />}
                <ul className="cgrid">
                  {lv.view.rows.map((r) => (
                    <li key={r.path} className="crow crow-act">
                      <div>
                        <p className="clean-name mono wrap-any">{r.path}</p>
                        <p className="small muted">{r.age_days < 1 ? t("system.cl.large.modToday") : t("system.cl.large.mod", { age: ageLabel(r.age_days) })}</p>
                      </div>
                      <span className="mono csize">{fmtBytes(r.bytes)}</span>
                      {isMasked(r.path) ? (
                        <p className="small muted csize-note">{t("system.cl.large.masked")}</p>
                      ) : (
                        <button data-read className="btn btn-sm" onClick={() => void copy(r.path)} aria-label={t("system.cl.large.copyOf", { name: baseName(r.path) })}>
                          <Copy aria-hidden="true" size={14} /> {t("system.cl.large.copy")}
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
                <Pager lv={lv} />
                {data.truncated && <p className="small muted">{t("system.cl.large.truncated", { n: data.rows.length })}</p>}
              </>
            )}
          </>
        )}
      </State>
      {err && <Alert>{err}</Alert>}
      {note && <p className="small muted" aria-live="polite">{note}</p>}
    </Fold>
  );
}
